"""Typed access to config.toml."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    import tomli as tomllib  # type: ignore[no-redef]


@dataclass(frozen=True)
class ModelSpec:
    key: str
    id: str
    usd_in: float
    usd_out: float


@dataclass(frozen=True)
class StageSpec:
    name: str
    model: str | None
    effort: str
    max_tokens: int
    est_in: int
    est_out: int


@dataclass(frozen=True)
class Config:
    root: Path
    raw: dict[str, Any]
    seed: int
    samples: int
    generators: tuple[str, ...]
    arms: tuple[str, ...]
    tiers: tuple[str, ...]
    plan_usd: float
    hard_cap_usd: float
    credit_expires: dt.date
    allow_over_plan: bool
    batch_discount: float
    poll_seconds: int
    max_attempts: int
    chunk_max_requests: int
    models: dict[str, ModelSpec]
    stages: dict[str, StageSpec]
    judging: dict[str, Any] = field(default_factory=dict)
    contamination: dict[str, Any] = field(default_factory=dict)
    analysis: dict[str, Any] = field(default_factory=dict)

    @property
    def data_dir(self) -> Path:
        return self.root / "data"

    @property
    def results_dir(self) -> Path:
        return self.root / "results"

    def stage(self, name: str) -> StageSpec:
        return self.stages[name]

    def model(self, key: str) -> ModelSpec:
        return self.models[key]


def load(root: Path | str = ".") -> Config:
    root = Path(root).resolve()
    raw = tomllib.loads((root / "config.toml").read_text(encoding="utf-8"))
    study, budget, api = raw["study"], raw["budget"], raw["api"]
    models = {
        key: ModelSpec(key=key, id=v["id"], usd_in=float(v["usd_in"]), usd_out=float(v["usd_out"]))
        for key, v in raw["models"].items()
    }
    stages = {
        name: StageSpec(
            name=name,
            model=v.get("model"),
            effort=v["effort"],
            max_tokens=int(v["max_tokens"]),
            est_in=int(v["est_in"]),
            est_out=int(v["est_out"]),
        )
        for name, v in raw["stages"].items()
    }
    cfg = Config(
        root=root,
        raw=raw,
        seed=int(study["seed"]),
        samples=int(study["samples_per_cell"]),
        generators=tuple(study["generators"]),
        arms=tuple(study["arms"]),
        tiers=tuple(study["tiers"]),
        plan_usd=float(budget["plan_usd"]),
        hard_cap_usd=float(budget["hard_cap_usd"]),
        credit_expires=dt.date.fromisoformat(budget["credit_expires"]),
        allow_over_plan=bool(budget["allow_over_plan"]),
        batch_discount=float(api["batch_discount"]),
        poll_seconds=int(api["poll_seconds"]),
        max_attempts=int(api["max_attempts"]),
        chunk_max_requests=int(api["chunk_max_requests"]),
        models=models,
        stages=stages,
        judging=raw["judging"],
        contamination=raw["contamination"],
        analysis=raw["analysis"],
    )
    _validate(cfg)
    return cfg


def _validate(cfg: Config) -> None:
    for g in cfg.generators:
        if g not in cfg.models:
            raise ValueError(f"generator {g!r} is not in [models]")
    for j in cfg.judging["panel"]:
        if j not in cfg.models:
            raise ValueError(f"judge {j!r} is not in [models]")
    for s in cfg.stages.values():
        if s.model and s.model not in cfg.models:
            raise ValueError(f"stage {s.name}: model {s.model!r} is not in [models]")
    if cfg.hard_cap_usd < cfg.plan_usd:
        raise ValueError("hard_cap_usd must be at least plan_usd")
    if not set(cfg.arms) <= {"C", "S", "V"}:
        raise ValueError("arms must be a subset of C, S, V")
    if "V" in cfg.arms and "C" not in cfg.arms:
        raise ValueError("arm V needs arm C")
    if int(cfg.judging["judges_per_item"]) < 2:
        raise ValueError("the plan requires at least two judges per item")
    if int(cfg.judging.get("orders_per_judge", 2)) not in (1, 2):
        raise ValueError("orders_per_judge must be 1 or 2")
    if int(cfg.judging.get("orders_per_judge", 2)) == 1 and int(cfg.judging["judges_per_item"]) % 2:
        raise ValueError("orders_per_judge = 1 needs an even judges_per_item so both orders are used equally")
