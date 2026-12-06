"""Shared run context: config, state, theorems, prompts and request building."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import pricing
from .config import Config, StageSpec
from .store import Store
from .theorems import Theorem, load_all


@dataclass
class Spec:
    """One request to send, plus what it is about."""

    custom_id: str
    stage: str
    model: str                      # model key from config, e.g. "opus"
    params: dict[str, Any]
    meta: dict[str, Any] = field(default_factory=dict)


class Context:
    def __init__(self, cfg: Config, store: Store, results_dir: Path | None = None):
        self.cfg = cfg
        self.store = store
        self.results_dir = results_dir or cfg.results_dir
        self.theorems: list[Theorem] = load_all(cfg.root, cfg.tiers)
        self.by_id = {t.id: t for t in self.theorems}
        self.calibration = _load_calibration(cfg.root, self.theorems)

    # -- prompts --------------------------------------------------------
    def prompt(self, name: str, **values: str) -> str:
        text = (self.cfg.root / "prompts" / name).read_text(encoding="utf-8").strip()
        for k, v in values.items():
            text = text.replace(f"<<{k}>>", v)
        if "<<" in text and ">>" in text.split("<<", 1)[1]:
            leftover = text.split("<<", 1)[1].split(">>", 1)[0]
            if leftover.isupper():
                raise ValueError(f"prompt {name}: placeholder <<{leftover}>> was not filled")
        return text

    def rng(self, purpose: str) -> random.Random:
        return random.Random(f"{self.cfg.seed}:{purpose}")

    # -- request building ----------------------------------------------
    def spec(self, custom_id: str, stage: str, model: str, user: str, *, system: str | None = None,
             schema: dict | None = None, meta: dict | None = None, stage_cfg: str | None = None) -> Spec:
        sc: StageSpec = self.cfg.stage(stage_cfg or stage)
        output_config: dict[str, Any] = {"effort": sc.effort}
        if schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        params: dict[str, Any] = {
            "model": self.cfg.model(model).id,
            "max_tokens": max(sc.max_tokens, self.cfg.model(model).min_max_tokens),
            "messages": [{"role": "user", "content": user}],
            "output_config": output_config,
        }
        if system:
            params["system"] = system
        if len(custom_id) > 64:
            raise ValueError(f"custom_id too long: {custom_id}")
        meta = dict(meta or {})
        if stage_cfg:
            meta["stage_cfg"] = stage_cfg
        return Spec(custom_id=custom_id, stage=stage, model=model, params=params, meta=meta)

    def costs(self, spec: Spec, stage_cfg: str | None = None) -> tuple[float, float]:
        """(worst case, expected) cost of one request in USD at batch prices."""
        sc = self.cfg.stage(stage_cfg or spec.meta.get("stage_cfg", spec.stage))
        text = (spec.params.get("system") or "") + "".join(m["content"] for m in spec.params["messages"])
        tin = pricing.est_tokens(text)
        # Worst case: every output token the request may use, and input half again over the estimate.
        worst = pricing.usd(self.cfg, spec.model, int(tin * 1.5), int(spec.params["max_tokens"]))
        expected = pricing.usd(self.cfg, spec.model, tin, self.expected_out(sc.name, spec.model))
        return worst, expected

    def expected_out(self, stage: str, model: str) -> int:
        n, avg = self.store.observed_output(stage, model)
        if n >= 3:
            return int(avg)
        return int(self.cfg.stage(stage).est_out * self.cfg.model(model).est_out_scale)


def _load_calibration(root: Path, theorems: list[Theorem]) -> list[dict[str, str]]:
    """Ten known-answer items: every Tier A human proof plus the extra items in calibration/."""
    items = [{"id": f"cal{t.id}", "statement": t.statement, "proof": t.human_proof}
             for t in theorems if t.tier == "A"]
    for path in sorted((root / "calibration").glob("*.json")):
        d = json.loads(path.read_text(encoding="utf-8"))
        items.append({"id": d["id"], "statement": d["statement"], "proof": d["proof"]})
    return items[:10]
