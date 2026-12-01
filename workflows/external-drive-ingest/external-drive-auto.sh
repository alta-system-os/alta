#!/bin/sh
# Mount-event entry point; optional mounted-volume path, otherwise scan all volumes.
exec "$(dirname "$0")/external-drive-ingest.sh" "$@"
