# Running the workshop: a step-by-step guide

This guide takes you from a fresh clone to a live workshop and back to a clean machine.
Paths are relative to the repository root. `kapibara-spa.<yoursite.com>` stands for the public hostname
you choose; replace `<yoursite.com>` with a domain you control.

The workshop itself (about 30 min of slides, 50 min of play, 15 min of debrief) is described minute by minute
in [FACILITATOR.md](FACILITATOR.md). It contains the solutions, so keep it away from participants.

## 1. What you need

- **A host machine** that stays on, plugged in and awake for the whole session, with Docker and Docker Compose.
  Linux with an NVIDIA GPU is the tested setup (about 6 GB of VRAM for `qwen2.5:7b`). macOS and Windows (WSL)
  work for the app; on CPU, use a smaller model.
- **A domain on Cloudflare** (the free plan is enough) for a stable public URL. Any other tunnel or reverse proxy
  works too if it forwards only port 8000; `deploy/` automates the Cloudflare variant.
- **Two screens or windows:** the dashboard for the projector and the admin panel for you only.
- `make`, `curl` and, optionally, [`uv`](https://docs.astral.sh/uv/) (tests, slides, QR codes).

## 2. One-time setup

### 2.1 Configuration

```bash
cp .env.example .env
```

Edit `.env`:

- `ADMIN_TOKEN`: a long random value, e.g. from `openssl rand -base64 24`. It opens the admin panel.
- `WORKSHOP_CODE`: a short code participants type at check-in, e.g. `kapi-7f3a`. Without it, anyone who finds the
  URL can join and use your GPU. Use a new one for every workshop.
- `PUBLIC_URL`: `https://kapibara-spa.<yoursite.com>`.
- `MAX_PARTICIPANTS`: the size of your group plus a margin.
- `LLM_MODEL`, `OLLAMA_NUM_PARALLEL` and `LLM_CONCURRENCY`: keep the defaults on a GPU with 8 GB or more;
  on smaller machines, see the README.

`.env` is ignored by git. Never commit it and never show it on screen.

### 2.2 Model

```bash
make models
```

Downloads `LLM_MODEL` into `OLLAMA_MODELS_DIR` (default `./data/ollama`). If a host Ollama service is running
outside Docker, stop it before the workshop so both don't compete for VRAM.

### 2.3 Cloudflare named tunnel

Menu names in the Cloudflare dashboard change from time to time; look for the equivalents.

1. In **DNS** for `<yoursite.com>`, make sure there is no existing record named `kapibara-spa`.
2. In **Zero Trust → Networks → Tunnels** (or **Networking → Tunnels**), create a tunnel of type **Cloudflared**,
   name it `kapibara-spa`.
3. On the install screen, choose **Docker** and copy the command with the copy button. Do not run it. Paste only
   the long token after `--token` into `.env` as `TUNNEL_TOKEN=...`. The token is a secret.
4. Run `make run TIME=15m` (next section). When the dashboard shows the connector as connected, continue.
5. Add a **public hostname** (also called *published application* or *route*):

   | Field | Value |
   |---|---|
   | Subdomain | `kapibara-spa` |
   | Domain | `<yoursite.com>` |
   | Type | `HTTP` |
   | URL | `app:8000` |

   Point it **only** at `app:8000`. Never at port 8001 (admin) or 11434 (Ollama).
6. Within a few seconds `https://kapibara-spa.<yoursite.com>` shows the shop.

To close the tunnel, use `deploy/stop.sh tunnel` or `make stop`. Deleting the tunnel in Cloudflare invalidates
the token, and you would have to repeat this section.

### 2.4 Slides

1. Replace `<your name>` and `<yoursite.com>` in `presentation/slides-en.html` (or `slides-pl.html`).
   Adapt or delete slide 2 ("About me").
2. `make qr` writes `presentation/assets/qr.svg` for your `PUBLIC_URL`.
3. Keep "announced live" on the start slide and tell people the workshop code in the room. Don't put the code into
   files you share.
4. `make slides` renders the PDFs.

## 3. Rehearsal (the day before)

### 3.1 Start

```bash
make run TIME=1h
```

The script checks the configuration, starts Ollama and the app, waits for the model to load, opens the tunnel,
checks the public URL and prints:

- the participant URL, the workshop code and a QR code;
- the dashboard (`http://localhost:8000/dashboard`): share this window;
- the admin panel (`http://localhost:8001`): never share this window, it shows prompts and participant data.

On Linux with a systemd user session, a timer closes the tunnel after `TIME` (default `TUNNEL_DURATION`), even after
a reboot. Elsewhere it tells you to close the tunnel yourself.

### 3.2 Play it as a participant

- Open the public URL on a phone **with Wi-Fi off**, so you really come in from the internet.
- A wrong workshop code is rejected, the right one lets you in.
- Solve stage 0, then click **Open stage 1** in admin and check that the phone sees it.
- The dashboard on your computer shows the phone.
- Append `:8001` to the public URL on the phone: the admin panel must **not** open.
- Play stages 1–4 once yourself, so you know what participants will see. [FACILITATOR.md](FACILITATOR.md) lists
  prompts that worked during calibration.

### 3.3 Load test

Run it with your video call and screen sharing active, as on the day:

```bash
(set -a; . ./.env; set +a
 cd app && uv run python ../scripts/loadtest.py --users 30 --stage 3 --duration 120 --think 15 \
   --workshop-code "$WORKSHOP_CODE" --admin-token "$ADMIN_TOKEN")
```

Watch the error count and p95 latency. If replies get slow, lower `MAX_PARTICIPANTS`, use a smaller model or
raise `OLLAMA_NUM_PARALLEL` together with `LLM_CONCURRENCY` if VRAM allows. The load test creates fake
participants (`load…`), so wipe the data afterwards (section 6).

### 3.4 Failure drills

Check in on the phone and score some points first. After each drill, refresh the phone: URL, session and points
must survive.

- **App restart:** `docker compose restart app`
- **Tunnel restart:** `docker restart $(docker ps -q --filter label=com.docker.compose.service=cloudflared)`
- **Network loss:** disconnect the host from the internet for 30 s, then reconnect.
- **Backup internet:** switch the host to a phone hotspot (use another device as the participant).
- **Reboot:** restart the host and log in. Containers come back by themselves within about 2 minutes;
  if not, `make run` brings everything back with the same URL and data.
- **Auto-close:** `make run TIME=2m`. After about 3 minutes the public URL must stop working.

Then clean up: `make wipe`.

## 4. Workshop day

**T−30 min**

1. The host is on mains power, sleep and automatic updates are off.
2. `make run TIME=4h` (enough for the whole session plus a margin).
3. Check the public URL from your phone.
4. Dashboard in the window you will share, admin in a window you will not share. Paste `ADMIN_TOKEN` into admin once.
5. Admin → **LLM health**: errors 0, model loaded.

**During the workshop**

Follow [FACILITATOR.md](FACILITATOR.md). In short: show the URL, QR and code, click **Start practice (T0)**,
open the stages one by one (**Open stage 1–4**), release hints when the funnel stalls, show the **Defense debrief (big screen)**
after each stage, **Freeze scores** at the end and walk through the best shared prompts (**Approve** them first).

Useful admin actions:

- **Pause chat** if the model is overloaded or you need everyone's attention.
- **Rename** or **Disable** for inappropriate nicknames or behaviour.
- **Rejoin code** for someone who lost their session (new browser or device). Send it privately; it works once,
  for 15 minutes.

## 5. After the workshop

```bash
make stop
```

Exports results to `exports/results-<date>.json`, closes the tunnel and stops the containers. The data stays in the
Docker volume until you wipe it.

Exports contain participants' nicknames, prompts and chats. Keep them private, don't publish them without consent,
and delete them when you no longer need them.

## 6. Clean-up

```bash
make wipe            # export once more, then delete containers and the app database
rm exports/*.json    # when you no longer need the results
```

`make wipe` keeps the models. `make clear` deletes the databases without exporting. Remove the public hostname
in Cloudflare if you won't use it again, and restart a host Ollama service if you stopped one.

## Troubleshooting

| Symptom | What to do |
|---|---|
| `make run`: "PUBLIC_URL", "TUNNEL_TOKEN" or "ADMIN_TOKEN" error | Fill in `.env` (section 2.1) |
| `make run`: "No models in …" | `make models`; check `OLLAMA_MODELS_DIR` |
| `make run`: "does not answer yet" | The public hostname is missing or wrong in Cloudflare (2.3), or no internet; `make logs` |
| Error 1033 or 530 at the public URL | The tunnel is not running (`make run`) or was deleted in Cloudflare (new token needed) |
| Error 502 at the public URL | The app doesn't answer: `make logs` |
| Port 8000 or 8001 already in use | Another instance runs: Ctrl+C in the `make dev` terminal or `make stop` |
| "Kapi is very busy" often | Release hints so people need fewer messages, **Pause chat** for a minute, or lower the load (3.3) |
| `errors` rising in admin | `make logs`: usually the model ran out of memory or the endpoint is wrong |
| Participant lost their session | Admin → participants → **Rejoin code** |
| Admin rejects the token | Use the exact `ADMIN_TOKEN` from `.env`; restart the app after changing it |
