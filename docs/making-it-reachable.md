# Making your relay reachable

Your relay listens on port **8787** on its own machine. Your friends' apps need to reach it from the internet. There are three ways; pick one.

| | Router changes | Your home IP visible | Address changes? | Cost |
|---|---|---|---|---|
| **A. Port forwarding** | yes | yes | if your ISP changes your IP (fix: DDNS) | free |
| **B. Free tunnel** (Tailscale Funnel or Cloudflare Tunnel) | no | no | no | free |
| **C. Cloudflare Workers** (no hardware) | no | no | no | free plan, see [cloudflare-worker.md](cloudflare-worker.md) |

**Not sure? Use B.** It works even when port forwarding can't (carrier-grade NAT, which is common on mobile, Starlink and some fibre ISPs), and it gives you `wss://`.

Test any setup from **outside** your network, e.g. a phone on mobile data: `https://<your address>/health` (or `http://…:8787/health`) should say `ok`.

---

## A. Port forwarding
1. **Give the relay machine a fixed local IP.** In your router's DHCP settings, reserve an address for it (e.g. `192.168.1.50`). `python3 datalink_relay.py list` shows its current local address.
2. **Forward the port.** In the router, add a rule: external **TCP 8787**, internal **192.168.1.50:8787**. It's usually under *Port Forwarding*, *Virtual Server* or *NAT*. [portforward.com](https://portforward.com/router.htm) has guides per router.
3. **Allow it through the machine's firewall.**
   - **Linux:** `sudo ufw allow 8787/tcp`.
   - **Windows:** allow Python when Windows asks, or see [windows.md](windows.md).
4. **Find your public IP**, e.g. search "what is my ip". Then run `python3 datalink_relay.py set-url ws://<public IP>:8787`.
5. **If your ISP changes your IP now and then, use dynamic DNS.**
   - Free services such as [DuckDNS](https://www.duckdns.org) or [No-IP](https://www.noip.com) give you a name like `mygroup.duckdns.org` that follows your IP. Many routers can update it for you.
   - Then run `set-url ws://mygroup.duckdns.org:8787`, so invites never change.
6. **If it still isn't reachable**, your ISP may use carrier-grade NAT: the WAN address on your router's status page differs from "what is my ip". Port forwarding can't work then. Use B.

`ws://` (no TLS) is fine for SC DataLink, because messages are already end-to-end encrypted by the app. Some networks block unusual ports; B avoids that.

## B. A free tunnel (no router changes)
The tunnel program runs next to the relay, connects **out** to the tunnel service, and gives you a public `https` address. It works behind any router.

### Tailscale Funnel: simplest, no domain needed
1. Install Tailscale on the relay machine ([tailscale.com/download](https://tailscale.com/download)) and log in (a free personal account is enough).
2. Enable Funnel for your tailnet when it asks; the [admin console](https://login.tailscale.com/admin) has the switch.
3. Run: `tailscale funnel --bg 8787`.
4. It prints an address like `https://relay-pi.tail1234.ts.net`. Then run `python3 datalink_relay.py set-url wss://relay-pi.tail1234.ts.net`.

Your friends **don't** need Tailscale; Funnel makes the address public.

### Cloudflare Tunnel: if you have a domain on Cloudflare
1. In the Cloudflare dashboard: **Zero Trust → Networks → Tunnels → Create a tunnel** (type *Cloudflared*). Install the connector on the relay machine with the command it shows.
2. Add a **public hostname**: `relay.yourdomain.com` → service `http://localhost:8787`.
3. Run `python3 datalink_relay.py set-url wss://relay.yourdomain.com`.

WebSockets work through Cloudflare Tunnel by default. (Cloudflare's no-account "quick tunnels" give a random address every restart, so you'd have to re-send invites each time. Use a named tunnel.)

## TLS without a tunnel (advanced)
If you have a domain pointing at your IP and a certificate (e.g. from Let's Encrypt or certbot), set `tls_cert` and `tls_key` in `relay.json` to the PEM files and restart. Then use `wss://yourdomain:8787` in `set-url`. You can also put the relay behind a reverse proxy you already run (nginx, Caddy, Traefik) that forwards WebSocket upgrades for `/ws/` to `localhost:8787`.
