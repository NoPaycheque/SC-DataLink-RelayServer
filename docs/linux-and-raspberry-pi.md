# Raspberry Pi and Linux

Any Raspberry Pi with networking, on Raspberry Pi OS, or any Debian, Ubuntu, Fedora or Arch box. The relay only passes small messages along (about one per player every few seconds) and uses little CPU or memory.

## 1. Install
Raspberry Pi OS and most Linux systems already have Python 3. Check with `python3 --version`; 3.8 or newer is fine.
```bash
sudo useradd --system --home /opt/sc-datalink-relay --shell /usr/sbin/nologin datalinkrelay
sudo mkdir -p /opt/sc-datalink-relay
sudo curl -L -o /opt/sc-datalink-relay/datalink_relay.py \
  https://raw.githubusercontent.com/NoPaycheque/SC-DataLink-RelayServer/main/datalink_relay.py
sudo chown -R datalinkrelay /opt/sc-datalink-relay
```
(Or copy `datalink_relay.py` over with `scp` or a USB stick.)

## 2. Create your group and see the invite
```bash
sudo -u datalinkrelay python3 /opt/sc-datalink-relay/datalink_relay.py --config /opt/sc-datalink-relay/relay.json new-group --name "my group"
```

## 3. Start at boot (systemd)
```bash
sudo curl -L -o /etc/systemd/system/sc-datalink-relay.service \
  https://raw.githubusercontent.com/NoPaycheque/SC-DataLink-RelayServer/main/deploy/sc-datalink-relay.service
sudo systemctl daemon-reload
sudo systemctl enable --now sc-datalink-relay
systemctl status sc-datalink-relay          # should say active (running)
journalctl -u sc-datalink-relay -f          # live log (Ctrl+C to stop watching)
```
The service restarts the relay if it ever stops, and starts it after a reboot or power cut.

## 4. Make it reachable
Follow [making-it-reachable.md](making-it-reachable.md). Then set the address used in invites:
```bash
sudo -u datalinkrelay python3 /opt/sc-datalink-relay/datalink_relay.py --config /opt/sc-datalink-relay/relay.json set-url ws://<public IP or name>:8787
```
If you use a firewall: `sudo ufw allow 8787/tcp`. With a tunnel you don't need to open anything.

## Everyday commands
Every command uses `--config /opt/sc-datalink-relay/relay.json` and runs as the relay user. A shell alias saves typing:
```bash
alias dlrelay='sudo -u datalinkrelay python3 /opt/sc-datalink-relay/datalink_relay.py --config /opt/sc-datalink-relay/relay.json'
dlrelay list                      # groups + invites
dlrelay new-group --name raid     # another group
dlrelay close-group DL-XXXX-...   # close one (members are disconnected)
```
Changes apply within 5 seconds; no restart is needed.

## Updating
```bash
sudo curl -L -o /opt/sc-datalink-relay/datalink_relay.py \
  https://raw.githubusercontent.com/NoPaycheque/SC-DataLink-RelayServer/main/datalink_relay.py
sudo systemctl restart sc-datalink-relay
```
Members' apps reconnect on their own after a restart.

## Tips
- **Keep the Pi updated:** `sudo apt update && sudo apt full-upgrade`.
- **Use a wired connection** if you can. Wi-Fi power saving on a Pi can drop idle connections.
- **Back up `/opt/sc-datalink-relay/relay.json`.** It holds your group codes; if you lose it, everyone needs a new invite.
