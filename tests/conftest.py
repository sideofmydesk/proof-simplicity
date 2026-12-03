"""Shared fixtures: every test works on a throwaway copy of the study folder, offline."""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from psim import config as config_mod  # noqa: E402
from psim.backend import FakeBackend  # noqa: E402
from psim.context import Context  # noqa: E402
from psim.runner import Runner  # noqa: E402
from psim.store import Store  # noqa: E402


@pytest.fixture()
def study(tmp_path: Path) -> Path:
    for name in ("config.toml", "prompts", "theorems", "calibration"):
        src = ROOT / name
        (shutil.copytree if src.is_dir() else shutil.copy)(src, tmp_path / name)
    return tmp_path


def set_value(root: Path, key: str, value: str) -> None:
    """Change the first `key = ...` line of the copied config.toml."""
    path = root / "config.toml"
    text, n = re.subn(rf"(?m)^{re.escape(key)}\s*=.*$", f"{key} = {value}", path.read_text(), count=1)
    assert n == 1, key
    path.write_text(text)


def make_runner(root: Path, **fake: object) -> tuple[Context, Runner]:
    cfg = config_mod.load(root)
    ctx = Context(cfg, Store(cfg.data_dir / "test.sqlite"), results_dir=cfg.results_dir / "test")
    ctx.store.kv_set("accept_blinding_risk", True)
    return ctx, Runner(ctx, FakeBackend(seed=cfg.seed, **fake), sleep=lambda s: None, log=lambda m: None)
