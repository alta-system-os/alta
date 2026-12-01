---
name: external-drive-ingest
description: Import media when any external drive, USB storage or SD card is mounted.
---
On an external-storage mount event, run the installed external-drive-auto.sh with the mounted path quoted as one argument. Without a path it scans EXTERNAL_DRIVE_VOLUMES (default /Volumes).
Photos, video and audio are copied to ALTA_MEDIA_LIBRARY (default ~/Pictures/Media Library).
Generic DCIM directories are processed first, then other directories. Originals are never deleted.
Check END fail=0. Report failures; never describe a failed import as complete.
No transcription, upload, private package or cloud service is used.
The installer registers ai.altasystem.external-drive-ingest through the repo bootstrap LaunchAgent path. StartOnMount triggers automatic scans and RunAtLoad covers already mounted disks. Internal/system, network, Time Machine and unknown volumes are skipped; concurrent imports are locked out. Use --no-load for offline staging only.
