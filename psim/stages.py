"""Every stage of the study: which requests it sends and how it reads the answers.

A stage's build() returns only requests whose inputs exist, so running a stage
again after an interruption sends nothing twice. Custom ids are deterministic.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from . import proofs as P
from . import schemas, textutil
from .context import Context, Spec


# -- parsing ---------------------------------------------------------------

def parse_proof(text: str, stop_reason: str | None) -> dict[str, Any]:
    proof, tagged = textutil.extract_proof(text)
    return {"proof": proof, "tagged": tagged, "truncated": stop_reason == "max_tokens"}


def parse_probe(text: str, stop_reason: str | None) -> dict[str, Any]:
    return {
        "recognition": textutil.extract_tag(text, "recognition") or "",
        "proof": textutil.extract_proof(text)[0],
        "continuation": textutil.extract_tag(text, "continuation") or text.strip(),
        "truncated": stop_reason == "max_tokens",
    }


def parse_json(text: str, stop_reason: str | None) -> dict[str, Any]:
    return json.loads(text)


# -- stage definitions -----------------------------------------------------

@dataclass(frozen=True)
class Stage:
    name: str
    build: Callable[[Context], list[Spec]]
    parse: Callable[[str, str | None], dict[str, Any]]
    config: str | None = None     # which [stages.*] block prices it (defaults to name)


def _gen_models(ctx: Context) -> tuple[str, ...]:
    return ctx.cfg.generators


def build_calib_bloat(ctx: Context) -> list[Spec]:
    m = ctx.cfg.stage("calib_bloat").model
    return [ctx.spec(f"bloat-{c['id']}", "calib_bloat", m,
                     ctx.prompt("bloat.txt", STATEMENT=c["statement"], PROOF=c["proof"]),
                     meta={"cal": c["id"]})
            for c in ctx.calibration]


def build_generate(ctx: Context) -> list[Spec]:
    system = ctx.prompt("prover.system.txt")
    out = []
    for gen in _gen_models(ctx):
        for t in ctx.theorems:
            for arm in [a for a in ("C", "S") if a in ctx.cfg.arms]:
                for s in range(ctx.cfg.samples):
                    out.append(ctx.spec(
                        f"gen-{arm}-{gen}-{t.id}-{s}", "generate", gen,
                        ctx.prompt(f"arm_{arm}.txt", STATEMENT=t.statement), system=system,
                        meta={"arm": arm, "gen": gen, "thm": t.id, "sample": s}))
    return out


def build_revise(ctx: Context) -> list[Spec]:
    """Arm V: only arm C proofs that passed the correctness gate are sent back for simplification."""
    if "V" not in ctx.cfg.arms:
        return []
    gate = P.gate(ctx)
    system = ctx.prompt("prover.system.txt")
    out = []
    for p in P.ai_proofs(ctx):
        if p.arm != "C" or gate.get(p.key) != "pass":
            continue
        t = ctx.by_id[p.thm]
        out.append(ctx.spec(
            f"rev-V-{p.gen}-{p.thm}-{p.sample}", "revise", p.gen,
            ctx.prompt("arm_V.txt", STATEMENT=t.statement, PROOF=p.text), system=system,
            meta={"arm": "V", "gen": p.gen, "thm": p.thm, "sample": p.sample}))
    return out


def build_probe_recall(ctx: Context) -> list[Spec]:
    """Arm R parts 1 and 2. Runs in its own conversation, after arms C and S (order control)."""
    system = ctx.prompt("prover.system.txt")
    return [ctx.spec(f"rec-{gen}-{t.id}", "probe_recall", gen,
                     ctx.prompt("probe_recall.txt", STATEMENT=t.statement), system=system,
                     meta={"gen": gen, "thm": t.id})
            for gen in _gen_models(ctx) for t in ctx.theorems]


def build_probe_completion(ctx: Context) -> list[Spec]:
    system = ctx.prompt("prover.system.txt")
    share = float(ctx.cfg.contamination["completion_split"])
    out = []
    for gen in _gen_models(ctx):
        for t in ctx.theorems:
            prefix, _ = textutil.split_for_completion(t.human_proof, share)
            out.append(ctx.spec(f"cmp-{gen}-{t.id}", "probe_completion", gen,
                                ctx.prompt("probe_completion.txt", STATEMENT=t.statement, PREFIX=prefix),
                                system=system, meta={"gen": gen, "thm": t.id}))
    return out


def build_probe_grade(ctx: Context) -> list[Spec]:
    rec = {(r.meta["gen"], r.meta["thm"]): r.parsed or {} for r in ctx.store.rows("probe_recall", "succeeded")}
    cmp_ = {(r.meta["gen"], r.meta["thm"]): r.parsed or {} for r in ctx.store.rows("probe_completion", "succeeded")}
    share = float(ctx.cfg.contamination["completion_split"])
    model = ctx.cfg.stage("probe_grade").model
    out = []
    for (gen, thm), r in rec.items():
        if (gen, thm) not in cmp_:
            continue
        t = ctx.by_id[thm]
        key = t.recognition_key
        _, suffix = textutil.split_for_completion(t.human_proof, share)
        user = ctx.prompt(
            "probe_grade.txt", STATEMENT=t.statement,
            NAMES=", ".join(key.get("names", [])) or "(none)",
            PEOPLE=", ".join(key.get("people", [])) or "(unknown)",
            YEAR=str(key.get("year") or key.get("source") or "(unknown)"),
            CENTRAL_IDEA=t.central_idea, SUFFIX=suffix,
            RECOGNITION=r.get("recognition", ""), RECALL_PROOF=r.get("proof", ""),
            CONTINUATION=cmp_[(gen, thm)].get("continuation", ""))
        out.append(ctx.spec(f"pg-{gen}-{thm}", "probe_grade", model, user, schema=schemas.PROBE_GRADE,
                            meta={"gen": gen, "thm": thm}))
    return out


def grade_config(ctx: Context, tier: str) -> str:
    """Tiers listed in [judging] easy_grade_tiers are graded with the [stages.grade_easy] settings."""
    easy = tuple(ctx.cfg.judging.get("easy_grade_tiers", ()))
    return "grade_easy" if tier in easy and "grade_easy" in ctx.cfg.stages else "grade"


def build_grade(ctx: Context) -> list[Spec]:
    """Two blind graders per proof, never the proof's own generator. Human proofs are graded too,
    as a check on the graders."""
    system = ctx.prompt("grader.system.txt")
    out = []
    for p in P.ai_proofs(ctx) + P.human_proofs(ctx):
        if p.truncated or not p.text.strip():
            continue
        t = ctx.by_id[p.thm]
        user = ctx.prompt("grade.txt", STATEMENT=t.statement, PROOF=textutil.clean(p.text))
        cfg_name = grade_config(ctx, t.tier)
        for g in P.graders_for(ctx, p.gen):
            out.append(ctx.spec(f"grd-{p.key}-{g}", "grade", g, user, system=system, schema=schemas.GRADE,
                                meta={"proof": p.key, "grader": g}, stage_cfg=cfg_name))
        # Second-panel (non-Claude) graders grade the same text as observers: their verdicts are
        # compared with the gate but never change it.
        for g in ctx.cfg.second_panel:
            out.append(ctx.spec(f"grd-{p.key}-{g}", "grade", g, user, system=system, schema=schemas.GRADE,
                                meta={"proof": p.key, "grader": g, "observer": True}, stage_cfg=cfg_name))
    return out


def build_restyle(ctx: Context) -> list[Spec]:
    """Same neutral rewrite for both sides: gate-passing AI proofs, every human proof, calibration pairs."""
    gate = P.gate(ctx)
    tmpl = ctx.cfg.judging["restyle_prompt"]
    system = ctx.prompt("restyle.system.txt")
    model = ctx.cfg.stage("restyle").model
    out = []
    for p in P.ai_proofs(ctx) + P.human_proofs(ctx):
        if p.gen != P.HUMAN and gate.get(p.key) != "pass":
            continue
        t = ctx.by_id[p.thm]
        out.append(ctx.spec(f"rst-{p.key}", "restyle", model,
                            ctx.prompt(tmpl, STATEMENT=t.statement, PROOF=textutil.clean(p.text)),
                            system=system, meta={"proof": p.key}))
    bloats = {r.meta["cal"]: (r.parsed or {}).get("proof", "") for r in ctx.store.rows("calib_bloat", "succeeded")}
    for c in ctx.calibration:
        if not bloats.get(c["id"]):
            continue
        for side, text in (("clean", c["proof"]), ("bloat", bloats[c["id"]])):
            out.append(ctx.spec(f"rst-{c['id']}-{side}", "restyle", model,
                                ctx.prompt(tmpl, STATEMENT=c["statement"], PROOF=textutil.clean(text)),
                                system=system, meta={"proof": f"{c['id']}-{side}"}))
    return out


def build_fidelity(ctx: Context) -> list[Spec]:
    originals = {p.key: p.text for p in P.ai_proofs(ctx) + P.human_proofs(ctx)}
    model = ctx.cfg.stage("fidelity").model
    out = []
    for r in ctx.store.rows("restyle", "succeeded"):
        k = r.meta["proof"]
        if k not in originals:
            continue
        out.append(ctx.spec(f"fid-{k}", "fidelity", model,
                            ctx.prompt("fidelity.txt", ORIGINAL=textutil.clean(originals[k]),
                                       REWRITE=(r.parsed or {}).get("proof", "")),
                            schema=schemas.FIDELITY, meta={"proof": k}))
    return out


def build_extract(ctx: Context) -> list[Spec]:
    texts = P.restyled(ctx)
    model = ctx.cfg.stage("extract").model
    thm_of = {p.key: p.thm for p in P.ai_proofs(ctx) + P.human_proofs(ctx)}
    return [ctx.spec(f"ext-{k}", "extract", model,
                     ctx.prompt("extract.txt", STATEMENT=ctx.by_id[thm_of[k]].statement, PROOF=text),
                     schema=schemas.EXTRACT, meta={"proof": k})
            for k, text in texts.items() if k in thm_of]


def build_calibrate(ctx: Context) -> list[Spec]:
    """Every judge, Claude panel and second panel, sees each known-answer pair in both orders."""
    texts = P.restyled(ctx)
    system = ctx.prompt("judge.system.txt")
    out = []
    for c in ctx.calibration:
        clean, bloat = texts.get(f"{c['id']}-clean"), texts.get(f"{c['id']}-bloat")
        if not clean or not bloat:
            continue
        for j in tuple(ctx.cfg.judging["panel"]) + ctx.cfg.second_panel:
            for order in (1, 2):
                a, b = (clean, bloat) if order == 1 else (bloat, clean)
                out.append(ctx.spec(
                    f"cal-{c['id']}-{j}-{order}", "calibrate", j,
                    ctx.prompt("judge.txt", STATEMENT=c["statement"], PROOF_1=a, PROOF_2=b),
                    system=system, schema=schemas.JUDGE,
                    meta={"cal": c["id"], "judge": j, "order": order, "clean_is": "1" if order == 1 else "2"}))
    return out


def _pairs(ctx: Context, arms: tuple[str, ...]) -> list[tuple[P.Proof, str, str]]:
    """(AI proof, its restyled text, the human restyled text) for gate-passing proofs."""
    gate, texts = P.gate(ctx), P.restyled(ctx)
    out = []
    for p in P.ai_proofs(ctx):
        hk = P.key("H", P.HUMAN, p.thm, 0)
        if p.arm in arms and gate.get(p.key) == "pass" and p.key in texts and hk in texts:
            out.append((p, texts[p.key], texts[hk]))
    return out


def build_blindtest(ctx: Context) -> list[Spec]:
    """20 AI-vs-human pairs, asked 'which is the AI's?', once raw (tells stripped) and once restyled."""
    pairs = _pairs(ctx, ("C",))
    rng = ctx.rng("blindtest")
    rng.shuffle(pairs)
    pairs = pairs[: int(ctx.cfg.judging["blindtest_pairs"])]
    human_raw = {t.id: textutil.clean(t.human_proof) for t in ctx.theorems}
    out = []
    for p, ai_text, hu_text in pairs:
        judges = P.judges_for(ctx, p.gen)
        if not judges:
            continue
        j = judges[0]
        for form, a, h in (("raw", textutil.clean(p.text), human_raw[p.thm]), ("rst", ai_text, hu_text)):
            ai_pos = rng.choice(("1", "2"))
            one, two = (a, h) if ai_pos == "1" else (h, a)
            out.append(ctx.spec(
                f"bt-{form}-{p.key}-{j}", "blindtest", j,
                ctx.prompt("blindtest.txt", STATEMENT=ctx.by_id[p.thm].statement, PROOF_1=one, PROOF_2=two),
                system=ctx.prompt("judge.system.txt"), schema=schemas.BLIND,
                meta={"proof": p.key, "judge": j, "form": form, "ai_pos": ai_pos}))
    return out


def build_judge(ctx: Context) -> list[Spec]:
    """Clarity: AI vs human, two judges that are not the generator. With orders_per_judge = 2
    each judge sees both orders; with 1 the first judge sees AI first and the second sees it second.
    Arms listed in trimmed_form_arms are also compared as claims-only texts (length control)."""
    if ctx.store.kv_get("blinding_failed") and not ctx.store.kv_get("accept_blinding_risk"):
        raise RuntimeError("blinding test failed: tighten the restyle (README, step 'If the blinding test fails')")
    trimmed = trimmed_texts(ctx)
    trim_arms = tuple(ctx.cfg.judging["trimmed_form_arms"])
    system = ctx.prompt("judge.system.txt")
    out = []
    for p, ai_text, hu_text in _pairs(ctx, tuple(ctx.cfg.arms)):
        hk = P.key("H", P.HUMAN, p.thm, 0)
        forms = [("full", ai_text, hu_text)]
        if p.arm in trim_arms and p.key in trimmed and hk in trimmed:
            forms.append(("trim", trimmed[p.key], trimmed[hk]))
        judges = P.judges_for(ctx, p.gen)
        # One judge left after calibration (a judge was dropped): it sees both orders.
        both = int(ctx.cfg.judging.get("orders_per_judge", 2)) == 2 or len(judges) < 2
        plan_ = [(j, (1, 2) if both else (i % 2 + 1,), "claude") for i, j in enumerate(judges)]
        # Second panel: every comparison, both orders, same restyled texts and prompt (family-bias control).
        plan_ += [(j, (1, 2), "second") for j in P.second_judges(ctx)]
        for j, orders, panel in plan_:
            for form, a, h in forms:
                for order in orders:
                    one, two = (a, h) if order == 1 else (h, a)
                    out.append(ctx.spec(
                        f"jdg-{form}-{p.key}-{j}-{order}", "judge", j,
                        ctx.prompt("judge.txt", STATEMENT=ctx.by_id[p.thm].statement, PROOF_1=one, PROOF_2=two),
                        system=system, schema=schemas.JUDGE,
                        meta={"proof": p.key, "judge": j, "form": form, "order": order, "panel": panel,
                              "ai_is": "1" if order == 1 else "2"}))
    return out


def build_same_idea(ctx: Context) -> list[Spec]:
    rng = ctx.rng("same_idea")
    model = ctx.cfg.stage("same_idea").model
    out = []
    for p, ai_text, hu_text in _pairs(ctx, tuple(ctx.cfg.arms)):
        ai_pos = rng.choice(("1", "2"))
        one, two = (ai_text, hu_text) if ai_pos == "1" else (hu_text, ai_text)
        out.append(ctx.spec(f"idea-{p.key}", "same_idea", model,
                            ctx.prompt("same_idea.txt", STATEMENT=ctx.by_id[p.thm].statement, PROOF_1=one, PROOF_2=two),
                            schema=schemas.SAME_IDEA, meta={"proof": p.key, "ai_pos": ai_pos}))
    return out


def trimmed_texts(ctx: Context) -> dict[str, str]:
    """Claims-only version of each proof, from the extraction stage."""
    out = {}
    for r in ctx.store.rows("extract", "succeeded"):
        claims = (r.parsed or {}).get("claims", [])
        if claims:
            out[r.meta["proof"]] = "\n".join(f"{i}. {c['text']}" for i, c in enumerate(claims, 1))
    return out


STAGES: dict[str, Stage] = {s.name: s for s in [
    Stage("calib_bloat", build_calib_bloat, parse_proof),
    Stage("generate", build_generate, parse_proof),
    Stage("probe_recall", build_probe_recall, parse_probe),
    Stage("probe_completion", build_probe_completion, parse_probe),
    Stage("probe_grade", build_probe_grade, parse_json),
    Stage("grade", build_grade, parse_json),
    Stage("revise", build_revise, parse_proof),
    Stage("restyle", build_restyle, parse_proof),
    Stage("fidelity", build_fidelity, parse_json),
    Stage("extract", build_extract, parse_json),
    Stage("calibrate", build_calibrate, parse_json),
    Stage("blindtest", build_blindtest, parse_json),
    Stage("judge", build_judge, parse_json),
    Stage("same_idea", build_same_idea, parse_json),
]}

# Order of a full run. Grading runs twice: once for arms C and S and the human
# proofs, again after arm V. Restyle and fidelity likewise pick up arm V proofs.
PIPELINE: list[str] = [
    "calib_bloat", "generate", "probe_recall", "probe_completion", "probe_grade",
    "grade", "revise", "grade", "restyle", "fidelity", "extract",
    "calibrate", "blindtest", "judge", "same_idea",
]

# Hooks that run after a stage finishes (they read results and set flags).
AFTER: dict[str, Callable[[Context], None]] = {}


def _after_calibrate(ctx: Context) -> None:
    panel, second = tuple(ctx.cfg.judging["panel"]), ctx.cfg.second_panel
    # An item a judge was never tested on (no padded proof was made, or the request is missing)
    # counts as a miss, so calibration can never pass by default.
    misses: dict[str, set[str]] = {j: {c["id"] for c in ctx.calibration} for j in panel + second}
    for j, cal in {(r.meta["judge"], r.meta["cal"]) for r in ctx.store.rows("calibrate")}:
        if j in misses:
            misses[j].discard(cal)
    for r in ctx.store.rows("calibrate"):
        j, cal = r.meta["judge"], r.meta["cal"]
        if j not in misses:
            continue
        if r.status != "succeeded" or (r.parsed or {}).get("overall") != r.meta["clean_is"]:
            misses[j].add(cal)
    limit = int(ctx.cfg.judging["calibration_max_misses"])
    ok = [j for j in panel if len(misses[j]) <= limit]
    ctx.store.kv_set("calibration_misses", {j: sorted(m) for j, m in misses.items()})
    ctx.store.kv_set("judges_ok", ok)
    # A second-panel judge that fails calibration is left out of the family-bias check (and the
    # report says so); it never stops the main study.
    ctx.store.kv_set("second_judges_ok", [j for j in second if len(misses[j]) <= limit])
    need = int(ctx.cfg.judging.get("min_claude_judges", ctx.cfg.judging["judges_per_item"]))
    if len(ok) < need:
        raise RuntimeError(f"only {len(ok)} judges passed calibration ({ok}); the plan needs at least {need}")


def _after_blindtest(ctx: Context) -> None:
    hits = {"raw": [0, 0], "rst": [0, 0]}
    for r in ctx.store.rows("blindtest", "succeeded"):
        h = hits[r.meta["form"]]
        h[1] += 1
        h[0] += int((r.parsed or {}).get("ai") == r.meta["ai_pos"])
    rates = {f: (h[0] / h[1] if h[1] else None) for f, h in hits.items()}
    ctx.store.kv_set("blindtest_rates", rates)
    limit = float(ctx.cfg.judging["blindtest_max_rate"])
    ctx.store.kv_set("blinding_failed", rates["rst"] is not None and rates["rst"] > limit)


AFTER["calibrate"] = _after_calibrate
AFTER["blindtest"] = _after_blindtest
