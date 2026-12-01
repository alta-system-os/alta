# External-drive ingest

Imports photos, video and audio from external drives, USB storage and SD cards into the owner's library. Generic DCIM folders are processed first, followed by media elsewhere on the drive.

## Install
Run scripts/install.sh; Python 3 is the only requirement. No private packages, transcription or uploads.
On macOS the installer uses alta-bootstrap to render, lint, install and load launchagents/ai.altasystem.external-drive-ingest.plist in ~/Library/LaunchAgents. StartOnMount triggers a scan after any filesystem mount; RunAtLoad also handles storage already connected at login. Existing differing plists are preserved and reported as a failure. Use scripts/install.sh --no-load to stage without loading (tests/offline deployment); scripts/check.sh --no-load checks this staged state. Default check also verifies launchd registration. No privileged watcher or polling service is installed.

## Configure
EXTERNAL_DRIVE_VOLUMES defaults to /Volumes. ALTA_MEDIA_LIBRARY defaults to ~/Pictures/Media Library.
For automatic runs, set ALTA_MEDIA_LIBRARY in the LaunchAgent EnvironmentVariables before deployment if a non-default library is needed; launchd does not inherit interactive-shell exports. Reconcile intentional owner overrides with the template before checking/reinstalling.

## Usage
external-drive-auto.sh "/Volumes/My SD Card"
Without arguments, scans directories under EXTERNAL_DRIVE_VOLUMES.
Content hashes name imported files, avoiding filename collisions and duplicate imports. Originals are never removed; copies are staged before atomic publication.

## Limits
Symlinks are excluded. Only recognized media extensions are imported. No audio extraction or transcription is included. The mount entry point uses diskutil metadata to accept only external local disks, skipping internal/system, network, unknown and Time Machine volumes (backup roles, markers and configured destinations). Unavailable Time Machine metadata fails closed. All runs hold a nonblocking OS lock, released on exit or crash. The lower-level external-drive-ingest.sh also supports explicit manual imports from ordinary directories; automatic volume eligibility checks apply to the mount entry point. Large drives need adequate library space.

## Tests
tests/selftest.sh uses temporary storage, no hardware or network. It lints the plist, stages install/check without loading, simulates mount metadata, and tests filtering, repeat events, concurrent-run exclusion and lock recovery.
