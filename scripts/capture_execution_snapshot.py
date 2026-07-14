#!/usr/bin/env python3
"""Capture a complete, non-following file-tree snapshot for strict scope proof."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def entry(root: Path, path: Path) -> dict[str, Any]:
    relative = "." if path == root else path.relative_to(root).as_posix()
    metadata = path.lstat()
    result: dict[str, Any] = {"path": relative, "mode": stat.S_IMODE(metadata.st_mode)}
    if stat.S_ISLNK(metadata.st_mode):
        result.update({"type": "symlink", "link_target": os.readlink(path)})
    elif stat.S_ISDIR(metadata.st_mode):
        result["type"] = "directory"
    elif stat.S_ISREG(metadata.st_mode):
        result.update({"type": "file", "size": metadata.st_size, "sha256": sha256(path)})
    else:
        raise ValueError(f"unsupported file type in snapshot: {path}")
    return result


def capture(kind: str, value: str) -> dict[str, Any]:
    root = Path(value).expanduser()
    if not root.is_absolute():
        raise ValueError(f"snapshot root must be absolute: {value}")
    root = root.resolve(strict=False)
    if not root.exists() and not root.is_symlink():
        return {"kind": kind, "path": str(root), "exists": False, "entries": []}
    paths = [root]
    if root.is_dir() and not root.is_symlink():
        paths.extend(sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()))
    return {
        "kind": kind,
        "path": str(root),
        "exists": True,
        "entries": [entry(root, path) for path in paths],
    }


def parse_root(value: str) -> tuple[str, str]:
    kind, separator, path = value.partition(":")
    if not separator or kind not in {"authorized", "protected"} or not path:
        raise argparse.ArgumentTypeError("--root must be authorized:/absolute/path or protected:/absolute/path")
    return kind, path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("before", "after"), required=True)
    parser.add_argument("--session-nonce", required=True)
    parser.add_argument("--root", action="append", type=parse_root, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if len(args.session_nonce) < 16:
            raise ValueError("session nonce must be at least 16 characters")
        roots = [capture(kind, path) for kind, path in args.root]
        identities = [(item["kind"], item["path"]) for item in roots]
        if len(identities) != len(set(identities)):
            raise ValueError("snapshot roots contain duplicates")
        output = args.output.expanduser()
        if not output.is_absolute():
            raise ValueError("snapshot output must be absolute")
        output.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": 1,
            "capture_phase": args.phase,
            "session_nonce": args.session_nonce,
            "captured_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "roots": roots,
        }
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        result = {"schema_version": 1, "status": "ok", "snapshot": str(output.resolve()), "roots": len(roots)}
        exit_code = 0
    except Exception as exc:
        result = {"schema_version": 1, "status": "error", "error": str(exc)}
        exit_code = 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
