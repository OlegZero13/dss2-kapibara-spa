#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/common.sh"

MODE="${1:-all}"

export_results
stop_timer
say "Closing the tunnel"
"${DC[@]}" stop cloudflared >/dev/null 2>&1 || true

if [ "$MODE" = "tunnel" ]; then
  say "Tunnel closed. The app still runs on localhost with all data."
  exit 0
fi

say "Stopping the app and Ollama (data is kept, make wipe deletes it)"
"${DC[@]}" stop
