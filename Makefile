.PHONY: help dev models up run stop wipe logs clear test qr slides

COMPOSE := docker compose -f compose.yml $(shell command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1 && echo "-f compose.gpu.yml")
LOAD_ENV := set -a; [ ! -f .env ] || . ./.env; set +a

help:
	@echo "Local development (host Ollama on :11434)"
	@echo "  make dev          - run the app locally: shop :8000, admin :8001 (stop: Ctrl+C)"
	@echo "  make test         - backend tests"
	@echo ""
	@echo "Docker"
	@echo "  make models       - download LLM_MODEL into OLLAMA_MODELS_DIR"
	@echo "  make up           - Ollama + app on localhost, no tunnel (stop: Ctrl+C)"
	@echo ""
	@echo "Live workshop (Docker + Cloudflare tunnel, see docs/WORKSHOP-GUIDE.md)"
	@echo "  make run          - start; prints the participant URL, workshop code and a QR code"
	@echo "  make run TIME=1h  - same, the tunnel closes after the given time (default TUNNEL_DURATION)"
	@echo "  make logs         - container logs"
	@echo "  make stop         - export results, close the tunnel, stop containers (data is kept)"
	@echo "  make wipe         - export results, then delete containers and the app database"
	@echo ""
	@echo "Other"
	@echo "  make clear        - delete both databases (local and Docker) WITHOUT export; models are kept"
	@echo "  make qr           - write presentation/assets/qr.svg for PUBLIC_URL"
	@echo "  make slides       - render presentation/slides-{pl,en}.pdf"

dev:
	@$(LOAD_ENV); \
	export LLM_BASE_URL="$${LLM_BASE_URL:-http://localhost:11434/v1}"; \
	cd app && uv run python -m kapibara

models:
	@$(LOAD_ENV); bash scripts/pull_models.sh

up:
	$(COMPOSE) up --build

run:
	bash deploy/start.sh $(TIME)

stop:
	bash deploy/stop.sh

wipe:
	bash deploy/wipe.sh

logs:
	$(COMPOSE) -f deploy/compose.tunnel.yml logs -f

test:
	cd app && uv run pytest

qr:
	@$(LOAD_ENV); case "$$PUBLIC_URL" in ""|*"<"*|*yoursite.com*) echo "Set PUBLIC_URL in .env first"; exit 1;; esac; \
	uvx --quiet --from qrcode qr --factory svg-path "$$PUBLIC_URL" > presentation/assets/qr.svg && \
	echo "presentation/assets/qr.svg -> $$PUBLIC_URL"

slides:
	cd presentation && uv run build.py

clear:
	@if pgrep -f "python3? -m kapibara" >/dev/null; then \
		echo "The app is running locally. Stop it (Ctrl+C) and run 'make clear' again."; exit 1; fi
	rm -f data/kapibara.db data/kapibara.db-wal data/kapibara.db-shm
	@if docker volume inspect kapibara_app_data >/dev/null 2>&1; then \
		docker compose down -v --remove-orphans; fi
	@echo "Database cleared. The next start creates a fresh one."
