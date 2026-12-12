"""Filesystem validation, copy verification, and space checks for NCR."""

import hashlib
import json
import os
import re
import shutil
import stat
import sys
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from time import monotonic
from uuid import uuid4

def windows_reserved(name: str) -> bool:
    # Path.is_reserved() is deprecated on Windows as of Python 3.13.
    return (os.path.isreserved(name) if hasattr(os.path, "isreserved")
            else PureWindowsPath(name).is_reserved())


def relative(value: str) -> Path:
    """Reject paths with aliases, streams, or names Windows may reinterpret."""
    parts = value.replace("\\", "/").split("/")
    if any(
        part in ("", ".", "..")
        or part.endswith((".", " "))
        or re.search(r'[<>:"|?*\x00-\x1f]', part)
        or windows_reserved(part)
        for part in parts
    ):
        raise ValueError(f"Unsafe relative path: {value!r}")
    return Path(*parts)


def read_json(path: Path):
    def unique_keys(items):
        data = {}
        for key, value in items:
            if key in data:
                raise ValueError(f"Duplicate JSON key in {path}: {key}")
            data[key] = value
        return data

    try:
        return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
    except (UnicodeError, ValueError, RecursionError) as error:
        raise ValueError(f"Invalid JSON in {path}: {error}") from error


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def path_key(path):
    return path.as_posix().casefold()


def exists(path):
    return os.path.lexists(path)


def inspect(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Symbolic link or junction: {path}")
    if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
        raise ValueError(f"Expected a regular file or directory: {path}")
    return info


def regular_file(path: Path) -> os.stat_result:
    info = inspect(path)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"Expected a regular file: {path}")
    return info


def absolute(path: Path) -> Path:
    value = str(path)
    original = PureWindowsPath(value)
    if os.name == "nt" and (original.drive and not original.root
                            or value.replace("/", "\\").startswith(("\\\\?\\", "\\\\.\\"))):
        raise ValueError(f"Use a normal absolute or relative filesystem path: {path}")
    path = Path(os.path.abspath(value))
    for part in path.parts[1:]:
        relative(part)
    for parent in (*reversed(path.parents), path):
        if exists(parent):
            inspect(parent)
    return path.resolve(strict=False)


def option_path(path: Path) -> Path:
    return absolute(Path(os.path.expandvars(str(path))).expanduser())


def disjoint(*paths: Path) -> None:
    for index, left in enumerate(paths):
        for right in paths[index + 1:]:
            if left.is_relative_to(right) or right.is_relative_to(left):
                raise ValueError(f"Paths must not overlap: {left} / {right}")


def walk_error(error):
    raise error


def fingerprint(info: os.stat_result) -> tuple[int, int, int, int]:
    return info.st_size, info.st_mtime_ns, info.st_ino, info.st_dev


def tree(root: Path, signatures=None):
    files, folders, seen = {}, [], set()
    if not stat.S_ISDIR(inspect(root).st_mode):
        raise ValueError(f"Expected a directory: {root}")
    for directory, dirs, names in os.walk(root, onerror=walk_error):
        for name in sorted(dirs + names):
            path = Path(directory) / name
            rel = relative(path.relative_to(root).as_posix())
            key = path_key(rel)
            if key in seen:
                raise ValueError(f"Conflicting filename case for {path}")
            seen.add(key)
            info = inspect(path)
            if stat.S_ISDIR(info.st_mode):
                folders.append(rel)
            else:
                files[key] = (rel, info.st_size)
            if signatures is not None:
                signatures[key] = fingerprint(info)
    return files, folders


@contextmanager
def lock(path: Path):
    path = absolute(path)
    legacy = path.with_name(path.name.removesuffix(".ncr.lock") + ".ncrb.lock")
    if exists(legacy):
        raise ValueError(f"Previous-version lock at {legacy}. Close both tool versions and remove it if stale.")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        handle = path.open("x", encoding="ascii")
    except FileExistsError as error:
        raise ValueError(f"NCR lock already exists: {path}. If its process has stopped, remove the stale lock "
                         "and use --undo for any interrupted restore.") from error
    try:
        with handle:
            handle.write(f"pid={os.getpid()}\n")
        yield
    finally:
        path.unlink()


def discard_tree(path: Path) -> None:
    if exists(path) and stat.S_ISDIR(inspect(absolute(path)).st_mode):
        shutil.rmtree(path)


def digest(path: Path, algorithm: str = "sha256") -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, algorithm).hexdigest()


class BackupProgress:
    def __init__(self, group, file_count, byte_count):
        self.group = group
        self.file_count, self.byte_count = file_count, byte_count
        self.files_done = self.bytes_done = 0
        self.interactive = sys.stdout.isatty()
        self.interval = 0.5 if self.interactive else 10
        self.next_update = 0

    def __enter__(self):
        self.update(force=True)
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is None:
            self.update(force=True, finished=True)
        elif self.interactive:
            print(flush=True)

    def add_bytes(self, size):
        self.bytes_done += size
        self.update()

    def finish_file(self):
        self.files_done += 1
        self.update()

    def update(self, *, force=False, finished=False):
        now = monotonic()
        if not force and now < self.next_update:
            return
        self.next_update = now + self.interval
        completed = self.bytes_done if self.byte_count else self.files_done
        total = self.byte_count or self.file_count
        percent = 100 if finished else min(99, 100 * completed // (total or 1))
        unit, divisor = ("GiB", 1024**3) if self.byte_count >= 1024**3 else ("MiB", 1024**2)
        line = (f"Backing up {self.group}: {percent:3d}% "
                f"({self.bytes_done / divisor:.1f}/{self.byte_count / divisor:.1f} {unit}, "
                f"{self.files_done:,}/{self.file_count:,} files)")
        print(("\r" if self.interactive else "") + line,
              end="\n" if finished or not self.interactive else "", flush=True)


def copy_checked(source, dest, size, sha1=None, sha256=None, move=False, on_bytes=None):
    before = inspect(source)
    if not stat.S_ISREG(before.st_mode) or before.st_size != size:
        raise ValueError(f"File size mismatch: {source}")
    if move and before.st_nlink != 1:
        raise ValueError(f"Cannot move a hardlinked download into a snapshot: {source}")
    checksum = hashlib.sha256()
    depot_hash = hashlib.sha1() if sha1 else None
    dest.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        original = stack.enter_context(source.open("rb"))
        if fingerprint(os.fstat(original.fileno())) != fingerprint(before):
            raise ValueError(f"File changed before copying: {source}")
        copy = None if move else stack.enter_context(dest.open("xb"))
        for chunk in iter(lambda: original.read(4 * 1024 * 1024), b""):
            if copy is not None:
                copy.write(chunk)
            checksum.update(chunk)
            if depot_hash:
                depot_hash.update(chunk)
            if on_bytes is not None:
                on_bytes(len(chunk))
        if copy is not None:
            copy.flush()
            os.fsync(copy.fileno())
    after = inspect(source)
    if fingerprint(before) != fingerprint(after):
        raise ValueError(f"File changed during copying: {source}")
    if (sha1 and depot_hash.hexdigest() != sha1) or (sha256 and checksum.hexdigest() != sha256):
        raise ValueError(f"Checksum mismatch: {source}")
    if move:
        if after.st_nlink != 1:
            raise ValueError(f"Download gained a hardlink during backup: {source}")
        source.rename(dest)
    else:
        os.utime(dest, ns=(before.st_atime_ns, before.st_mtime_ns))
    return {"size": size, "sha256": checksum.hexdigest()}


def identifier(label):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"state-{label}-{stamp}-{uuid4().hex[:8]}"


def capacity(requirements: list[tuple[Path, int]]) -> None:
    volumes = {}
    for location, size in requirements:
        while not location.is_dir():
            if location == location.parent:
                raise ValueError(f"Destination volume not found: {location}")
            location = location.parent
        device = location.stat().st_dev
        first, total = volumes.get(device, (location, 0))
        volumes[device] = first, total + size
    for location, total in volumes.values():
        free = shutil.disk_usage(location).free
        if free < total + 1024**3:
            raise ValueError(f"Not enough free space at {location}. Need {total / 1024**3:.1f} GiB "
                             f"plus a 1 GiB reserve. Free space {free / 1024**3:.1f} GiB.")
