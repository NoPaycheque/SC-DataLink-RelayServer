# Windows

1. **Install Python 3.8 or newer** from [python.org/downloads](https://www.python.org/downloads/). Tick **"Add python.exe to PATH"** in the installer.
2. **Download this repository** (**Code → Download ZIP**) and unzip it somewhere permanent, e.g. `C:\DataLinkRelay`.
3. **Double-click `deploy\run-relay-windows.bat`.**
   - On the first start it creates your group and prints the **invite**.
   - Windows may ask whether Python may use the network. Allow **private and public** networks, or your friends can't connect.
4. **Make it reachable from the internet:** see [making-it-reachable.md](making-it-reachable.md). Port forwarding to this PC, or Tailscale Funnel, which has a Windows app, both work.
5. **Set the address shown in invites.** Open a terminal in the folder and run:
   ```
   py -3 datalink_relay.py set-url ws://<your public IP or name>:8787
   ```

Keep the window open while your group plays. Closing it stops the relay; members' apps reconnect when it's back.

**Other commands**, from a terminal in the folder, or by passing them to the .bat:
```
py -3 datalink_relay.py list
py -3 datalink_relay.py new-group --name raid
py -3 datalink_relay.py close-group DL-XXXX-...
```

## Start it automatically with Windows
1. Open **Task Scheduler** → **Create Task…**
2. **General:** name it *SC DataLink relay*. Choose **Run whether user is logged on or not**.
3. **Triggers:** **At startup**.
4. **Actions:** Start a program.
   - Program: `py`.
   - Arguments: `-3 datalink_relay.py`.
   - Start in: `C:\DataLinkRelay`.
5. **Settings:** untick **Stop the task if it runs longer than…**.

## Firewall by hand
If you didn't get the prompt, or answered No, run this once in an **administrator** terminal:
```
netsh advfirewall firewall add rule name="SC DataLink relay" dir=in action=allow protocol=TCP localport=8787
```

Also: stop Windows from sleeping while it hosts (**Settings → System → Power**), or the relay goes away with it.
