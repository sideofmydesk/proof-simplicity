"""Views over finished requests: AI proofs, human proofs, the correctness gate, restyled texts."""

from __future__ import annotations

import csv
from dataclasses import dataclass

from . import textutil
from .context import Context

HUMAN = "human"


@dataclass(frozen=True)
class Proof:
    key: str          # "<arm>-<generator>-<theorem>-<sample>", human: "H-human-<theorem>-0"
    arm: str          # C | S | V | H
    gen: str          # model key or "human"
    thm: str
    sample: int
    text: str         # raw proof text (tags removed)
    truncated: bool = False
    tagged: bool = True
    thinking_tokens: int = 0
    output_tokens: int = 0


def key(arm: str, gen: str, thm: str, sample: int) -> str:
    return f"{arm}-{gen}-{thm}-{sample}"


def ai_proofs(ctx: Context) -> list[Proof]:
    out: list[Proof] = []
    for stage in ("generate", "revise"):
        for r in ctx.store.rows(stage, ("succeeded", "truncated", "refused")):
            m = r.meta
            parsed = r.parsed or {}
            out.append(Proof(
                key=key(m["arm"], m["gen"], m["thm"], m["sample"]), arm=m["arm"], gen=m["gen"], thm=m["thm"],
                sample=m["sample"], text=parsed.get("proof", ""),
                truncated=r.status != "succeeded" or bool(parsed.get("truncated")),
                tagged=bool(parsed.get("tagged", False)),
                thinking_tokens=r.thinking_tokens or 0, output_tokens=r.output_tokens or 0,
            ))
    return out


def human_proofs(ctx: Context) -> list[Proof]:
    return [Proof(key=key("H", HUMAN, t.id, 0), arm="H", gen=HUMAN, thm=t.id, sample=0, text=t.human_proof)
            for t in ctx.theorems]


def graders_for(ctx: Context, gen: str) -> list[str]:
    order = ctx.cfg.judging.get("grader_order") or ctx.cfg.judging["panel"]
    panel = [j for j in order if j != gen]
    return panel[: int(ctx.cfg.judging["judges_per_item"])]


def judges_for(ctx: Context, gen: str) -> list[str]:
    ok = ctx.store.kv_get("judges_ok")
    panel = [j for j in ctx.cfg.judging["panel"] if j != gen and (ok is None or j in ok)]
    return panel[: int(ctx.cfg.judging["judges_per_item"])]


def second_judges(ctx: Context) -> list[str]:
    """Second-panel judges that passed calibration (all of them before calibration has run)."""
    ok = ctx.store.kv_get("second_judges_ok")
    return [j for j in ctx.cfg.second_panel if ok is None or j in ok]


def gate(ctx: Context) -> dict[str, str]:
    """Correctness gate per proof key: pass | fail | disputed | pending."""
    decisions = _human_decisions(ctx)
    verdicts: dict[str, list[str]] = {}
    for r in ctx.store.rows("grade"):
        if r.meta.get("observer"):
            continue  # second-panel graders are compared with the gate, never part of it
        if r.status in ("succeeded",) and r.parsed:
            verdicts.setdefault(r.meta["proof"], []).append(r.parsed.get("verdict", "wrong"))
        elif r.status in ("refused", "truncated", "failed"):
            verdicts.setdefault(r.meta["proof"], []).append("ungraded")
    out: dict[str, str] = {}
    for p in ai_proofs(ctx) + human_proofs(ctx):
        if p.truncated or not p.text.strip():
            out[p.key] = "fail"
            continue
        if p.key in decisions:
            out[p.key] = decisions[p.key]
            continue
        need = len(graders_for(ctx, p.gen))
        v = verdicts.get(p.key, [])
        if len(v) < need:
            out[p.key] = "pending"
        elif "ungraded" in v:
            out[p.key] = "disputed"
        elif all(x in ("correct", "minor_gap") for x in v):
            out[p.key] = "pass"
        elif all(x == "wrong" for x in v):
            out[p.key] = "fail"
        else:
            out[p.key] = "disputed"
    return out


def _human_decisions(ctx: Context) -> dict[str, str]:
    path = ctx.results_dir / "human_review_decisions.csv"
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as f:
        return {row["proof_key"]: row["decision"].strip().lower() for row in csv.DictReader(f)
                if row.get("decision", "").strip().lower() in ("pass", "fail")}


def restyled(ctx: Context) -> dict[str, str]:
    """Restyled text per key. A study proof is usable only after its fidelity check; a rejected
    rewrite falls back to the cleaned original (and is counted in the report)."""
    out: dict[str, str] = {}
    fid = {r.meta["proof"]: (r.parsed or {}) for r in ctx.store.rows("fidelity", "succeeded")}
    originals = {p.key: p.text for p in ai_proofs(ctx) + human_proofs(ctx)}
    for r in ctx.store.rows("restyle", "succeeded"):
        k = r.meta["proof"]
        text = (r.parsed or {}).get("proof", "")
        if k in originals:
            if k not in fid:
                continue
            out[k] = text if (faithful(fid[k]) and text) else textutil.clean(originals[k])
        elif text:
            out[k] = text  # calibration items
    return out


def restyle_rejected(ctx: Context) -> set[str]:
    return {r.meta["proof"] for r in ctx.store.rows("fidelity", "succeeded") if not faithful(r.parsed or {})}


def faithful(f: dict) -> bool:
    return bool(f.get("faithful")) and not any(f.get(k) for k in ("added", "dropped", "changed", "reordered"))
