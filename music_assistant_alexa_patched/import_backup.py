"""Import a decrypted HA Music Assistant app backup on first startup only.

No network calls, no password handling, no cross-container access. Refuse
unknown archives, unsafe file types, non-empty targets and incomplete imports.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tarfile
import tempfile

SOURCE_SLUG = "d5369777_music_assistant"
SOURCE_VERSION = "2.10.15"
BACKUP = Path("/share/ma-alexa-migration.tar")
DATA = Path("/data")
MARKER = ".ma-alexa-import-complete"
SKIP = {"options.json", ".cache", "cache.db", "cache.db-shm", "cache.db-wal"}
MAX_FILES = 200000


def member_name(raw: str) -> PurePosixPath:
    path = PurePosixPath(raw)
    if path.is_absolute() or ".." in path.parts or "\\" in raw or "\x00" in raw:
        raise ValueError("Unsafe archive path")
    return path


def verify_backup(outer: tarfile.TarFile) -> tarfile.TarInfo:
    meta = []
    archives = []
    for member in outer:
        name = member_name(member.name)
        if str(name) in ("backup.json", "snapshot.json"):
            meta.append(member)
        if str(name) in (SOURCE_SLUG + ".tar", SOURCE_SLUG + ".tar.gz"):
            archives.append(member)
    if len(meta) != 1 or len(archives) != 1:
        raise ValueError("Expected one matching Music Assistant app archive and metadata")
    if not meta[0].isfile() or meta[0].size > 1024 * 1024 or not archives[0].isfile():
        raise ValueError("Invalid archive metadata or app file")
    with outer.extractfile(meta[0]) as stream:
        metadata = json.load(stream)
    apps = metadata.get("addons", [])
    matches = [a for a in apps if a.get("slug") == SOURCE_SLUG and a.get("version") == SOURCE_VERSION]
    if len(matches) != 1:
        raise ValueError("Backup is not from the expected Music Assistant 2.10.15 app")
    return archives[0]


def extract_data(inner: tarfile.TarFile, target: Path) -> int:
    count = 0
    written = 0
    seen = set()
    for member in inner:
        name = member_name(member.name)
        if not name.parts or name.parts[0] != "data":
            continue
        relative = PurePosixPath(*name.parts[1:])
        if not relative.parts:
            if not member.isdir():
                raise ValueError("Invalid data root")
            continue
        if relative.parts[0] in SKIP:
            continue
        if relative.parts[0].startswith(".ma-alexa-import"):
            raise ValueError("Unexpected import marker in source")
        if not (member.isdir() or member.isfile()):
            raise ValueError("Unsupported link or special file in app data")
        destination = target.joinpath(*relative.parts)
        if member.isdir():
            destination.mkdir(mode=0o700, parents=True, exist_ok=True)
            continue
        if str(relative) in seen:
            raise ValueError("Duplicate archive file")
        seen.add(str(relative))
        count += 1
        if count > MAX_FILES or member.size > shutil.disk_usage(target).free - 128 * 1024 * 1024:
            raise ValueError("Import exceeds safe storage or file-count limits")
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as out, inner.extractfile(member) as source:
            shutil.copyfileobj(source, out, length=1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
        if destination.stat().st_size != member.size:
            raise ValueError("Truncated archive file")
        written += member.size
    if count == 0:
        raise ValueError("No Music Assistant data in backup")
    if not (target / "settings.json").is_file() or not (target / "library.db").is_file():
        raise ValueError("Expected Music Assistant settings.json and library.db are missing")
    with (target / "settings.json").open() as settings:
        if not isinstance(json.load(settings), dict):
            raise ValueError("Invalid Music Assistant settings")
    import sqlite3
    with sqlite3.connect(f"file:{target / 'library.db'}?mode=ro", uri=True) as db:
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Music Assistant library integrity check failed")
    return count


def import_backup(backup: Path = BACKUP, data: Path = DATA) -> bool:
    data.mkdir(parents=True, exist_ok=True)
    marker = data / MARKER
    if marker.is_file():
        if not (data / "settings.json").is_file() or not (data / "library.db").is_file():
            raise ValueError("Import marker exists but data is missing")
        return False
    existing = [p for p in data.iterdir() if p.name != "options.json"]
    if existing:
        raise ValueError("Target app data is not empty; refusing to overwrite or resume a partial import")
    if not backup.is_file() or backup.is_symlink():
        raise ValueError("Place the decrypted Music Assistant app backup at /share/ma-alexa-migration.tar")
    with tempfile.TemporaryDirectory(prefix=".ma-alexa-import-", dir=data) as tmp:
        staged = Path(tmp)
        with tarfile.open(backup, "r:*") as outer:
            member = verify_backup(outer)
            with outer.extractfile(member) as archive, tarfile.open(fileobj=archive, mode="r|*") as inner:
                count = extract_data(inner, staged)
        for child in staged.iterdir():
            child.rename(data / child.name)
        marker.write_text(json.dumps({"source": SOURCE_SLUG, "version": SOURCE_VERSION,
                                      "files": count}) + "\n")
        marker.chmod(0o600)
    print(f"Music Assistant migration completed ({count} data files)", flush=True)
    return True


if __name__ == "__main__":
    try:
        import_backup()
    except Exception as error:
        print(f"Music Assistant migration blocked: {type(error).__name__}: {error}", flush=True)
        raise SystemExit(1)
