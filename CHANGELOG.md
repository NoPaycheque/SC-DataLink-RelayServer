# Changelog

## [0.2.0] - 2026-12-12
First public release. Groups can host shared sightings for SC DataLink 0.15.0 and newer on their own hardware.

### Added
- **`datalink_relay.py`:** one file, Python standard library only. It runs on Windows, Linux, macOS and Raspberry Pi.
  - Commands `run`, `new-group`, `list`, `close-group` and `set-url`.
  - The first start creates a group and prints its invite.
  - Settings are re-read every 5 s, so groups can be added or closed without a restart.
  - Closing a group disconnects its members with close code 4000. Their apps stop and say the host closed the group.
  - Limits per IP, per room and per message, plus a rate limit and an idle timeout. Optional TLS, an `open` mode, and `min_app_version`.
  - Group codes start with `DL-`. `VL-` codes from earlier app versions are still accepted.
- **Deployment:** Docker image and compose file, a systemd service, and a Windows launcher.
- **`cloudflare-worker/`:** the same relay for Cloudflare's free plan, with `GROUP_CODES` as a secret.
- **Guides:** making the relay reachable (port forwarding, DDNS, Tailscale Funnel, Cloudflare Tunnel), Raspberry Pi and Linux, Windows, Docker, Cloudflare, and the wire protocol.
- **Licensed under Apache 2.0** (`LICENSE`, `NOTICE`). The script and the Worker carry a short license header, since they're often copied on their own.
