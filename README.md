<p align="center"><img src="branding/sc-datalink-github-banner-v2.svg" alt="SC DataLink" width="100%"></p>

# SC DataLink Relay Server

Host the **group datalink** (kills, losses, deaths and mining your group shares) for your own Star Citizen group on your own machine. This is the companion to the [SC DataLink](https://github.com/NoPaycheque/SC-DataLink) app.

Your group's apps connect to your relay. The relay passes their messages to each other: who's around, who's hostile, who died where. It runs on anything with Python 3.8+: a Raspberry Pi, a Linux box or VPS, a NAS with Docker, a Windows or Mac PC. It's **one file** and needs nothing installed beyond Python.

## Do you need this?
The SC DataLink app already works with no server at all. Choose how your group connects:

| Option | Setup | Always online | Who controls it |
|---|---|---|---|
| **Built-in public relays** (default in the app) | None: **Create group** in the app, share the code | Yes. Several public [Nostr](https://nostr.com) relays at once | Volunteers who run public relays |
| **This relay server, on your hardware** | 10-30 min: run it, make it reachable (see below) | While your machine is on | You |
| **This relay on Cloudflare Workers** ([guide](docs/cloudflare-worker.md)) | 15 min, free account, no hardware | Yes | You (on Cloudflare's free plan) |

Run your own when you want a relay you control, one that stays up as long as you keep it running, with groups you can close.

## Quick start (any OS)
```
python3 datalink_relay.py
```
- **Windows:** double-click `deploy\run-relay-windows.bat`.
- **Docker:** `docker compose up -d`, then `docker compose logs relay`.

The first start creates a group and prints what your friends need:
```
  my group  (created 2026-12-12 14:03)
    Group code:     DL-7K3M-Q9XD-2HWT-P4NB-R8CF
    Relay address:  ws://YOUR-PUBLIC-ADDRESS:8787
```
1. **Make the relay reachable from the internet** with one of:
   - port forwarding on your router,
   - a free tunnel (no router changes),
   - Cloudflare.

   [docs/making-it-reachable.md](docs/making-it-reachable.md) walks through each.
2. **Tell the relay its public address** once, so it prints the right one: `python3 datalink_relay.py set-url ws://203.0.113.7:8787`, or `set-url wss://relay.example.com` behind a tunnel or TLS.
3. **Send your friends the group code and the relay address.** In SC DataLink they open **Group tab → Join a group** (or **Join…** in the app window) and enter both: the code in **Group code**, the address in **Relay address**. From then on the app connects on every start; there's nothing else to do.

## Commands
| Command | What it does |
|---|---|
| `python3 datalink_relay.py` | Run the relay (`run` is the default) |
| `python3 datalink_relay.py new-group [--name raid-night]` | Add another group; prints its invite. A running relay picks it up within 5 s |
| `python3 datalink_relay.py list` | All groups and their invites |
| `python3 datalink_relay.py close-group DL-XXXX-…` | Close a group. Its members are disconnected and their apps show **"the host closed this group"** and stop reconnecting |
| `python3 datalink_relay.py set-url <address>` | The address shown in invites |
| `--config path`, `--port`, `--host`, `-q` | Settings file (default `relay.json` in the current folder), port (default 8787), interface, quiet logs |

Environment variables, for Docker and services: `DATALINK_RELAY_CONFIG`, `DATALINK_RELAY_PORT`, `DATALINK_RELAY_PUBLIC_URL`.

**What members see:**
- If the relay is **down**, apps retry for about 4 minutes, then stop with "couldn't reach the group's relay" and a **Retry** button.
- If you **restart** the relay, apps reconnect on their own.
- If you **close** a group, or a member has an old or wrong invite, the app stops and asks for a new invite.

## Settings (`relay.json`)
Created on first start. It's re-read every 5 s, so edits apply without a restart, except for `host`, `port` and the TLS files.

| Key | Default | |
|---|---|---|
| `groups` | one created on first start | `[{"code", "name", "created"}]`. **The codes are secrets.** The file is created readable by its owner only |
| `public_url` | "" | The address in invites, e.g. `ws://203.0.113.7:8787` or `wss://relay.example.com` |
| `host`, `port` | `0.0.0.0`, 8787 | Where to listen |
| `open` | false | `true` also relays for groups you didn't create, which makes it a public relay. Content stays encrypted either way |
| `min_app_version` | "" | Refuse older SC DataLink apps (e.g. `"0.14.1"`) |
| `tls_cert`, `tls_key` | "" | PEM files to serve `wss://` directly. Usually a tunnel or reverse proxy handles TLS instead |
| `max_per_room`, `max_per_ip`, `max_connections` | 200, 16, 1000 | Connection limits |
| `max_message_bytes`, `rate_messages`, `rate_window`, `idle_timeout` | 65536, 30, 10, 180 | Message limits (the app sends about one message every 5 s) |

## Security and privacy
- **The relay can't read your group's messages.** Apps encrypt everything (ChaCha20-Poly1305) and sign it (Ed25519) with keys derived from the group code. The code itself never reaches the relay: apps ask for a room named by a **hash** of the code.
- **It stores nothing and logs no content.** Logs show only joins and leaves per room, with a short prefix of the room hash.
- **Anyone with an invite can join and read the group.** Share invites only with people you trust. To lock someone out, close the group and create a new one.
- **Hardening:** it only accepts rooms of groups you created (unless `open`). It limits connections per IP and room, message size and message rate, and drops idle sockets.
- **An open port is still an open port.** Keep the machine updated, run the relay as a normal user (the service file and Docker image do this), and prefer a tunnel if you'd rather not open your router.

## Guides
- [Making it reachable](docs/making-it-reachable.md): port forwarding, DDNS, free tunnels, TLS.
- [Raspberry Pi / Linux](docs/linux-and-raspberry-pi.md): install, start at boot (systemd), firewall, updating.
- [Windows](docs/windows.md): run it, start with Windows, firewall.
- [Docker](docs/docker.md): any Docker host, including NAS boxes.
- [Cloudflare Workers](docs/cloudflare-worker.md): no hardware, free plan.
- [Protocol](docs/protocol.md): for developers. The wire protocol shared by this relay, the Worker and the app.

## License
© 2026 PartialLaugh, licensed under the [Apache License 2.0](LICENSE). If you redistribute it or build on it, include the [NOTICE](NOTICE) file and credit the SC DataLink Relay Server with a link to this repository.

`datalink_relay.py` uses only the Python standard library. The Cloudflare Worker version uses only the Workers runtime; `wrangler`, under its own license, is a development tool and isn't included.

## Tests
`python3 -m unittest discover -s tests`. They use only the standard library and start a real relay on a random local port.
