#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
MODELS_DIR="${OLLAMA_MODELS_DIR:-./data/ollama}"
mkdir -p "$MODELS_DIR"
MODELS_DIR="$(cd "$MODELS_DIR" && pwd)"

if [ "$#" -eq 0 ]; then
  set -- "${LLM_MODEL:-qwen2.5:7b}"
fi

docker compose stop ollama >/dev/null 2>&1 || true
docker run -d --rm --name kapibara-ollama-pull -v "$MODELS_DIR:/root/.ollama" ollama/ollama:latest >/dev/null
trap 'docker stop kapibara-ollama-pull >/dev/null 2>&1 || true' EXIT
sleep 3
for model in "$@"; do
  docker exec kapibara-ollama-pull ollama pull "$model"
done
docker exec kapibara-ollama-pull ollama list
