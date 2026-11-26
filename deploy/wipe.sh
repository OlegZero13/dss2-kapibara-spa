#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/common.sh"

read -r -p "Delete ALL workshop data (participants, chats, scores)? Models are kept. Type 'wipe': " answer
[ "$answer" = "wipe" ] || die "Aborted"

export_results
stop_timer
"${DC[@]}" down -v --remove-orphans
say "Containers and the app database are gone. Exports stay in $EXPORTS: delete them when you no longer need them."
