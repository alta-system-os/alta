#!/bin/sh
# launchd StartOnMount entry point; scans eligible mounted physical storage.
exec "$(dirname "$0")/external-drive-ingest.sh" --mount-event "$@"
