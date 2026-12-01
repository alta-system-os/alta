#!/bin/zsh
# gbrain-local: fetch an Ollama library model with curl (resumable, sha256-verified) into the Ollama store.
# Fallback for networks where `ollama pull` stalls on its parallel chunked downloader.
# usage: gbrain-local-pull.sh <name:tag> [...]      e.g. gbrain-local-pull.sh qwen3-embedding:0.6b qwen3:8b
set -euo pipefail

case "${1:-}" in
  ""|--help|-h) echo "usage: gbrain-local-pull.sh <name:tag> [...]   (curl-based, resumable, sha256-verified Ollama pull)"; exit 0 ;;
esac

REG="https://registry.ollama.ai"
STORE="${OLLAMA_MODELS:-$HOME/.ollama/models}"
ACCEPT='Accept: application/vnd.docker.distribution.manifest.v2+json'
mkdir -p "$STORE/blobs" "$STORE/manifests/registry.ollama.ai/library"

for ref in "$@"; do
  name="${ref%%:*}"; tag="${ref#*:}"; [[ "$tag" == "$ref" ]] && tag=latest
  tmp="$(mktemp -d)"
  curl -fsSL -m 60 -H "$ACCEPT" "$REG/v2/library/$name/manifests/$tag" -o "$tmp/manifest"
  digests=("${(@f)$(python3 -I -c 'import json,sys;m=json.load(open(sys.argv[1]));print("\n".join([m["config"]["digest"]]+[l["digest"] for l in m["layers"]]))' "$tmp/manifest")}")
  for d in "${digests[@]}"; do
    hex="${d#sha256:}"; dest="$STORE/blobs/sha256-$hex"
    if [[ -f "$dest" ]] && [[ "$(shasum -a 256 "$dest" | cut -d' ' -f1)" == "$hex" ]]; then echo "OK   $ref ${hex:0:12} (present)"; continue; fi
    for attempt in 1 2 3 4 5; do
      curl -fL -C - --retry 5 --retry-delay 3 -s -o "$dest.part" "$REG/v2/library/$name/blobs/$d" && break
      echo "retry $attempt $ref ${hex:0:12}" >&2; sleep 3
    done
    [[ "$(shasum -a 256 "$dest.part" | cut -d' ' -f1)" == "$hex" ]] || { echo "FAIL $ref ${hex:0:12} sha256 mismatch" >&2; exit 1; }
    mv "$dest.part" "$dest"; echo "OK   $ref ${hex:0:12} ($(du -h "$dest" | cut -f1))"
  done
  mkdir -p "$STORE/manifests/registry.ollama.ai/library/$name"
  mv "$tmp/manifest" "$STORE/manifests/registry.ollama.ai/library/$name/$tag"; rm -rf "$tmp"
  echo "PULLED $ref"
done
