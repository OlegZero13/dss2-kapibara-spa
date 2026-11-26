#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/common.sh"

DURATION="${1:-${TUNNEL_DURATION:-3h}}"
SECONDS_OPEN="$(duration_seconds "$DURATION")"
MODELS_DIR="${OLLAMA_MODELS_DIR:-./data/ollama}"

say "Pre-flight checks"
case "${PUBLIC_URL:-}" in
  "" | *"<"* | *example.com* | *yoursite.com*) die "Set PUBLIC_URL in .env to your public hostname, e.g. https://kapibara-spa.yoursite.com" ;;
esac
[ -n "${TUNNEL_TOKEN:-}" ] || die "TUNNEL_TOKEN is empty in .env (see docs/WORKSHOP-GUIDE.md)"
[ -n "${ADMIN_TOKEN:-}" ] || die "ADMIN_TOKEN is empty in .env (set a long random value)"
[ -n "${WORKSHOP_CODE:-}" ] || warn "WORKSHOP_CODE is empty: anyone who finds the URL can check in"
[ -d "$MODELS_DIR/models/manifests" ] || die "No models in $MODELS_DIR (run: make models)"
if command -v ollama >/dev/null && [ "$(ollama ps 2>/dev/null | tail -n +2 | wc -l)" -gt 0 ]; then
  warn "A host Ollama service has models loaded in memory. Consider stopping it to free VRAM."
fi
if [ -n "$HAS_GPU" ]; then
  nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader | sed 's/^/  GPU memory used, total: /'
else
  warn "No NVIDIA GPU detected, running on CPU. Use a small model (LLM_MODEL in .env)."
fi

say "Starting Ollama and the app"
"${DC[@]}" up -d --build ollama app

say "Waiting for the app"
for _ in $(seq 60); do
  curl -sf "http://127.0.0.1:${PORT:-8000}/api/config" >/dev/null && break
  sleep 2
done
curl -sf "http://127.0.0.1:${PORT:-8000}/api/config" >/dev/null || die "App did not start: ${DC[*]} logs app"

"${DC[@]}" exec -T ollama ollama list | grep -q "^${MODEL}" || die "Model $MODEL not found in Ollama (run: make models)"

say "Waiting for $MODEL to load"
for _ in $(seq 60); do
  "${DC[@]}" exec -T ollama ollama ps | grep -q "^${MODEL}" && break
  sleep 3
done
"${DC[@]}" exec -T ollama ollama ps

say "Opening the tunnel for $DURATION"
stop_timer
start_timer "$SECONDS_OPEN"
"${DC[@]}" up -d --no-deps cloudflared
URL="${PUBLIC_URL%/}"

say "Checking $URL"
reachable=""
for _ in $(seq 30); do
  if curl -sf --max-time 5 "$URL/api/config" | grep -q requires_workshop_code; then
    reachable=1
    break
  fi
  sleep 2
done
[ -n "$reachable" ] || warn "$URL does not answer yet. Check the public hostname in Cloudflare and: ${DC[*]} logs cloudflared"

echo
say "Participants:  $URL"
say "Workshop code: ${WORKSHOP_CODE:-(none)}"
say "Dashboard:     http://localhost:${PORT:-8000}/dashboard   (share this window)"
say "Admin:         http://localhost:${ADMIN_PORT:-8001}       (ADMIN_TOKEN from .env, never share this window)"
say "Tunnel closes in $DURATION. Close it earlier: deploy/stop.sh tunnel"
echo
if command -v uvx >/dev/null; then
  uvx --quiet --from qrcode qr "$URL" 2>/dev/null || true
fi
