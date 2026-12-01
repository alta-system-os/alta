---
name: external-drive-ingest
description: Import media when any external drive, USB storage or SD card is mounted.
---
On an external-storage mount event, run the installed external-drive-auto.sh with the mounted path quoted as one argument. Without a path it scans EXTERNAL_DRIVE_VOLUMES (default /Volumes).
Photos, video and audio are copied to ALTA_MEDIA_LIBRARY (default ~/Pictures/Media Library).
Generic DCIM directories are processed first, then other directories. Originals are never deleted.
Check END fail=0. Report failures; never describe a failed import as complete.
No transcription, upload, private package or cloud service is used.
Mount-event delivery belongs to the host integration: installing this workflow does not install a watcher or scheduler.
