#!/usr/bin/env bash
set -euo pipefail

DEADLINE_FILE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/.tunnel_deadline"

[ -f "$DEADLINE_FILE" ] || exit 0
[ "$(date +%s)" -ge "$(cat "$DEADLINE_FILE")" ] || exit 0

ids="$(docker ps -q --filter label=com.docker.compose.project=kapibara --filter label=com.docker.compose.service=cloudflared)"
if [ -n "$ids" ]; then
  docker stop $ids >/dev/null
fi
