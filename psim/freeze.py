"""Pre-registration freeze: hashes everything that defines the study."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

FROZEN = ["PREREGISTRATION.md", "config.toml", "prompts", "theorems", "calibration", "psim"]


def digest(root: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for name in FROZEN:
        p = root / name
        paths = [p] if p.is_file() else sorted(x for x in p.rglob("*") if x.is_file() and "__pycache__" not in x.parts)
        for f in paths:
            files[str(f.relative_to(root))] = hashlib.sha256(f.read_bytes()).hexdigest()
    return files


def total(files: dict[str, str]) -> str:
    h = hashlib.sha256()
    for k in sorted(files):
        h.update(f"{k}:{files[k]}\n".encode())
    return h.hexdigest()


def freeze(root: Path) -> str:
    files = digest(root)
    t = total(files)
    (root / "FREEZE.json").write_text(json.dumps({"sha256": t, "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                                    "files": files}, indent=2), encoding="utf-8")
    return t


def check(root: Path) -> tuple[bool, list[str]]:
    f = root / "FREEZE.json"
    if not f.exists():
        return False, ["not frozen yet: run `psim freeze` after the final theorem and prompt check"]
    saved = json.loads(f.read_text(encoding="utf-8"))["files"]
    now = digest(root)
    changed = sorted(k for k in set(saved) | set(now) if saved.get(k) != now.get(k))
    return not changed, [f"changed since freeze: {k}" for k in changed]
