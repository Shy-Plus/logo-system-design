#!/usr/bin/env python3
"""Tests for the no-follow package snapshot boundary."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

import sys


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from package_snapshot import (  # noqa: E402
    PackageSnapshotError,
    SnapshotLimits,
    atomic_publish_directory_no_replace,
    snapshot_package,
)


@unittest.skipUnless(hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY"), "requires POSIX openat")
class PackageSnapshotTests(unittest.TestCase):
    def test_copies_regular_tree_into_private_destination(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            (source / "nested").mkdir()
            (source / "root.txt").write_text("root", encoding="utf-8")
            (source / "nested" / "asset.bin").write_bytes(b"asset")

            destination = snapshot_package(source, root / "snapshot")

            self.assertEqual((destination / "root.txt").read_text(encoding="utf-8"), "root")
            self.assertEqual((destination / "nested" / "asset.bin").read_bytes(), b"asset")
            self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE((destination / "nested").stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE((destination / "root.txt").stat().st_mode), 0o600)

    def test_rejects_source_symlink_and_symlink_member(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            target = root / "target"
            target.mkdir()
            (target / "secret.txt").write_text("secret", encoding="utf-8")
            (source / "link").symlink_to(target, target_is_directory=True)

            with self.assertRaisesRegex(PackageSnapshotError, "symbolic links"):
                snapshot_package(source, root / "member-snapshot")

            source_link = root / "source-link"
            source_link.symlink_to(source, target_is_directory=True)
            with self.assertRaisesRegex(PackageSnapshotError, "non-symlink directory"):
                snapshot_package(source_link, root / "root-snapshot")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO is not supported")
    def test_rejects_fifo_without_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            os.mkfifo(source / "pipe")

            with self.assertRaisesRegex(PackageSnapshotError, "unsupported source file type"):
                snapshot_package(source, root / "snapshot")

    def test_detects_source_mutation_during_copy(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            payload = source / "payload.bin"
            payload.write_bytes(b"a" * (2 * 1024 * 1024))
            mutated = False

            def mutate(relative: Path, copied: int) -> None:
                nonlocal mutated
                if not mutated and relative == Path("payload.bin") and copied:
                    mutated = True
                    with payload.open("ab") as output:
                        output.write(b"changed")

            with self.assertRaisesRegex(PackageSnapshotError, "source changed|source grew"):
                snapshot_package(source, root / "snapshot", copy_hook=mutate)
            self.assertFalse((root / "snapshot").exists())

    def test_detects_path_replacement_during_copy(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            payload = source / "payload.bin"
            payload.write_bytes(b"a" * (2 * 1024 * 1024))
            replaced = False

            def replace(relative: Path, copied: int) -> None:
                nonlocal replaced
                if not replaced and relative == Path("payload.bin") and copied:
                    replaced = True
                    payload.rename(source / "original.bin")
                    payload.write_bytes(b"replacement")

            with self.assertRaisesRegex(PackageSnapshotError, "source directory entries changed|source changed"):
                snapshot_package(source, root / "snapshot", copy_hook=replace)
            self.assertFalse((root / "snapshot").exists())

    def test_rejects_existing_destination_and_resource_overflow(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            (source / "one").write_bytes(b"1")
            (source / "two").write_bytes(b"22")
            existing = root / "existing"
            existing.mkdir()

            with self.assertRaisesRegex(PackageSnapshotError, "already exists"):
                snapshot_package(source, existing)
            with self.assertRaisesRegex(PackageSnapshotError, "exceeds 1 filesystem entries"):
                snapshot_package(source, root / "limited", limits=SnapshotLimits(max_files=1))
            with self.assertRaisesRegex(PackageSnapshotError, "source file exceeds 1 bytes"):
                snapshot_package(source, root / "single-byte", limits=SnapshotLimits(max_file_bytes=1))
            with self.assertRaisesRegex(PackageSnapshotError, "package exceeds 1 total bytes"):
                snapshot_package(source, root / "total-byte", limits=SnapshotLimits(max_total_bytes=1))

    def test_atomic_publication_never_replaces_existing_winner(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidate = root / "candidate"
            candidate.mkdir()
            (candidate / "asset.txt").write_text("verified", encoding="utf-8")
            winner = root / "winner"
            winner.mkdir()
            (winner / "asset.txt").write_text("existing", encoding="utf-8")

            with self.assertRaisesRegex(PackageSnapshotError, "already exists"):
                atomic_publish_directory_no_replace(candidate, winner)
            self.assertEqual((winner / "asset.txt").read_text(encoding="utf-8"), "existing")
            self.assertEqual((candidate / "asset.txt").read_text(encoding="utf-8"), "verified")

    def test_publication_uses_verified_snapshot_not_mutated_staging(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            staging = root / "staging"
            staging.mkdir()
            (staging / "asset.txt").write_text("verified", encoding="utf-8")
            private_root = root / "private-root"
            private_root.mkdir(mode=0o700)
            candidate = snapshot_package(staging, private_root / "private-candidate")
            candidate_inode = candidate.stat().st_ino

            (staging / "asset.txt").write_text("attacker-mutated-after-snapshot", encoding="utf-8")
            published = atomic_publish_directory_no_replace(candidate, root / "published")

            self.assertEqual(published.stat().st_ino, candidate_inode)
            self.assertEqual((published / "asset.txt").read_text(encoding="utf-8"), "verified")
            self.assertEqual((staging / "asset.txt").read_text(encoding="utf-8"), "attacker-mutated-after-snapshot")


if __name__ == "__main__":
    unittest.main()
