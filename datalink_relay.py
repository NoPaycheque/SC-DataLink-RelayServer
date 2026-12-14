#!/usr/bin/env python3
# Copyright 2026 PartialLaugh - https://github.com/NoPaycheque/SC-DataLink-RelayServer
# SPDX-License-Identifier: Apache-2.0   (see LICENSE and NOTICE in the repository)
"""SC DataLink relay server - host the group datalink for your own group(s) on any machine.

Runs anywhere Python 3.8+ runs (Windows, Linux, macOS, Raspberry Pi). One file, Python standard library only -
nothing to pip install.

    python3 datalink_relay.py                 start the relay (first start creates a group and prints its invite)
    python3 datalink_relay.py new-group       add a group: prints the invite to send to your friends
    python3 datalink_relay.py list            your groups and their invites
    python3 datalink_relay.py close-group DL-XXXX-...   close a group: members are disconnected ("group closed")
    python3 datalink_relay.py set-url ws://203.0.113.7:8787   the address friends use (shown in invites)

The relay only forwards messages between the SC DataLink apps of a group. It can't read them: the apps encrypt
and sign everything with keys derived from the group code, which never reaches the relay (apps ask for a room
whose id is a hash of the code). It stores nothing and logs no content. See README.md and docs/.

Wire protocol (shared with the app's RelayTransport and the Cloudflare Worker in cloudflare-worker/):
    GET /health            -> "ok"
    GET /ws/<64 hex room>  -> WebSocket into that room; room = sha256("verseledger-group-v1|room|<code>")
      text "ping"          -> "pong" (keep-alive)
      any other text       -> forwarded to every other socket in the room
    403 = this relay doesn't host that group (closed or wrong code)   426 = app too old (min_app_version)
    close code 4000        = the host closed the group (apps stop reconnecting)
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import secrets
import signal
import socket
import ssl
import struct
import sys
import time
from pathlib import Path

VERSION = "0.2.0"
PROTO = "verseledger-group-v1"
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
CODE_PREFIXES = ("DL", "VL")   # DL = SC DataLink; VL = codes made by earlier app versions (still valid)
CODE_RE = re.compile(r"^(DL|VL)(-[0-9A-Z]{4}){4,6}$")
CLOSE_GROUP_CLOSED = 4000

DEFAULTS = {
    "host": "0.0.0.0",          # listen on all network interfaces
    "port": 8787,
    "public_url": "",           # what friends connect to, e.g. ws://203.0.113.7:8787 or wss://relay.example.com
    "groups": [],               # [{"code": "DL-...", "name": "...", "created": "..."}]
    "open": False,              # True = also forward for any group that asks (no code check)
    "min_app_version": "",      # refuse apps older than this, e.g. "0.14.1"
    "max_per_room": 200,
    "max_per_ip": 16,
    "max_connections": 1000,
    "max_message_bytes": 65536,
    "rate_messages": 30,        # per socket per rate_window seconds (apps send about one every 5 s)
    "rate_window": 10,
    "idle_timeout": 180,        # s without any frame (apps ping every 60 s)
    "tls_cert": "",             # optional: serve wss:// directly (or put a tunnel / reverse proxy in front)
    "tls_key": "",
}

log = logging.getLogger("sc-datalink-relay")


# ----------------------------------------------------------------------------- codes (same rules as the app)
def new_code(groups: int = 5) -> str:
    return "DL-" + "-".join("".join(secrets.choice(CODE_ALPHABET) for _ in range(4)) for _ in range(groups))


def normalize_code(code: str) -> str:
    """Same as the app's party.normalize_code: the prefix (DL, or VL from earlier app versions) is part of the
    code and is kept; a code without one gets DL."""
    s = re.sub(r"[^0-9A-Za-z]", "", (code or "").split("@", 1)[0]).upper()
    prefix = "DL"
    for p in CODE_PREFIXES:
        if s.startswith(p) and (len(s) - len(p)) % 4 == 0:
            prefix, s = p, s[len(p):]
            break
    if not s or len(s) % 4:
        return (code or "").strip().upper()
    return prefix + "-" + "-".join(s[i:i + 4] for i in range(0, len(s), 4))


def room_of(code: str) -> str:
    return hashlib.sha256(f"{PROTO}|room|{normalize_code(code)}".encode()).hexdigest()


def parse_version(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "0")[:4])


# ----------------------------------------------------------------------------- config
class Config:
    def __init__(self, path: Path):
        self.path = path
        self.data = dict(DEFAULTS)
        self.mtime = 0.0
        self.load()

    def load(self) -> bool:
        """(Re)load the file. Returns True if it changed."""
        try:
            st = self.path.stat()
        except FileNotFoundError:
            return False
        if st.st_mtime == self.mtime:
            return False
        self.mtime = st.st_mtime
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            log.error("can't read %s (%s) - keeping the previous settings", self.path, e)
            return False
        self.data = {**DEFAULTS, **{k: v for k, v in loaded.items() if k in DEFAULTS}}
        return True

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)
        try:
            os.chmod(self.path, 0o600)   # the codes are secrets
        except OSError:
            pass
        self.mtime = self.path.stat().st_mtime

    def __getitem__(self, k):
        return self.data[k]

    def rooms(self) -> dict[str, str]:
        """room id -> group code, for every hosted group."""
        out = {}
        for g in self.data.get("groups") or []:
            code = normalize_code(g.get("code", ""))
            if CODE_RE.match(code):
                out[room_of(code)] = code
        return out

    def address(self) -> str:
        if self.data.get("public_url"):
            return self.data["public_url"].rstrip("/")
        scheme = "wss" if self.data.get("tls_cert") else "ws"
        return f"{scheme}://YOUR-PUBLIC-ADDRESS:{self.data['port']}"

    def invite(self, code: str) -> str:
        return f"{normalize_code(code)}@{self.address()}"


# ----------------------------------------------------------------------------- WebSocket server
class Conn:
    def __init__(self, reader, writer, room: str, ip: str, cfg: Config):
        self.reader, self.writer, self.room, self.ip, self.cfg = reader, writer, room, ip, cfg
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=256)
        self.closed = False
        self.window_start, self.count = time.monotonic(), 0

    # -- sending (one writer task per socket, so a slow client never blocks the room)
    @staticmethod
    def frame(opcode: int, payload: bytes) -> bytes:
        n = len(payload)
        if n < 126:
            head = struct.pack("!BB", 0x80 | opcode, n)
        elif n < 65536:
            head = struct.pack("!BBH", 0x80 | opcode, 126, n)
        else:
            head = struct.pack("!BBQ", 0x80 | opcode, 127, n)
        return head + payload

    def send_text(self, text: str) -> bool:
        if self.closed:
            return False
        try:
            self.queue.put_nowait(self.frame(0x1, text.encode("utf-8")))
            return True
        except asyncio.QueueFull:
            self.close(1008, "too slow")       # can't keep up: drop it rather than buffer without limit
            return False

    def close(self, code: int = 1000, reason: str = ""):
        if self.closed:
            return
        self.closed = True
        if self.queue.full():                    # a stuck client: drop what it hasn't taken, it's leaving anyway
            while not self.queue.empty():
                self.queue.get_nowait()
        self.queue.put_nowait(self.frame(0x8, struct.pack("!H", code) + reason.encode()[:120]))  # writer stops after it

    async def writer_task(self):
        try:
            while True:
                data = await self.queue.get()
                if data is None:
                    break
                self.writer.write(data)
                await asyncio.wait_for(self.writer.drain(), 10)
                if data[0] & 0x0F == 0x8:       # sent a close frame
                    break
        except Exception:
            pass
        finally:
            self.closed = True
            try:
                self.writer.close()
            except Exception:
                pass

    # -- receiving
    async def read_frame(self):
        b1, b2 = await self.reader.readexactly(2)
        fin, opcode, masked, n = b1 & 0x80, b1 & 0x0F, b2 & 0x80, b2 & 0x7F
        if n == 126:
            n = struct.unpack("!H", await self.reader.readexactly(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", await self.reader.readexactly(8))[0]
        if n > self.cfg["max_message_bytes"]:
            raise ValueError("message too big")
        if not masked:
            raise ValueError("unmasked client frame")
        mask = await self.reader.readexactly(4)
        data = await self.reader.readexactly(n)
        if n:
            m = (mask * (n // 4 + 1))[:n]
            data = (int.from_bytes(data, "big") ^ int.from_bytes(m, "big")).to_bytes(n, "big")
        return bool(fin), opcode, data

    def rate_ok(self) -> bool:
        now = time.monotonic()
        if now - self.window_start > self.cfg["rate_window"]:
            self.window_start, self.count = now, 0
        self.count += 1
        return self.count <= self.cfg["rate_messages"]


class Relay:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.rooms: dict[str, set[Conn]] = {}
        self.per_ip: dict[str, int] = {}
        self.total = 0
        self.allowed = cfg.rooms()

    # -- HTTP
    @staticmethod
    async def respond(writer, status: str, body: str = "", headers: str = ""):
        data = body.encode()
        writer.write(f"HTTP/1.1 {status}\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: {len(data)}\r\n"
                     f"Connection: close\r\n{headers}\r\n".encode() + data)
        try:
            await asyncio.wait_for(writer.drain(), 5)
        except Exception:
            pass
        writer.close()

    async def handle(self, reader, writer):
        peer = writer.get_extra_info("peername") or ("?",)
        ip = str(peer[0])
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
        except Exception:
            writer.close()
            return
        if len(head) > 8192:
            return await self.respond(writer, "431 Request Header Fields Too Large")
        lines = head.decode("latin-1").split("\r\n")
        try:
            method, path, _ = lines[0].split(" ", 2)
        except ValueError:
            return await self.respond(writer, "400 Bad Request")
        hdr = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                hdr[k.strip().lower()] = v.strip()
        path = path.split("?", 1)[0]
        if path == "/health":
            return await self.respond(writer, "200 OK", "ok")
        if path in ("/", ""):
            return await self.respond(writer, "200 OK", f"SC DataLink relay {VERSION}. Add the invite to the SC DataLink app.")
        m = re.fullmatch(r"/ws/([0-9a-f]{64})", path)
        if method != "GET" or not m:
            return await self.respond(writer, "404 Not Found", "not found")
        if hdr.get("upgrade", "").lower() != "websocket" or not hdr.get("sec-websocket-key"):
            return await self.respond(writer, "426 Upgrade Required", "expected a websocket")
        room = m.group(1)
        if room not in self.allowed and not self.cfg["open"]:
            return await self.respond(writer, "403 Forbidden", "this relay doesn't host that group")
        minv = self.cfg["min_app_version"]
        ua = re.search(r"(?:SCDataLink|VerseLedger)/(\d+(?:\.\d+)*)", hdr.get("user-agent", ""))
        if minv and (not ua or parse_version(ua.group(1)) < parse_version(minv)):
            return await self.respond(writer, "426 Upgrade Required", f"update required: SC DataLink {minv} or newer")
        if self.total >= self.cfg["max_connections"] or self.per_ip.get(ip, 0) >= self.cfg["max_per_ip"]:
            return await self.respond(writer, "429 Too Many Requests", "too many connections")
        if len(self.rooms.get(room, ())) >= self.cfg["max_per_room"]:
            return await self.respond(writer, "429 Too Many Requests", "room full")

        accept = base64.b64encode(hashlib.sha1((hdr["sec-websocket-key"] + WS_GUID).encode()).digest()).decode()
        writer.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
        conn = Conn(reader, writer, room, ip, self.cfg)
        self.rooms.setdefault(room, set()).add(conn)
        self.per_ip[ip] = self.per_ip.get(ip, 0) + 1
        self.total += 1
        log.info("join  room %s…  (%d in room, %d total)", room[:8], len(self.rooms[room]), self.total)
        wtask = asyncio.ensure_future(conn.writer_task())
        try:
            await self.serve(conn)
        except (asyncio.IncompleteReadError, ConnectionError, asyncio.TimeoutError, ValueError, OSError):
            pass
        finally:
            conn.close(1000)
            members = self.rooms.get(room)
            if members is not None:
                members.discard(conn)
                if not members:
                    self.rooms.pop(room, None)
            self.per_ip[ip] -= 1
            if not self.per_ip[ip]:
                self.per_ip.pop(ip)
            self.total -= 1
            log.info("leave room %s…  (%d in room, %d total)", room[:8], len(self.rooms.get(room, ())), self.total)
            try:
                await asyncio.wait_for(wtask, 5)
            except Exception:
                wtask.cancel()

    async def serve(self, conn: Conn):
        parts: list[bytes] = []
        while not conn.closed:
            fin, opcode, data = await asyncio.wait_for(conn.read_frame(), self.cfg["idle_timeout"])
            if opcode == 0x8:                                   # close
                code = struct.unpack("!H", data[:2])[0] if len(data) >= 2 else 1000
                conn.close(1000 if code >= 3000 else code)
                return
            if opcode == 0x9:                                   # ping frame -> pong
                conn.queue.put_nowait(Conn.frame(0xA, data)) if not conn.queue.full() else None
                continue
            if opcode == 0xA:
                continue
            if opcode in (0x1, 0x0):                            # text (possibly fragmented)
                parts.append(data)
                if sum(len(p) for p in parts) > self.cfg["max_message_bytes"]:
                    raise ValueError("message too big")
                if not fin:
                    continue
                text = b"".join(parts).decode("utf-8", "replace")
                parts = []
                if text == "ping":
                    conn.send_text("pong")
                    continue
                if not conn.rate_ok():
                    continue                                    # silently drop floods
                for other in list(self.rooms.get(conn.room, ())):
                    if other is not conn:
                        other.send_text(text)
            else:
                raise ValueError("binary frames aren't used")

    # -- config changes while running
    async def watch_config(self):
        while True:
            await asyncio.sleep(5)
            if not self.cfg.load():
                continue
            new = self.cfg.rooms()
            for room in set(self.allowed) - set(new):
                if self.cfg["open"]:
                    continue
                n = 0
                for c in list(self.rooms.get(room, ())):
                    c.close(CLOSE_GROUP_CLOSED, "group closed")
                    n += 1
                log.info("group closed: room %s… (%d members disconnected)", room[:8], n)
            if set(new) - set(self.allowed):
                log.info("groups added: %d", len(set(new) - set(self.allowed)))
            self.allowed = new

    def shutdown(self):
        for members in self.rooms.values():
            for c in list(members):
                c.close(1001, "relay restarting")   # apps reconnect when it's back


# ----------------------------------------------------------------------------- commands
def local_addresses() -> list[str]:
    out = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))   # no packet is sent; just picks the outgoing interface
        out.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return out or ["127.0.0.1"]


def print_invites(cfg: Config):
    groups = cfg["groups"] or []
    if not groups:
        print("No groups yet - run:  python3 datalink_relay.py new-group")
        return
    for g in groups:
        print(f"\n  {g.get('name') or 'group'}  (created {g.get('created', '?')})")
        print(f"    Group code:     {normalize_code(g['code'])}")
        print(f"    Relay address:  {cfg.address()}")
    if not cfg["public_url"]:
        print("\n  Replace YOUR-PUBLIC-ADDRESS with the address your friends can reach - see docs/ - or set it once:")
        print("     python3 datalink_relay.py set-url ws://<your public IP or domain>:%d" % cfg["port"])
        print(f"  On your own network the relay is at: " + ", ".join(f"ws://{a}:{cfg['port']}" for a in local_addresses()))
    print("\n  Friends enter both in SC DataLink: Group tab -> Join a group (Group code + Relay address),")
    print("  or Join... in the app window. Anyone with the code can join and read the group - share it only with")
    print("  people you trust.\n")


def cmd_new_group(cfg: Config, name: str | None):
    code = new_code()
    cfg.data.setdefault("groups", []).append({"code": code, "name": name or f"group {len(cfg['groups']) + 1}",
                                              "created": time.strftime("%Y-%m-%d %H:%M")})
    cfg.save()
    print(f"\nNew group created.\n    Group code:     {code}\n    Relay address:  {cfg.address()}")
    if not cfg["public_url"]:
        print("  (replace YOUR-PUBLIC-ADDRESS - see `python3 datalink_relay.py list`)")
    print("A running relay picks it up within 5 seconds - no restart needed.\n")


def cmd_close_group(cfg: Config, code: str):
    code = normalize_code(code)
    before = len(cfg["groups"])
    cfg.data["groups"] = [g for g in cfg["groups"] if normalize_code(g.get("code", "")) != code]
    if len(cfg["groups"]) == before:
        print(f"No group with code {code} on this relay.")
        return 1
    cfg.save()
    print(f"Closed {code}. A running relay disconnects its members within 5 seconds; their apps show "
          "'the host closed this group' and stop reconnecting.")
    return 0


async def run_relay(cfg: Config):
    relay = Relay(cfg)
    ctx = None
    if cfg["tls_cert"] and cfg["tls_key"]:
        ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        ctx.load_cert_chain(cfg["tls_cert"], cfg["tls_key"])
    server = await asyncio.start_server(relay.handle, cfg["host"], int(cfg["port"]), ssl=ctx,
                                        limit=cfg["max_message_bytes"] + 1024)
    log.info("SC DataLink relay %s listening on %s:%s (%s) - %d group(s)%s", VERSION, cfg["host"], cfg["port"],
             "wss" if ctx else "ws", len(relay.allowed), " + open to any group" if cfg["open"] else "")
    watcher = asyncio.ensure_future(relay.watch_config())
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
        if sig is not None:
            try:
                loop.add_signal_handler(sig, stop.set)
            except (NotImplementedError, RuntimeError):
                pass                                   # Windows: Ctrl+C arrives as KeyboardInterrupt instead
    try:
        await stop.wait()
    finally:
        log.info("shutting down")
        relay.shutdown()
        await asyncio.sleep(0.5)
        watcher.cancel()
        server.close()
        await server.wait_closed()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="SC DataLink relay server", prog="datalink_relay.py")
    ap.add_argument("--config", default=os.environ.get("DATALINK_RELAY_CONFIG", "relay.json"),
                    help="settings + groups file (default: relay.json next to where you run it; env DATALINK_RELAY_CONFIG)")
    ap.add_argument("--port", type=int, default=None, help="port to listen on (default 8787; env DATALINK_RELAY_PORT)")
    ap.add_argument("--host", default=None, help="interface to listen on (default 0.0.0.0 = all)")
    ap.add_argument("-q", "--quiet", action="store_true", help="only log warnings")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("run", help="start the relay (default)")
    ng = sub.add_parser("new-group", help="create a group and print its invite")
    ng.add_argument("--name", default=None)
    cg = sub.add_parser("close-group", help="close a group (members are disconnected)")
    cg.add_argument("code")
    sub.add_parser("list", help="show groups and invites")
    su = sub.add_parser("set-url", help="the address friends connect to, e.g. ws://203.0.113.7:8787")
    su.add_argument("url")
    sub.add_parser("version")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING if a.quiet else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

    cfg = Config(Path(a.config).resolve())
    first = not cfg.path.exists()
    if first:
        cfg.save()
    env_port, env_url = os.environ.get("DATALINK_RELAY_PORT"), os.environ.get("DATALINK_RELAY_PUBLIC_URL")
    if a.port or env_port:
        cfg.data["port"] = int(a.port or env_port)
    if a.host:
        cfg.data["host"] = a.host
    if env_url and not cfg["public_url"]:
        cfg.data["public_url"] = env_url

    cmd = a.cmd or "run"
    if cmd == "version":
        print(VERSION)
        return 0
    if cmd == "new-group":
        cmd_new_group(cfg, a.name)
        return 0
    if cmd == "close-group":
        return cmd_close_group(cfg, a.code)
    if cmd == "list":
        print_invites(cfg)
        return 0
    if cmd == "set-url":
        url = a.url.strip().rstrip("/")
        if not re.match(r"^(wss?|https?)://", url):
            url = "ws://" + url
        cfg.data["public_url"] = url.replace("https://", "wss://").replace("http://", "ws://")
        cfg.save()
        print(f"Invites now use {cfg['public_url']}")
        print_invites(cfg)
        return 0
    if not cfg["groups"] and not cfg["open"]:
        print("First start: creating your group.")
        cmd_new_group(cfg, "my group")
    print_invites(cfg)
    try:
        asyncio.run(run_relay(cfg))
    except KeyboardInterrupt:
        pass
    except OSError as e:
        log.error("can't listen on %s:%s - %s (is something else using the port?)", cfg["host"], cfg["port"], e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
