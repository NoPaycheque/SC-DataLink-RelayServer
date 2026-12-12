# Wire protocol (for developers)

This protocol is shared by `datalink_relay.py`, `cloudflare-worker/` and the SC DataLink app's `RelayTransport` (`app/party.py`). Keep all three compatible.

## Group code and relay address
The app's **Join a group** has two fields:
```
Group code     = "DL-" (or "VL-" from earlier app versions) + 4 to 6 blocks of 4 characters from 23456789ABCDEFGHJKLMNPQRSTUVWXYZ   (generated: 5 blocks = 100 bits)
Relay address  = ws://host:port | wss://host | http(s)://… (treated as ws/wss) | host:port (ws:// assumed)
```
- **An empty relay address** means the public Nostr relays.
- **The older one-string form `code@address`** is still accepted in the code field.
- **Normalizing a code:**
  1. drop everything from `@`;
  2. keep only letters and digits, upper-cased;
  3. take a leading `DL` or `VL` as the prefix. It is part of the code; no prefix means `DL`.
  4. regroup the rest in fours with `-`.

## Rooms
`room = sha256("verseledger-group-v1|room|" + normalized code)`, as 64 hex characters. The relay knows which rooms it hosts, but apps never send it the code itself.

## HTTP and WebSocket
| Request | Response |
|---|---|
| `GET /health` | `200 ok` |
| `GET /ws/<room>` with a WebSocket upgrade | `101` and you're in the room |
| | `403` if the room isn't hosted (closed group or wrong code). **Apps stop and ask for a new invite** |
| | `426` if the `User-Agent: SCDataLink/<version>` is older than `min_app_version`. Apps wait for their update |
| | `429` if the room is full or there are too many connections |

Inside a room:
- **Text `ping`** gets the answer `pong`. The app sends one every 60 s.
- **Any other text frame** is forwarded unchanged to every other socket in the room.
- **Binary frames** aren't used.
- **Close code `4000`** means the host closed the group. **Apps stop reconnecting.**
- **Any other close or drop:** apps reconnect with backoff (2 s doubling to 60 s), and give up after 8 failed attempts in a row (about 4 minutes) until the user clicks Retry.

## Messages (what the relay forwards but can't read)
Envelope v2 from the app: `{"v": 2, "n": <nonce>, "c": <ciphertext>}`.
- **Encryption:** ChaCha20-Poly1305, with the key from scrypt(code) and HKDF, and associated data `vl2|<tag>`.
- **Inside the ciphertext:** the sender's handle, their Ed25519 public key, a timestamp, the payload and a signature.
- **On receipt, apps drop:** messages older than 10 minutes, repeated nonces, and keys that changed for a known handle.

The details are in the app repository: `docs/sharing-and-relay.md`.
