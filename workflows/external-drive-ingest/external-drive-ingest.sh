#!/usr/bin/env python3
"""Non-destructive, content-addressed media import from mounted storage."""
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile

EXTENSIONS = set("jpg jpeg png heic heif tif tiff gif webp raw dng cr2 nef arw mp4 mov m4v avi mkv mts m2ts wav mp3 m4a aac flac ogg aiff".split())

def main():
    volumes = Path(os.environ.get("EXTERNAL_DRIVE_VOLUMES", "/Volumes"))
    library = Path(os.environ.get("ALTA_MEDIA_LIBRARY", str(Path.home() / "Pictures" / "Media Library"))).resolve()
    sources = [Path(x) for x in sys.argv[1:]] if len(sys.argv) > 1 else sorted(volumes.iterdir()) if volumes.exists() else []
    failures = 0
    for source in sources:
        if source.is_symlink() or not source.is_dir() or source.resolve() == Path("/"):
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

if __name__ == "__main__":
    sys.exit(main())
