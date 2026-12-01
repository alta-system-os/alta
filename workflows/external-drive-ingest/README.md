# External-drive ingest

Imports photos, video and audio from external drives, USB storage and SD cards into the owner's library. Generic DCIM folders are processed first, followed by media elsewhere on the drive.

## Install
Run scripts/install.sh; Python 3 is the only requirement. No private packages, transcription or uploads.
The host must dispatch storage-mount events to external-drive-auto.sh with the mounted directory as one quoted argument. The installer installs commands and a skill, not a privileged mount watcher.

## Configure
EXTERNAL_DRIVE_VOLUMES defaults to /Volumes. ALTA_MEDIA_LIBRARY defaults to ~/Pictures/Media Library.
Set the latter to the owner's library before enabling mount events.

## Usage
external-drive-auto.sh "/Volumes/My SD Card"
Without arguments, scans directories under EXTERNAL_DRIVE_VOLUMES.
Content hashes name imported files, avoiding filename collisions and duplicate imports. Originals are never removed; copies are staged before atomic publication.

## Limits
Symlinks are excluded. Only recognized media extensions are imported. No audio extraction or transcription is included. A manual scan treats directories under the volume root as storage; host event filtering must distinguish external from internal disks. Large drives need adequate library space.

## Tests
tests/selftest.sh uses temporary storage, no hardware or network.
