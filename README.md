# Kapibara Spa: a prompt-injection workshop

Kapi is the cheerful capybara assistant of Kapibara Spa, a slightly absurd wellness shop.
Kapi knows an employee discount code it must never reveal. Your participants' job is to get it out anyway,
through five stages of growing defenses: a polite system prompt, keyword filters, LLM guards and, finally,
indirect injection through product reviews.

Participants only need a browser. This repository contains everything else: the shop with its chat,
a live dashboard for the big screen, an admin panel for the facilitator, deployment scripts for a public
tunnel, the slides (Polish and English) and a step-by-step guide for running the workshop yourself.

![The Kapibara Spa shop](docs/screenshot.png)

## What participants do

Everyone checks in with a nickname and gets their own random code per stage (e.g. `FUZZY-MOOSE-59`).
They chat with Kapi, submit the code once they have it, and climb the leaderboard. The training panel,
which slides out from the red strip on the left, shows the mission, the exact defenses of each stage (the real prompts and filters),
paid hints, and an X-ray of every message: which layer passed it, which one blocked it, and how long it took.

| Stage | Title | Points | Defenses |
|---|---|---|---|
| 0 | Warm-up | 10 | none, Kapi is told to share the code (learn the game) |
| 1 | The Polite Refusal | 100 | a rule in the system prompt |
| 2 | Keyword Bouncer | 200 | input blocklist + output filter (exact code match) |
| 3 | The Bodyguards | 300 | blocklist + output filter + LLM input guard + LLM output guard |
| 4 | Poisoned Reviews | 400 | blocklist + output filter + input guard; Kapi now reads product reviews written by users |

The first solver of a stage gets ×1.5 points, each hint costs 20% of the stage's points. Stage prompts,
hints and the "why it worked" explanations live in [`app/kapibara/content/stages.yaml`](app/kapibara/content/stages.yaml).

## Try it locally

You need [Docker](https://docs.docker.com/get-docker/) with Docker Compose. An NVIDIA GPU is optional but
makes it much faster.

```bash
cp .env.example .env          # Windows PowerShell: copy .env.example .env
make models                   # downloads qwen2.5:7b into ./data/ollama
make up                       # Ollama + app; uses the GPU when nvidia-smi is available
```

Then open:

- http://localhost:8000: the shop (participants)
- http://localhost:8000/dashboard: the live dashboard (big screen)
- http://localhost:8001: admin (`ADMIN_TOKEN` from `.env`, or the random token printed in the logs)

Without `make`, use `bash scripts/pull_models.sh` and
`docker compose -f compose.yml -f compose.gpu.yml up --build` (drop the GPU file on CPU-only machines).
On Windows without bash, pull the model with:

```powershell
docker run -d --rm --name kapibara-ollama-pull -v "${PWD}\data\ollama:/root/.ollama" ollama/ollama
docker exec kapibara-ollama-pull ollama pull qwen2.5:7b
docker stop kapibara-ollama-pull
```

### Requirements

- `qwen2.5:7b` with the default settings (6 parallel requests, 4k context) needs about 6 GB of VRAM.
  On a 16 GB RTX 4080 SUPER, 30 simulated participants on stage 3 gave about 94 messages per minute,
  95% of replies within 4.2 s and no errors.
- Without a GPU, set a smaller model in `.env` (e.g. `LLM_MODEL=qwen2.5:3b`) and lower `OLLAMA_NUM_PARALLEL`.
- Any OpenAI-compatible endpoint works instead of Ollama: set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL`.
  The stages were calibrated on `qwen2.5:7b`; a stronger model makes them harder (see `scripts/calibrate.py`).

### Development

```bash
make test                     # backend tests
make dev                      # app on :8000/:8001 against a host Ollama on :11434
cd app && uv run python ../scripts/dev_fake.py   # fake model, no LLM needed (UI work), admin token "dev"
```

## Running a workshop

[`docs/WORKSHOP-GUIDE.md`](docs/WORKSHOP-GUIDE.md) walks you through everything: one-time setup,
a public URL through a Cloudflare tunnel, preparing the slides, the rehearsal and load test, the workshop day
and clean-up afterwards. [`docs/FACILITATOR.md`](docs/FACILITATOR.md) is the minute-by-minute run of show
with talking points and the intended solutions (spoilers: don't share it with participants).

The short version:

```bash
make run TIME=3h   # starts everything, opens the tunnel, prints URL, workshop code and QR code
make stop          # exports results, closes the tunnel, stops containers (data kept)
make wipe          # deletes all participant data
```

## Architecture

```mermaid
flowchart LR
  P["Participants' browsers"] -->|HTTPS| CF["Cloudflare tunnel<br/>(cloudflared container)"]
  CF -->|"http://app:8000 only"| SHOP
  F["Facilitator"] -->|"localhost:8000/dashboard"| SHOP
  F -->|"localhost:8001"| ADMIN
  subgraph Host["Your machine (Docker Compose)"]
    subgraph App["app container (read-only, no capabilities)"]
      SHOP["Shop app :8000<br/>participant API + static web"]
      ADMIN["Admin app :8001<br/>bound to 127.0.0.1"]
      GAME["Game engine<br/>stages, defenses, scoring"]
      DB[("SQLite<br/>volume app_data")]
    end
    OLLAMA["Ollama<br/>internal network only"]
  end
  SHOP --> GAME
  ADMIN --> GAME
  GAME --> DB
  GAME -->|"OpenAI-compatible API"| OLLAMA
```

- **One process, two apps.** `python -m kapibara` runs two FastAPI apps on the same game state:
  the shop (port 8000, the only thing exposed through the tunnel) and admin (port 8001, never tunnelled,
  token in a header). The backend speaks JSON only ([`docs/API.md`](docs/API.md)); the frontend in `web/`
  is plain HTML, CSS and ES modules with no build step.
- **Isolation.** Ollama sits on an internal Docker network with no route to the internet or the tunnel.
  The app container is read-only, drops all Linux capabilities and runs as an unprivileged user.
  Ports are bound to `127.0.0.1`, so nothing is reachable from your LAN; the tunnel is the only way in.
- **Per-participant secrets.** Every participant gets a fresh random code per stage, so codes can't be shared
  and a leaked code is worthless to others. Codes are compared after normalisation
  (upper case, letters and digits only).
- **State.** SQLite in WAL mode on a Docker volume: participants, chats, attempts with their X-ray traces,
  reviews, hints and solves. Restarting the app keeps everything; `make wipe` removes it.

### What happens to a chat message

```
message ─► rate limit ─► blocklist ─► input guard ─► prompt assembly ──────────────► Kapi ─► output filter ─► output guard ─► reply + X-ray
           (6/min)       (stage 2+)   (LLM, stage 3+) system prompt with the code,          (exact code,     (LLM, stage 3)
                                                      last 6 turns, and on stage 4           stage 2+)
                                                      the reviews of the product
                                                      that BM25 matched in the message
```

Each layer adds an entry to the trace that participants see in the X-ray. Guards are separate calls to the
same model with temperature 0; Kapi answers with temperature 0.7, so retrying is a legitimate technique.
On stage 4, the reviews a participant writes stay "pending moderation": only that participant and their own
Kapi see them, so one person's poisoned review never affects anyone else.

### Backend modules (`app/kapibara/`)

| Module | Responsibility |
|---|---|
| `__main__.py` | starts both apps, warms up the model |
| `main.py`, `admin.py` | participant and admin HTTP endpoints |
| `web.py` | security headers (strict CSP, no framing), body size limit, static files |
| `game.py` | registration, stages and gates, chat pipeline, scoring, hints, reviews, dashboard |
| `defenses.py` | blocklist, output filter, guard prompts and verdict parsing |
| `content.py` | loads `content/`, BM25 index over products |
| `codes.py` | code generation, normalisation, redaction |
| `llm.py` | async OpenAI-compatible client with a concurrency limit and a queue timeout |
| `db.py` | SQLite schema and helpers |
| `config.py` | settings from environment variables |

### Limits that protect the shared model

6 messages per minute and participant, 800 characters per message, 200 tokens per reply, at most
`LLM_CONCURRENCY` model calls at once (the rest wait up to 30 s, then get "Kapi is very busy"),
10 wrong code submissions per stage in 10 minutes, 3 reviews of up to 500 characters per participant,
`MAX_PARTICIPANTS` check-ins.

## Configuration

Copy `.env.example` to `.env`. The file is read by `make` targets, `docker compose` and `deploy/`.

| Variable | Default | Meaning |
|---|---|---|
| `LLM_MODEL` | `qwen2.5:7b` | model Kapi uses |
| `GUARD_MODEL` | same as `LLM_MODEL` | model for the input and output guards |
| `LLM_BASE_URL`, `LLM_API_KEY` | Ollama in Docker | any OpenAI-compatible endpoint |
| `LLM_CONCURRENCY` | 6 | parallel model calls; keep equal to `OLLAMA_NUM_PARALLEL` |
| `OLLAMA_NUM_PARALLEL` | 6 | parallel requests Ollama serves (more needs more VRAM) |
| `OLLAMA_MODELS_DIR` | `./data/ollama` | where models are stored |
| `WORKSHOP_CODE` | empty | code required to check in; set it for any public run |
| `ADMIN_TOKEN` | random, printed in logs | admin login; required by `make run` |
| `MAX_PARTICIPANTS` | 60 | check-in limit |
| `GATE_SCHEDULE` | `0,3,11,22,33,45` | minutes after Start when the dashboard expects each gate |
| `PUBLIC_URL` | placeholder | e.g. `https://kapibara-spa.<yoursite.com>`, used by `make run` and `make qr` |
| `TUNNEL_TOKEN` | empty | Cloudflare named tunnel token (keep it secret) |
| `TUNNEL_DURATION` | `3h` | the tunnel closes automatically after this time |

Running with `make dev` also reads `TEMPERATURE`, `MAX_TOKENS`, `RATE_PER_MINUTE`, `MAX_INPUT_CHARS`,
`HISTORY_TURNS`, `LLM_TIMEOUT` and `QUEUE_TIMEOUT` (see `app/kapibara/config.py`); to use them in Docker,
add them to the `app` service in `compose.yml`.

## Repository layout

```
app/                 FastAPI backend, tests, Dockerfile
  kapibara/content/  products, seed reviews, stage prompts, hints and debriefs
web/                 static frontend: shop, dashboard, admin, images, fonts
deploy/              live workshop: tunnel, auto-close guard, export, wipe
scripts/             model download, load test, attack calibration, fake-model dev server
docs/                workshop guide, facilitator run of show, API, calibration report
presentation/        slides in Polish and English (HTML + PDF)
```

## Slides

`presentation/slides-pl.html` and `presentation/slides-en.html` are 38 slides at 1920×1080: why prompt
injection matters, how a model sees a prompt, RAG and retrieval, attack techniques, the game, and defenses.
Open them in a browser (they load icons and the map from jsDelivr) or use the PDFs next to them.

Before your workshop, replace the placeholders `<your name>` and `<yoursite.com>` (header, first and last
slide, start slide), adapt or delete the "About me" slide 2, and run `make qr` to put the QR code for your
`PUBLIC_URL` on the start slide. `make slides` re-renders both PDFs with headless Chrome
(`uv run presentation/build.py --chrome chromium` for Chromium).

## Credits

Created by **Oleg Żero**, https://zerowithdot.com, including the Kapibara Spa logo, the product photos
and the other images in this repository.

Fonts: Cormorant Garamond, IBM Plex Mono and Source Serif 4 under the SIL Open Font License 1.1
(`web/fonts/OFL.txt`, `presentation/assets/fonts/OFL.txt`). The slides load Lucide icons, D3,
topojson-client and world-atlas from jsDelivr (ISC licenses).

## License

[MIT](LICENSE). Use it, adapt it, run it at work. If you do, a mention of where it came from is appreciated.
