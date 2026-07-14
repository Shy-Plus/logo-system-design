#!/usr/bin/env python3
"""Create a private, no-follow snapshot of a package directory.

The verifier can consume the returned directory without reopening attacker-
controlled source paths.  This module deliberately uses directory file
descriptors and ``openat``-style operations for every source and destination
entry.  It is intended for local package verification on POSIX hosts.
"""

from __future__ import annotations

import os
import stat
import ctypes
import ctypes.util
import errno
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


MAX_FILES = 5_000
MAX_FILE_BYTES = 100 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_DEPTH = 64
COPY_CHUNK_BYTES = 1024 * 1024


class PackageSnapshotError(ValueError):
    """Raised when a source cannot be snapshotted safely."""


def atomic_publish_directory_no_replace(source: Path, destination: Path) -> Path:
    """Atomically rename a verified private directory without replacing a winner.

    Python's portable ``os.rename`` may replace an existing destination.  Final
    package publication therefore uses the platform's explicit no-replace
    primitive and fails closed when that primitive is unavailable.
    """

    _require_posix_guards()
    source_path = _canonical_parent_with_unresolved_leaf(source)
    destination_path = _canonical_parent_with_unresolved_leaf(destination)
    if source_path == destination_path:
        raise PackageSnapshotError("publication source and destination must differ")

    source_parent_fd = _open_directory_path(source_path.parent)
    destination_parent_fd = _open_directory_path(destination_path.parent)
    source_fd: int | None = None
    try:
        source_fd = os.open(source_path.name, _directory_flags(), dir_fd=source_parent_fd)
        identity = _Identity.from_stat(os.fstat(source_fd))
        attached = os.stat(source_path.name, dir_fd=source_parent_fd, follow_symlinks=False)
        if not _same_object(identity, attached):
            raise PackageSnapshotError("publication source changed before atomic rename")

        libc_name = ctypes.util.find_library("c")
        if not libc_name:
            raise PackageSnapshotError("cannot locate libc for atomic no-replace publication")
        libc = ctypes.CDLL(libc_name, use_errno=True)
        source_bytes = os.fsencode(source_path)
        destination_bytes = os.fsencode(destination_path)
        result: int
        if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
            renamex_np = libc.renamex_np
            renamex_np.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
            renamex_np.restype = ctypes.c_int
            result = renamex_np(source_bytes, destination_bytes, 0x00000004)  # RENAME_EXCL
        elif hasattr(libc, "renameat2"):
            renameat2 = libc.renameat2
            renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
            renameat2.restype = ctypes.c_int
            result = renameat2(
                source_parent_fd,
                os.fsencode(source_path.name),
                destination_parent_fd,
                os.fsencode(destination_path.name),
                1,
            )
        else:
            raise PackageSnapshotError("platform lacks an atomic directory rename no-replace primitive")
        if result != 0:
            error = ctypes.get_errno()
            if error in {errno.EEXIST, errno.ENOTEMPTY}:
                raise PackageSnapshotError(f"publication destination already exists: {destination_path}")
            raise PackageSnapshotError(f"atomic no-replace publication failed: {os.strerror(error)}")

        published = os.stat(destination_path.name, dir_fd=destination_parent_fd, follow_symlinks=False)
        if not _same_object(identity, published):
            raise PackageSnapshotError("published directory identity differs from the verified private snapshot")
        os.fsync(source_parent_fd)
        os.fsync(destination_parent_fd)
        return destination_path
    except OSError as exc:
        raise PackageSnapshotError(f"cannot atomically publish verified package: {exc}") from exc
    finally:
        if source_fd is not None:
            os.close(source_fd)
        os.close(source_parent_fd)
        os.close(destination_parent_fd)


@dataclass(frozen=True)
class SnapshotLimits:
    """Resource limits applied while copying an untrusted package tree."""

    max_files: int = MAX_FILES
    max_file_bytes: int = MAX_FILE_BYTES
    max_total_bytes: int = MAX_TOTAL_BYTES
    max_depth: int = MAX_DEPTH

    def __post_init__(self) -> None:
        for field_name, value in (
            ("max_files", self.max_files),
            ("max_file_bytes", self.max_file_bytes),
            ("max_total_bytes", self.max_total_bytes),
            ("max_depth", self.max_depth),
        ):
            if value <= 0:
                raise ValueError(f"{field_name} must be positive")


@dataclass
class _Counters:
    entries: int = 0
    total_bytes: int = 0


@dataclass(frozen=True)
class _Identity:
    device: int
    inode: int
    mode: int
    size: int
    mtime_ns: int
    ctime_ns: int

    @classmethod
    def from_stat(cls, value: os.stat_result) -> _Identity:
        return cls(
            device=value.st_dev,
            inode=value.st_ino,
            mode=value.st_mode,
            size=value.st_size,
            mtime_ns=value.st_mtime_ns,
            ctime_ns=value.st_ctime_ns,
        )


CopyHook = Callable[[Path, int], None]


def _require_posix_guards() -> None:
    missing = [name for name in ("O_NOFOLLOW", "O_DIRECTORY") if not hasattr(os, name)]
    if missing or not os.supports_dir_fd:
        details = ", ".join(missing) if missing else "dir_fd operations"
        raise PackageSnapshotError(f"secure package snapshots require POSIX support for {details}")


def _directory_flags() -> int:
    return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def _file_read_flags() -> int:
    return os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)


def _file_write_flags() -> int:
    return os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def _absolute_without_resolving(path: Path) -> Path:
    return Path(os.path.abspath(os.fspath(path)))


def _canonical_parent_with_unresolved_leaf(path: Path) -> Path:
    """Resolve existing parent aliases but never resolve the target leaf."""

    absolute = _absolute_without_resolving(path)
    try:
        parent = absolute.parent.resolve(strict=True)
    except OSError as exc:
        raise PackageSnapshotError(f"package path parent is not a real directory: {absolute.parent}: {exc}") from exc
    return parent / absolute.name


def _open_directory_path(path: Path) -> int:
    """Open an absolute directory path without following any component."""

    absolute = _absolute_without_resolving(path)
    current_fd = os.open(os.sep, _directory_flags())
    try:
        for component in absolute.parts[1:]:
            next_fd = os.open(component, _directory_flags(), dir_fd=current_fd)
            os.close(current_fd)
            current_fd = next_fd
        return current_fd
    except BaseException:
        os.close(current_fd)
        raise


def _assert_same_identity(before: _Identity, after: os.stat_result, relative: Path) -> None:
    current = _Identity.from_stat(after)
    if current != before:
        raise PackageSnapshotError(f"source changed while copying: {relative}")


def _same_object(identity: _Identity, current: os.stat_result) -> bool:
    return (
        identity.device == current.st_dev
        and identity.inode == current.st_ino
        and stat.S_IFMT(identity.mode) == stat.S_IFMT(current.st_mode)
    )


def _listed_identity(parent_fd: int, name: str, relative: Path) -> _Identity:
    try:
        listed = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    except OSError as exc:
        raise PackageSnapshotError(f"cannot inspect source entry {relative}: {exc}") from exc
    identity = _Identity.from_stat(listed)
    if stat.S_ISLNK(identity.mode):
        raise PackageSnapshotError(f"symbolic links are not allowed in package snapshots: {relative}")
    if not (stat.S_ISDIR(identity.mode) or stat.S_ISREG(identity.mode)):
        raise PackageSnapshotError(f"unsupported source file type in package snapshot: {relative}")
    return identity


def _open_checked(parent_fd: int, name: str, listed: _Identity, relative: Path, *, directory: bool) -> int:
    flags = _directory_flags() if directory else _file_read_flags()
    try:
        opened_fd = os.open(name, flags, dir_fd=parent_fd)
    except OSError as exc:
        raise PackageSnapshotError(f"cannot safely open source entry {relative}: {exc}") from exc
    try:
        _assert_same_identity(listed, os.fstat(opened_fd), relative)
    except BaseException:
        os.close(opened_fd)
        raise
    return opened_fd


def _copy_regular_file(
    source_parent_fd: int,
    destination_parent_fd: int,
    name: str,
    relative: Path,
    listed: _Identity,
    counters: _Counters,
    limits: SnapshotLimits,
    copy_hook: CopyHook | None,
) -> None:
    if listed.size > limits.max_file_bytes:
        raise PackageSnapshotError(f"source file exceeds {limits.max_file_bytes} bytes: {relative}")
    if counters.total_bytes + listed.size > limits.max_total_bytes:
        raise PackageSnapshotError(f"package exceeds {limits.max_total_bytes} total bytes")

    source_fd = _open_checked(source_parent_fd, name, listed, relative, directory=False)
    destination_fd: int | None = None
    copied = 0
    try:
        destination_fd = os.open(name, _file_write_flags(), 0o600, dir_fd=destination_parent_fd)
        os.fchmod(destination_fd, 0o600)
        while True:
            chunk = os.read(source_fd, COPY_CHUNK_BYTES)
            if not chunk:
                break
            copied += len(chunk)
            if copied > limits.max_file_bytes or counters.total_bytes + copied > limits.max_total_bytes:
                raise PackageSnapshotError(f"source grew beyond package snapshot limits: {relative}")
            view = memoryview(chunk)
            while view:
                written = os.write(destination_fd, view)
                if written <= 0:
                    raise PackageSnapshotError(f"short write while snapshotting: {relative}")
                view = view[written:]
            if copy_hook is not None:
                copy_hook(relative, copied)
        _assert_same_identity(listed, os.fstat(source_fd), relative)
        if copied != listed.size:
            raise PackageSnapshotError(f"source size changed while copying: {relative}")
        os.fsync(destination_fd)
    finally:
        if destination_fd is not None:
            os.close(destination_fd)
        os.close(source_fd)
    counters.total_bytes += copied


def _scan_names(directory_fd: int, relative: Path) -> list[str]:
    try:
        with os.scandir(directory_fd) as entries:
            names = sorted(entry.name for entry in entries)
    except OSError as exc:
        raise PackageSnapshotError(f"cannot enumerate source directory {relative}: {exc}") from exc
    if any(name in {"", ".", ".."} for name in names):
        raise PackageSnapshotError(f"source directory contains an invalid entry name: {relative}")
    return names


def _copy_directory(
    source_fd: int,
    destination_fd: int,
    relative: Path,
    counters: _Counters,
    limits: SnapshotLimits,
    copy_hook: CopyHook | None,
    *,
    depth: int,
) -> None:
    if depth > limits.max_depth:
        raise PackageSnapshotError(f"package directory depth exceeds {limits.max_depth}: {relative}")
    before = _Identity.from_stat(os.fstat(source_fd))
    names = _scan_names(source_fd, relative)
    for name in names:
        counters.entries += 1
        if counters.entries > limits.max_files:
            raise PackageSnapshotError(f"package exceeds {limits.max_files} filesystem entries")
        child_relative = relative / name
        listed = _listed_identity(source_fd, name, child_relative)
        if stat.S_ISREG(listed.mode):
            _copy_regular_file(
                source_fd,
                destination_fd,
                name,
                child_relative,
                listed,
                counters,
                limits,
                copy_hook,
            )
            continue

        child_source_fd = _open_checked(source_fd, name, listed, child_relative, directory=True)
        child_destination_fd: int | None = None
        try:
            os.mkdir(name, 0o700, dir_fd=destination_fd)
            child_destination_fd = os.open(name, _directory_flags(), dir_fd=destination_fd)
            os.fchmod(child_destination_fd, 0o700)
            _copy_directory(
                child_source_fd,
                child_destination_fd,
                child_relative,
                counters,
                limits,
                copy_hook,
                depth=depth + 1,
            )
            _assert_same_identity(listed, os.fstat(child_source_fd), child_relative)
        finally:
            if child_destination_fd is not None:
                os.close(child_destination_fd)
            os.close(child_source_fd)

    if _scan_names(source_fd, relative) != names:
        raise PackageSnapshotError(f"source directory entries changed while copying: {relative}")
    _assert_same_identity(before, os.fstat(source_fd), relative)


def _remove_tree_entry(parent_fd: int, name: str) -> None:
    """Remove one destination entry without following links (failure cleanup)."""

    try:
        value = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    except FileNotFoundError:
        return
    if stat.S_ISDIR(value.st_mode) and not stat.S_ISLNK(value.st_mode):
        child_fd = os.open(name, _directory_flags(), dir_fd=parent_fd)
        try:
            for child_name in _scan_names(child_fd, Path(name)):
                _remove_tree_entry(child_fd, child_name)
        finally:
            os.close(child_fd)
        os.rmdir(name, dir_fd=parent_fd)
    else:
        os.unlink(name, dir_fd=parent_fd)


def snapshot_package(
    source: Path,
    destination: Path,
    *,
    limits: SnapshotLimits | None = None,
    copy_hook: CopyHook | None = None,
) -> Path:
    """Copy ``source`` to a new private ``destination`` without following links.

    ``copy_hook`` is an optional observation hook invoked after each copied
    chunk.  It is primarily useful for deterministic race testing; any source
    mutation it performs is detected before this function can succeed.
    """

    _require_posix_guards()
    active_limits = limits or SnapshotLimits()
    source_path = _canonical_parent_with_unresolved_leaf(source)
    destination_path = _canonical_parent_with_unresolved_leaf(destination)
    if source_path == destination_path or source_path in destination_path.parents:
        raise PackageSnapshotError("snapshot destination must not be inside the source tree")
    if destination_path == Path(os.sep):
        raise PackageSnapshotError("snapshot destination cannot be the filesystem root")

    try:
        source_fd = _open_directory_path(source_path)
    except OSError as exc:
        raise PackageSnapshotError(f"source must be a real, non-symlink directory: {source_path}: {exc}") from exc

    destination_parent_fd: int | None = None
    destination_fd: int | None = None
    destination_identity: _Identity | None = None
    created_destination = False
    completed = False
    destination_name = destination_path.name
    try:
        destination_parent_fd = _open_directory_path(destination_path.parent)
        try:
            os.mkdir(destination_name, 0o700, dir_fd=destination_parent_fd)
        except FileExistsError as exc:
            raise PackageSnapshotError(f"snapshot destination already exists: {destination_path}") from exc
        created_destination = True
        destination_fd = os.open(destination_name, _directory_flags(), dir_fd=destination_parent_fd)
        os.fchmod(destination_fd, 0o700)
        destination_identity = _Identity.from_stat(os.fstat(destination_fd))
        attached = os.stat(destination_name, dir_fd=destination_parent_fd, follow_symlinks=False)
        if not _same_object(destination_identity, attached):
            raise PackageSnapshotError("snapshot destination changed while opening it")
        _copy_directory(
            source_fd,
            destination_fd,
            Path("."),
            _Counters(),
            active_limits,
            copy_hook,
            depth=0,
        )
        os.fsync(destination_fd)
        attached = os.stat(destination_name, dir_fd=destination_parent_fd, follow_symlinks=False)
        if not _same_object(destination_identity, attached):
            raise PackageSnapshotError("snapshot destination changed while copying")
        completed = True
        return destination_path
    except OSError as exc:
        raise PackageSnapshotError(f"cannot create secure package snapshot: {exc}") from exc
    finally:
        if destination_fd is not None:
            os.close(destination_fd)
        if (
            created_destination
            and not completed
            and destination_parent_fd is not None
            and destination_identity is not None
        ):
            # A failure leaves no partial tree.  On success the destination is
            # intentionally retained for the caller to validate.
            try:
                attached = os.stat(destination_name, dir_fd=destination_parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                attached = None
            if attached is not None and _same_object(destination_identity, attached):
                _remove_tree_entry(destination_parent_fd, destination_name)
        if destination_parent_fd is not None:
            os.close(destination_parent_fd)
        os.close(source_fd)
