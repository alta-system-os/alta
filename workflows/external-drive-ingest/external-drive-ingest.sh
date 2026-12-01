#!/usr/bin/env python3
"""Non-destructive, content-addressed media import from mounted storage."""
import fcntl
import plistlib
import subprocess
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile

EXTENSIONS = set("jpg jpeg png heic heif tif tiff gif webp raw dng cr2 nef arw mp4 mov m4v avi mkv mts m2ts wav mp3 m4a aac flac ogg aiff".split())

def eligible_volume(source, destinations):
    """Fail closed: only mounted, external local disks; never backup destinations."""
    if source.resolve() == Path("/") or source.is_symlink():
        return False
    try:
        info = plistlib.loads(subprocess.check_output(
            ["/usr/sbin/diskutil", "info", "-plist", str(source)], timeout=15,
            stderr=subprocess.DEVNULL))
        roles = info.get("APFSVolumeRole", info.get("Roles", []))
        if isinstance(roles, str):
            roles = [roles]
        if (info.get("Internal") is not False or info.get("Network", False)
                or not info.get("DeviceNode", "").startswith("/dev/")
                or info.get("VirtualOrPhysical") == "Virtual"
                or info.get("MountPoint") != str(source.resolve())
                or any(str(x).lower() in ("backup", "system", "data") for x in roles)
                or source.resolve() == Path("/")
                or os.stat(source).st_dev == os.stat("/").st_dev
                or any((source / marker).exists() for marker in
                       ("Backups.backupdb", ".com.apple.timemachine.supported", ".com.apple.timemachine.donotpresent"))):
            return False
        for destination in destinations:
            if (destination.get("MountPoint") == str(source.resolve())
                    or (info.get("VolumeUUID") and destination.get("ID") == info["VolumeUUID"])):
                return False
        return True
    except (OSError, ValueError, subprocess.SubprocessError, plistlib.InvalidFileException):
        return False


def backup_destinations():
    try:
        result = subprocess.run(["/usr/bin/tmutil", "destinationinfo", "-X"],
                                capture_output=True, timeout=15)
        if result.returncode:
            # With no configured destinations, tmutil returns 1 with this diagnostic.
            if b"No destinations configured" in result.stderr + result.stdout:
                return []
            raise RuntimeError("cannot inspect Time Machine destinations")
        data = plistlib.loads(result.stdout)
        return data if isinstance(data, list) else data.get("Destinations", [data])
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise RuntimeError("cannot inspect Time Machine destinations") from exc


def scan():
    volumes = Path(os.environ.get("EXTERNAL_DRIVE_VOLUMES", "/Volumes"))
    library = Path(os.environ.get("ALTA_MEDIA_LIBRARY", str(Path.home() / "Pictures" / "Media Library"))).resolve()
    args = sys.argv[1:]
    mount_event = bool(args and args[0] == "--mount-event")
    if mount_event:
        args = args[1:]
    sources = [Path(x) for x in args] if args else sorted(volumes.iterdir()) if volumes.exists() else []
    destinations = backup_destinations() if mount_event else []
    failures = 0
    for source in sources:
        if source.is_symlink() or not source.is_dir() or source.resolve() == Path("/"):
            continue
        if mount_event and not eligible_volume(source, destinations):
            print("SKIP ineligible volume", source)
            continue
        # Generic camera layout first; also import media elsewhere on the drive.
        candidates = sorted(source.rglob("*"), key=lambda p: ("DCIM" not in p.parts, str(p)))
        for path in candidates:
            if not path.is_file() or path.is_symlink() or any(p.is_symlink() for p in path.parents if p != source and source in p.parents):
                continue
            if library == path.resolve() or library in path.resolve().parents or path.suffix.lower()[1:] not in EXTENSIONS:
                continue
            temporary = None
            try:
                # Hash the staged copy: source changes cannot invalidate the destination name.
                library.mkdir(parents=True, exist_ok=True)
                fd, temporary = tempfile.mkstemp(prefix=".import-", dir=library)
                with os.fdopen(fd, "wb") as out, path.open("rb") as inp:
                    shutil.copyfileobj(inp, out)
                digest = hashlib.sha256()
                with open(temporary, "rb") as inp:
                    for block in iter(lambda: inp.read(1024 * 1024), b""):
                        digest.update(block)
                destination = library / (digest.hexdigest() + path.suffix.lower())
                try:
                    os.link(temporary, destination)
                    print("IMPORTED", path, destination)
                except FileExistsError:
                    print("SKIP", path)
            except OSError as exc:
                failures += 1
                print("FAIL", path, exc, file=sys.stderr)
            finally:
                if temporary:
                    os.unlink(temporary)
    print("END fail=" + str(failures))
    return int(bool(failures))

def main():
    # Advisory OS lock: automatically released after crash; never unlink the inode.
    state = Path.home() / ".local" / "state" / "external-drive-ingest"
    state.mkdir(parents=True, exist_ok=True)
    with (state / "import.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("SKIP import already running")
            return 0
        try:
            return scan()
        except (OSError, RuntimeError, ValueError) as exc:
            print("FAIL", exc, file=sys.stderr)
            return 1


if __name__ == "__main__":
    sys.exit(main())
