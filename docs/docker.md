# Docker

The image runs on x86-64 and ARM, including Raspberry Pi 4 and 5 and most NAS boxes (Synology, QNAP, Unraid, TrueNAS).

```bash
git clone https://github.com/NoPaycheque/SC-DataLink-RelayServer.git
cd SC-DataLink-RelayServer
mkdir -p data && sudo chown 10001 data      # the container runs as user 10001 and keeps relay.json here
docker compose up -d
docker compose logs relay                   # the first start prints your group's invite
```

Set your public address once (see [making-it-reachable.md](making-it-reachable.md)). Either edit `DATALINK_RELAY_PUBLIC_URL` in `docker-compose.yml` and run `docker compose up -d` again, or:
```bash
docker compose exec relay python datalink_relay.py set-url ws://<public IP or name>:8787
```

## Commands
```bash
docker compose exec relay python datalink_relay.py list
docker compose exec relay python datalink_relay.py new-group --name raid
docker compose exec relay python datalink_relay.py close-group DL-XXXX-...
```

## Updating
```bash
git pull && docker compose up -d --build
```

## Without compose
```bash
docker build -t sc-datalink-relay .
docker run -d --name sc-datalink-relay --restart unless-stopped -p 8787:8787 -v "$PWD/data:/data" sc-datalink-relay
```

Your settings and group codes are in `data/relay.json`. Back that file up.
