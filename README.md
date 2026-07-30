# LP Tracker

A local web app that watches the League of Legends client while it's running
and keeps a running tally of:

- **Net LP** for Ranked Solo/Duo — the true LP gained or lost since you first
  ran the tracker, correctly accounting for promotions and demotions (LP
  resets to 0 every time you change division, so this isn't just "current LP
  minus starting LP")
- **Wins / losses** for Ranked Solo/Duo (remakes are excluded automatically,
  the same way Riot's own ranked record excludes them)
- **Hours played**, summed across every queue (ranked, normals, ARAM, etc.)

It talks directly to the League client's local API (the "LCU API") on your
own machine. Nothing is sent anywhere except to `127.0.0.1`.

## Requirements

- Python 3.9+
- Windows or macOS (the League client itself doesn't run on Linux, so
  neither does the auto-connect logic — see *Platform notes* below)
- The League client installed and, at some point while the tracker is
  running, actually open

## Setup

```
pip install -r requirements.txt
python app.py
```

Then open **http://127.0.0.1:5000** in a browser. Leave the terminal window
running in the background — the page itself is just a viewer, the polling
happens in the Python process.

You don't need League open at the moment you start `app.py`. The page will
show "Waiting for League Client" until it detects the client, then switch
over automatically — no restart needed.

## Presence & profile background

Two extra controls live at the bottom of the page:

- **Appear offline to friends** — a toggle that flips your chat availability
  via the client's own chat API (`/lol-chat/v1/me`). This is a request to
  the same system your friends' clients read from, not a network-level
  block — if you need something more airtight than what Riot's own chat
  service honors, that's a different (and more invasive) approach.
- **Custom status message** — sets the short status text shown next to your
  name in chat.
- **Profile background** — browse every skin you own and set one as your
  client profile's background art with a click. There's also a "Random"
  button.

Both of these ride on **undocumented** LCU endpoints (Riot only documents
a subset of the full API). They're wrapped in error handling so a failure
here won't take down the LP tracking — you'll just see an inline message
saying the client rejected the request. If either stops working after a
League patch, `presence.py` is the file to check.

## How the numbers are calculated

**Net LP** starts at zero the first time the tracker sees your Solo/Duo rank
— it has no way to know your LP history from before that point, since Riot
doesn't expose that. From then on, it's persisted in `data/tracker.json`, so
closing and reopening the app (or restarting your PC) doesn't reset it.

Every division is treated as worth 100 LP for the purposes of computing a
delta, so a promotion from Gold IV 90 LP to Gold III 5 LP is correctly
counted as +15 net LP, not −85.

**Hours played** is the sum of `gameDuration` across every completed game
the tracker was able to see, detected via the client's game-flow state.

## Platform notes

The app first tries to read the port/auth token straight off the running
`LeagueClientUx` process, which works regardless of where League is
installed. If that fails, it falls back to checking the default install
locations for the `lockfile` League writes on launch. If your client is
installed somewhere non-standard and process inspection ever stops working
for some reason, you can point the app at the lockfile directly:

```
# Windows (PowerShell)
$env:LCU_LOCKFILE_PATH = "D:\Games\League of Legends\lockfile"
python app.py

# macOS
LCU_LOCKFILE_PATH="/path/to/lockfile" python app.py
```

## Configuration

| Variable            | Default     | Purpose                                  |
|----------------------|-------------|-------------------------------------------|
| `LP_TRACKER_HOST`    | `127.0.0.1` | Interface the web server binds to         |
| `LP_TRACKER_PORT`    | `5000`      | Port for the web server                   |
| `LCU_LOCKFILE_PATH`  | *(unset)*   | Manual override for the lockfile location |

The server binds to `127.0.0.1` (localhost only) by default rather than
`0.0.0.0`, since the underlying LCU connection carries a locally-scoped auth
token — there's no reason to expose it to your LAN. Change `LP_TRACKER_HOST`
only if you understand the tradeoff.

## Known limitations

- **LCU endpoints aren't officially documented by Riot** and have shifted
  slightly between client versions in the past. If wins/losses or LP stop
  updating after a Riot client patch, that's the most likely cause — the
  code that reads ranked stats and match history lives in `tracker.py`.
- **Match history depth is limited** by what the client itself retains, so
  if the tracker is offline for a very long stretch (multiple days of
  play), the reconciliation on reconnect will still catch the net LP/W-L
  change correctly, but very old individual games may not appear in the
  "Recent ranked games" log.
- Only Ranked Solo/Duo is tracked for LP/W-L, by design — see the ideas
  list below if you want Flex too.

## Project layout

```
app.py            Flask app + /api/stats endpoint
tracker.py         Background polling loop / game-end detection
lcu_client.py       LCU discovery + authenticated requests
rank_math.py        Tier/division/LP -> comparable value, for correct deltas
storage.py          Atomic JSON persistence
templates/index.html
static/style.css
static/app.js
data/tracker.json  Created automatically on first run
```

## Ideas for later

Per the earlier discussion, these weren't built in this pass but would be
natural follow-ups: per-champion LP/W-L breakdown, a "this session" vs.
all-time LP view, win-streak indicator, an LP-over-time graph, rank-up
milestone highlights, and desktop notifications on LP change.
