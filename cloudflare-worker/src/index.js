// Copyright 2026 PartialLaugh - https://github.com/NoPaycheque/SC-DataLink-RelayServer
// SPDX-License-Identifier: Apache-2.0   (see LICENSE and NOTICE in the repository)
/**
 * SC DataLink relay - Cloudflare Workers version (free plan, no hardware of your own).
 * Same wire protocol as datalink_relay.py:
 *
 *   GET /health          -> "ok"
 *   GET /ws/<64 hex>     -> WebSocket into that group's room (Durable Object)
 *
 * Only rooms of the group codes in the GROUP_CODES secret are accepted (one code per line, or comma-separated):
 *   room id = sha256("verseledger-group-v1|room|<code>")  - the same value the app computes, so the relay never
 *   needs the code to travel. Messages are encrypted and signed by the apps; the relay only forwards them.
 * Optional var MIN_APP_VERSION refuses older apps (HTTP 426).
 */

const MAX_SOCKETS_PER_ROOM = 200;
const MAX_MESSAGE_CHARS = 65536;
const RATE_WINDOW_MS = 10_000;
const RATE_MAX_MESSAGES = 30;       // per socket per window - apps send about one message every 5 s

export class Room {
  constructor(ctx, env) {
    this.ctx = ctx;
    // Keep-alive pings are answered by Cloudflare itself without waking this object (no compute time).
    this.ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
  }

  async fetch(request) {
    if (request.headers.get("Upgrade") !== "websocket") return new Response("expected a websocket", { status: 426 });
    if (this.ctx.getWebSockets().length >= MAX_SOCKETS_PER_ROOM) return new Response("room full", { status: 429 });
    const [client, server] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server);   // hibernation API: sleeps between messages - stays inside the free plan
    server.serializeAttachment({ windowStart: Date.now(), count: 0 });
    return new Response(null, { status: 101, webSocket: client });
  }

  broadcast(from, text) {
    for (const ws of this.ctx.getWebSockets()) {
      if (ws === from) continue;
      try { ws.send(text); } catch (_) { /* closing */ }
    }
  }

  async webSocketMessage(ws, message) {
    if (typeof message !== "string" || message.length > MAX_MESSAGE_CHARS) { ws.close(1009, "message too big"); return; }
    const a = ws.deserializeAttachment() || { windowStart: Date.now(), count: 0 };
    const now = Date.now();
    if (now - a.windowStart > RATE_WINDOW_MS) { a.windowStart = now; a.count = 0; }
    a.count += 1;
    ws.serializeAttachment(a);
    if (a.count > RATE_MAX_MESSAGES) return;           // silently drop floods
    if (message === "ping") { try { ws.send("pong"); } catch (_) {} return; }
    this.broadcast(ws, message);
  }

  async webSocketClose(ws, code, reason) { try { ws.close(code, reason); } catch (_) {} }
  async webSocketError(ws) { try { ws.close(1011, "error"); } catch (_) {} }
}

function normalizeCode(code) {
  // Same as the app's party.normalize_code: the prefix (DL, or VL from earlier app versions) is part of the code.
  let s = String(code || "").split("@")[0].replace(/[^0-9A-Za-z]/g, "").toUpperCase();
  let prefix = "DL";
  for (const p of ["DL", "VL"]) {
    if (s.startsWith(p) && (s.length - p.length) % 4 === 0) { prefix = p; s = s.slice(p.length); break; }
  }
  if (!s || s.length % 4) return String(code || "").trim().toUpperCase();
  return prefix + "-" + s.match(/.{4}/g).join("-");
}

async function sha256hex(text) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

let cache = null;
async function allowedRooms(env) {
  const raw = String(env.GROUP_CODES || "");
  if (cache && cache.raw === raw) return cache.rooms;
  const codes = raw.split(/[\s,;]+/).map(normalizeCode).filter((c) => /^(DL|VL)(-[0-9A-Z]{4}){4,6}$/.test(c));
  const rooms = new Set(await Promise.all(codes.map((c) => sha256hex(`verseledger-group-v1|room|${c}`))));
  cache = { raw, rooms };
  return rooms;
}

function versionLess(a, b) {
  const x = String(a).split(".").map(Number), y = String(b).split(".").map(Number);
  for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) < (y[i] || 0);
  return false;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/health") return new Response("ok");
    const m = url.pathname.match(/^\/ws\/([0-9a-f]{64})$/);
    if (!m) return new Response("SC DataLink relay. Add the invite to the SC DataLink app.", { status: 404 });
    if (!(await allowedRooms(env)).has(m[1])) return new Response("this relay doesn't host that group", { status: 403 });
    const ua = (request.headers.get("User-Agent") || "").match(/(?:SCDataLink|VerseLedger)\/(\d+(?:\.\d+)*)/);
    if (env.MIN_APP_VERSION && (!ua || versionLess(ua[1], env.MIN_APP_VERSION))) {
      return new Response(`update required: SC DataLink ${env.MIN_APP_VERSION} or newer`, { status: 426 });
    }
    return env.ROOMS.get(env.ROOMS.idFromName(m[1])).fetch(request);
  },
};
