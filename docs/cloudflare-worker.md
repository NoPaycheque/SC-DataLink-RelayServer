# Run the relay on Cloudflare Workers (free, no hardware)

The `cloudflare-worker/` folder is the same relay as `datalink_relay.py`, built for Cloudflare's servers. It's always online and fits in the **free plan** for a normal group. Keep-alive pings are answered by Cloudflare without running your code.

**You need:**
- a free [Cloudflare account](https://dash.cloudflare.com/sign-up);
- [Node.js](https://nodejs.org) (LTS) on your PC, only for deploying.

## 1. Deploy
In a terminal, in the `cloudflare-worker` folder:
```
npm install
npx wrangler login        # opens your browser to allow access to your Cloudflare account
npx wrangler deploy
```
Wrangler prints your relay's address, e.g. `https://sc-datalink-relay.yourname.workers.dev`.

## 2. Create a group code
The Worker doesn't make codes itself. Make one with the app or the relay script:
- **In SC DataLink:** **Create group** on the Group tab, then **Show** to see the code. Only use the part before any `@`. Or:
- **With the relay script:** `python3 datalink_relay.py --config scratch.json new-group`, which prints the invite. Copy the `DL-…` part, then delete `scratch.json`.

## 3. Tell the Worker its group(s)
In the Cloudflare dashboard:
1. Go to **Workers & Pages → sc-datalink-relay → Settings → Variables and Secrets → Add**.
2. Choose type **Secret**, name `GROUP_CODES`, and paste the code as the value. For several groups, put one code per line.
3. Click **Deploy**.

Set it in the dashboard rather than with `wrangler secret put` from a script: piping a value in can add an invisible newline.

## 4. Invite your friends
Send them two things:
```
Group code:     DL-7K3M-Q9XD-2HWT-P4NB-R8CF
Relay address:  wss://sc-datalink-relay.yourname.workers.dev
```
They enter them in SC DataLink: **Group tab → Join a group**. The code goes in **Group code** and the address in **Relay address**.

## Closing a group
1. Remove its code from `GROUP_CODES` and click **Deploy**. Nobody can join with it any more.
2. To also kick out members who are connected right now, redeploy the Worker with `npx wrangler deploy`. That restarts the rooms; the apps try to reconnect, get refused, and show "this relay doesn't host your group".

## Options
- **Own domain:** in the dashboard, go to the Worker → **Settings → Domains & Routes → Add → Custom domain** (the domain must be on Cloudflare). Then use `wss://relay.yourdomain.com` in invites.
- **Refuse old apps:** set `MIN_APP_VERSION` under `[vars]` in `wrangler.toml` (e.g. `"0.14.1"`) and run `npx wrangler deploy`.
- **Test locally:** run `npx wrangler dev --port 8787`, and join with `DL-…@ws://127.0.0.1:8787`.

## Free plan limits
- 100,000 requests a day. A WebSocket connection counts once, and pings answered by Cloudflare don't count.
- Durable Object time is counted only while messages are handled; between messages the rooms sleep. SC DataLink's first test group, 30-40 players playing for hours daily, ran on the free plan this way.
