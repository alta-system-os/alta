#!/bin/zsh
# gbrain-local: run the local Ollama server that serves gbrain's embeddings + chat LLM.
# Started by LaunchAgent ai.altasystem.ollama (KeepAlive). Loopback only: nothing leaves the Mac.
# Env knobs (override in the plist if needed):
#   OLLAMA_KEEP_ALIVE   how long an idle model stays in RAM (short, so WhisperX gets memory back)
#   OLLAMA_MAX_LOADED_MODELS  embedder + chat model together, nothing more
set -euo pipefail

export OLLAMA_HOST="${OLLAMA_HOST:-127.0.0.1:11434}"
export OLLAMA_KEEP_ALIVE="${OLLAMA_KEEP_ALIVE:-2m}"
export OLLAMA_MAX_LOADED_MODELS="${OLLAMA_MAX_LOADED_MODELS:-2}"
export OLLAMA_NUM_PARALLEL="${OLLAMA_NUM_PARALLEL:-1}"
export OLLAMA_FLASH_ATTENTION="${OLLAMA_FLASH_ATTENTION:-1}"
export OLLAMA_KV_CACHE_TYPE="${OLLAMA_KV_CACHE_TYPE:-q8_0}"
export OLLAMA_CONTEXT_LENGTH="${OLLAMA_CONTEXT_LENGTH:-8192}"
export OLLAMA_NO_CLOUD="${OLLAMA_NO_CLOUD:-1}"

case "${1:-}" in
  --help|-h)
    echo "usage: gbrain-local-ollama-serve.sh   (runs 'ollama serve' on $OLLAMA_HOST; used by LaunchAgent ai.altasystem.ollama)"
    exit 0 ;;
esac

OLLAMA_BIN="${OLLAMA_BIN:-/opt/homebrew/opt/ollama/bin/ollama}"
exec "$OLLAMA_BIN" serve
