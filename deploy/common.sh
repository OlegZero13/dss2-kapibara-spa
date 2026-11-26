HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
cd "$ROOT"

say() { printf '\033[1;36m▶ %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m⚠ %s\033[0m\n' "$*"; }
die() { printf '\033[1;31m✖ %s\033[0m\n' "$*"; exit 1; }

[ -f "$ROOT/.env" ] || die "No .env in $ROOT. Start with: cp .env.example .env"
set -a
source "$ROOT/.env"
set +a

MODEL="${LLM_MODEL:-qwen2.5:7b}"
DC=(docker compose --env-file "$ROOT/.env" -f compose.yml)
if command -v nvidia-smi >/dev/null && nvidia-smi >/dev/null 2>&1; then
  HAS_GPU=1
  DC+=(-f compose.gpu.yml)
else
  HAS_GPU=""
fi
DC+=(-f "$HERE/compose.tunnel.yml")
ADMIN="http://127.0.0.1:${ADMIN_PORT:-8001}/api/admin"
EXPORTS="$ROOT/exports"

export_results() {
  mkdir -p "$EXPORTS"
  local out="$EXPORTS/results-$(date +%Y%m%d-%H%M%S).json"
  if curl -sf -H "X-Admin-Token: ${ADMIN_TOKEN:-}" "$ADMIN/export" -o "$out"; then
    say "Results exported to $out"
  else
    rm -f "$out"
    warn "Export failed (is the app running?)"
  fi
}

duration_seconds() {
  [[ "$1" =~ ^([0-9]+)([smhd]?)$ ]] || die "Bad duration '$1' (examples: 45m, 3h)"
  local n="${BASH_REMATCH[1]}"
  case "${BASH_REMATCH[2]}" in
    m) echo $((n * 60)) ;;
    h) echo $((n * 3600)) ;;
    d) echo $((n * 86400)) ;;
    *) echo "$n" ;;
  esac
}

UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
GUARD="kapibara-tunnel-guard"

has_user_systemd() {
  command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1
}

start_timer() {
  echo $(($(date +%s) + $1)) > "$HERE/.tunnel_deadline"
  if ! has_user_systemd; then
    warn "No systemd user session: the tunnel will NOT close by itself. Close it with: make stop"
    return
  fi
  mkdir -p "$UNIT_DIR"
  printf '[Unit]\nDescription=Close the Kapibara tunnel after its deadline\n\n[Service]\nType=oneshot\nExecStart=/usr/bin/env bash "%s"\n' "$HERE/tunnel_guard.sh" > "$UNIT_DIR/$GUARD.service"
  printf '[Unit]\nDescription=Check the Kapibara tunnel deadline\n\n[Timer]\nOnStartupSec=5s\nOnActiveSec=30s\nOnUnitActiveSec=30s\nAccuracySec=5s\n\n[Install]\nWantedBy=timers.target\n' > "$UNIT_DIR/$GUARD.timer"
  systemctl --user daemon-reload
  systemctl --user enable "$GUARD.timer" >/dev/null 2>&1
  systemctl --user restart "$GUARD.timer"
}

stop_timer() {
  rm -f "$HERE/.tunnel_deadline"
  has_user_systemd || return 0
  systemctl --user disable --now "$GUARD.timer" >/dev/null 2>&1 || true
  rm -f "$UNIT_DIR/$GUARD.timer" "$UNIT_DIR/$GUARD.service"
  systemctl --user daemon-reload >/dev/null 2>&1 || true
}
