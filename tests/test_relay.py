"""Tests for datalink_relay.py - standard library only (run: python3 -m unittest discover -s tests)."""
import base64
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import datalink_relay as vr  # noqa: E402


class WS:
    """Tiny WebSocket client (text frames, masking, close codes) - just enough to test the relay."""

    def __init__(self, port, room, ua="SCDataLink/9.9.9"):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /ws/{room} HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: {ua}\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.s.recv(1)
            if not chunk:
                break
            head += chunk
        self.status = int(head.split(b" ", 2)[1]) if head else 0
        if self.status != 101:
            self.close()

    def send(self, text):
        data, mask = text.encode(), os.urandom(4)
        n = len(data)
        head = struct.pack("!BB", 0x81, 0x80 | n) if n < 126 else struct.pack("!BBH", 0x81, 0x80 | 126, n)
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _exact(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.s.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("closed")
            buf += chunk
        return buf

    def recv(self):
        """('text', str) or ('close', code)."""
        b1, b2 = self._exact(2)
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack("!H", self._exact(2))[0]
        data = self._exact(n)
        if b1 & 0x0F == 0x8:
            return "close", struct.unpack("!H", data[:2])[0] if len(data) >= 2 else 1000
        return "text", data.decode()

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        self.code = vr.new_code()
        self.cfg = Path(self.tmp.name) / "relay.json"
        self.cfg.write_text(json.dumps({"host": "127.0.0.1", "port": self.port, "min_app_version": "0.14.1",
                                        "groups": [{"code": self.code, "name": "t"}]}))
        self.proc = subprocess.Popen([sys.executable, str(HERE / "datalink_relay.py"), "--config", str(self.cfg), "-q"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        self.room = vr.room_of(self.code)

    def tearDown(self):
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.tmp.cleanup()

    def test_codes_match_the_app(self):
        self.assertEqual(vr.normalize_code(" vl abcd efgh jklm npqr stuv@ws://x"), "VL-ABCD-EFGH-JKLM-NPQR-STUV")
        self.assertEqual(vr.room_of("VL-ABCD-EFGH-JKLM-NPQR-STUV"),
                         __import__("hashlib").sha256(b"verseledger-group-v1|room|VL-ABCD-EFGH-JKLM-NPQR-STUV").hexdigest())
        self.assertTrue(vr.CODE_RE.match(vr.new_code()) and vr.new_code().startswith("DL-"))
        self.assertEqual(vr.normalize_code("ABCDEFGHJKLMNPQRSTUV"), "DL-ABCD-EFGH-JKLM-NPQR-STUV")

    def test_forwards_within_a_room_and_answers_ping(self):
        a, b = WS(self.port, self.room), WS(self.port, self.room)
        self.assertEqual((a.status, b.status), (101, 101))
        a.send('{"v":2,"n":"x","c":"y"}')
        self.assertEqual(b.recv(), ("text", '{"v":2,"n":"x","c":"y"}'))
        a.send("ping")
        self.assertEqual(a.recv(), ("text", "pong"))
        a.close(), b.close()

    def test_refuses_other_groups_and_old_apps(self):
        self.assertEqual(WS(self.port, vr.room_of(vr.new_code())).status, 403)
        self.assertEqual(WS(self.port, self.room, ua="VerseLedger/0.13.10").status, 426)
        self.assertEqual(WS(self.port, self.room, ua="VerseLedger/0.14.1").status, 101)   # earlier name, new enough
        self.assertEqual(WS(self.port, self.room, ua="curl/8").status, 426)

    def test_close_group_disconnects_members_with_4000(self):
        a = WS(self.port, self.room)
        self.assertEqual(a.status, 101)
        r = subprocess.run([sys.executable, str(HERE / "datalink_relay.py"), "--config", str(self.cfg), "close-group",
                            self.code.lower()], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        a.s.settimeout(15)
        self.assertEqual(a.recv(), ("close", vr.CLOSE_GROUP_CLOSED))
        self.assertEqual(WS(self.port, self.room).status, 403)     # and nobody gets back in

    def test_new_group_is_picked_up_without_restart(self):
        r = subprocess.run([sys.executable, str(HERE / "datalink_relay.py"), "--config", str(self.cfg), "new-group"],
                           capture_output=True, text=True)
        code = vr.normalize_code(r.stdout.split("Group code:")[1].split()[0])
        self.assertIn("Relay address:", r.stdout)
        time.sleep(6)                                               # config is re-read every 5 s
        self.assertEqual(WS(self.port, vr.room_of(code)).status, 101)

    def test_health(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        s.sendall(b"GET /health HTTP/1.1\r\nHost: x\r\n\r\n")
        self.assertTrue(s.recv(1024).endswith(b"ok"))
        s.close()


if __name__ == "__main__":
    unittest.main()
