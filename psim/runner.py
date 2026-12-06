"""Runs stages through a batch backend under the spending guard."""

from __future__ import annotations

import datetime as dt
import math
import time
from dataclasses import dataclass
from typing import Callable

from . import pricing
from . import proofs as P
from . import stages as S
from .backend import Backend, Result
from .context import Context, Spec
from .stages import AFTER, PIPELINE, STAGES


class BudgetStop(RuntimeError):
    """Raised when sending more would break the plan budget or the hard cap."""


@dataclass
class Plan:
    rows: list[tuple[str, str, int, float]]   # (stage, model, requests left, expected USD)

    @property
    def total(self) -> float:
        return sum(r[3] for r in self.rows)

    def total_for(self, models: tuple[str, ...]) -> float:
        return sum(r[3] for r in self.rows if r[1] in models)


# -- planning --------------------------------------------------------------

def potential_counts(ctx: Context) -> dict[tuple[str, str], int]:
    """Upper-bound request counts per (stage, model), assuming every proof passes the gate."""
    cfg, T = ctx.cfg, len(ctx.theorems)
    s, gens, arms = cfg.samples, cfg.generators, cfg.arms
    first_arms = [a for a in ("C", "S") if a in arms]
    n_cal = len(ctx.calibration)
    st = lambda name: cfg.stage(name).model  # noqa: E731
    c: dict[tuple[str, str], int] = {}

    def add(stage: str, model: str, n: int) -> None:
        c[(stage, model)] = c.get((stage, model), 0) + n

    add("calib_bloat", st("calib_bloat"), n_cal)
    # Downstream of the correctness gate only passing proofs go on. Until the first grading round
    # has finished the planner assumes [budget] assume_gate_pass_rate (1.0 = every proof passes);
    # after it, the observed pass rate of arms C and S.
    rate = _pass_rate(ctx)
    down = lambda n: int(math.ceil(n * rate))  # noqa: E731
    by_cfg: dict[str, int] = {}
    for t in ctx.theorems:
        k = S.grade_config(ctx, t.tier)
        by_cfg[k] = by_cfg.get(k, 0) + 1
    for g in gens:
        add("generate", g, T * len(first_arms) * s)
        add("probe_recall", g, T)
        add("probe_completion", g, T)
        if "V" in arms:
            add("revise", g, down(T * s))
        for grader in P.graders_for(ctx, g):
            for k, n in by_cfg.items():
                add(k, grader, n * len(first_arms) * s + (down(n * s) if "V" in arms else 0))
        judges = [j for j in cfg.judging["panel"] if j != g][: int(cfg.judging["judges_per_item"])]
        for j in judges:
            for arm in arms:
                forms = 2 if arm in cfg.judging["trimmed_form_arms"] else 1
                add("judge", j, down(T * s) * forms * int(cfg.judging.get("orders_per_judge", 2)))
        for j in cfg.second_panel:  # observer grades on every proof; both orders on every comparison
            for k, n in by_cfg.items():
                add(k, j, n * len(first_arms) * s + (down(n * s) if "V" in arms else 0))
            for arm in arms:
                forms = 2 if arm in cfg.judging["trimmed_form_arms"] else 1
                add("judge", j, down(T * s) * forms * 2)
    for grader in list(P.graders_for(ctx, P.HUMAN)) + list(cfg.second_panel):
        for k, n in by_cfg.items():
            add(k, grader, n)
    add("probe_grade", st("probe_grade"), T * len(gens))
    n_ai = down(T * len(gens) * len(arms) * s)
    add("restyle", st("restyle"), n_ai + T + 2 * n_cal)
    add("fidelity", st("fidelity"), n_ai + T)
    add("extract", st("extract"), n_ai + T)
    add("same_idea", st("same_idea"), n_ai)
    for j in tuple(cfg.judging["panel"]) + cfg.second_panel:
        add("calibrate", j, n_cal * 2)
    per_judge = 2 * int(cfg.judging["blindtest_pairs"]) // max(1, len(cfg.judging["panel"]))
    for j in cfg.judging["panel"]:
        add("blindtest", j, per_judge)
    return c


def _pass_rate(ctx: Context) -> float:
    """Observed gate pass rate of arms C and S once all their grades are in, else the configured assumption."""
    assumed = float(ctx.cfg.raw["budget"].get("assume_gate_pass_rate", 1.0))
    first = [p for p in P.ai_proofs(ctx) if p.arm in ("C", "S")]
    expected = len(ctx.theorems) * len(ctx.cfg.generators) * len([a for a in ("C", "S") if a in ctx.cfg.arms]) * ctx.cfg.samples
    if not first or len(first) < expected:
        return assumed
    gate = P.gate(ctx)
    verdicts = [gate.get(p.key, "pending") for p in first]
    if "pending" in verdicts:
        return assumed
    return sum(v == "pass" for v in verdicts) / len(verdicts)


def plan(ctx: Context) -> Plan:
    rows = []
    done: dict[tuple[str, str], int] = {}
    for r in ctx.store.rows():
        if r.status in ("succeeded", "refused", "truncated", "failed", "submitted"):
            k = (r.meta.get("stage_cfg", r.stage), r.model)
            done[k] = done.get(k, 0) + 1
    for (stage, model), n in sorted(potential_counts(ctx).items()):
        left = max(0, n - done.get((stage, model), 0))
        sc = ctx.cfg.stage(stage)
        each = pricing.usd(ctx.cfg, model, sc.est_in, ctx.expected_out(stage, model))
        rows.append((stage, model, left, left * each))
    return Plan(rows)


# -- running ---------------------------------------------------------------

class Runner:
    def __init__(self, ctx: Context, backend: Backend, *, log: Callable[[str], None] = print,
                 sleep: Callable[[float], None] = time.sleep):
        self.ctx = ctx
        self.backend = backend
        self.log = log
        self.sleep = sleep

    def run_all(self, only: list[str] | None = None) -> None:
        self._check_date()
        self.collect_open()
        for name in PIPELINE:
            if only and name not in only:
                continue
            self.run_stage(name)

    def run_stage(self, name: str) -> None:
        stage = STAGES[name]
        specs = stage.build(self.ctx)
        for sp in specs:
            sp.meta.setdefault("stage_cfg", stage.config or name)
            worst, expected = self.ctx.costs(sp)
            self.ctx.store.upsert_pending(sp.custom_id, sp.stage, sp.model, sp.meta, sp.params, worst, expected)
        wanted = {sp.custom_id for sp in specs}
        while True:
            pending = [r for r in self.ctx.store.rows(name, "pending") if r.custom_id in wanted]
            if not pending:
                break
            self._guard_plan(name)
            chunk = self._fit_chunk(pending)
            batch_ids = [r.custom_id for r in chunk]
            payload = [(r.custom_id, r.params) for r in chunk]
            worst = sum(self._worst(r.custom_id) for r in chunk)
            expected = sum(self._expected(r.custom_id) for r in chunk)
            bid = self.backend.submit(payload)
            self.ctx.store.add_batch(bid, name, len(chunk), worst, expected)
            self.ctx.store.mark_submitted(batch_ids, bid)
            self.ctx.store.log("submit", {"batch": bid, "stage": name, "n": len(chunk), "worst": worst,
                                          "expected": expected})
            self.log(f"[{name}] sent {len(chunk)} requests in batch {bid} "
                     f"(expected ${expected:.2f}, worst case ${worst:.2f}); spent so far ${self.ctx.store.spent():.2f}")
            self._wait_and_collect(bid)
        self._expire_exhausted(name)
        if name in AFTER:
            AFTER[name](self.ctx)
        self.log(f"[{name}] done; spent so far ${self.ctx.store.spent():.2f}")

    def collect_open(self) -> None:
        """Resumes after an interruption: waits for any batch that was in flight."""
        for b in self.ctx.store.open_batches():
            self.log(f"resuming batch {b['batch_id']} ({b['stage']})")
            self._wait_and_collect(b["batch_id"])

    # -- internals ------------------------------------------------------
    def _wait_and_collect(self, bid: str) -> None:
        while not self.backend.is_ended(bid):
            self.sleep(self.ctx.cfg.poll_seconds)
        for res in self.backend.results(bid):
            self._record(res)
        self.ctx.store.close_batch(bid)

    def _record(self, res: Result) -> None:
        store, cfg = self.ctx.store, self.ctx.cfg
        row = store.get(res.custom_id)
        if row is None:
            return
        if res.kind != "succeeded":
            status = "pending" if row.attempts < cfg.max_attempts else "failed"
            store.record_result(res.custom_id, status=status, error=res.error or res.kind)
            return
        cost = pricing.usd(cfg, row.model, res.input_tokens, res.output_tokens,
                           cache_read=res.cache_read, cache_write=res.cache_write)
        common = dict(text=res.text, stop_reason=res.stop_reason, input_tokens=res.input_tokens,
                      output_tokens=res.output_tokens, thinking_tokens=res.thinking_tokens,
                      cache_read=res.cache_read, cache_write=res.cache_write, cost=cost)
        if res.stop_reason == "refusal":
            store.record_result(res.custom_id, status="refused", **common)
            return
        try:
            parsed = STAGES[row.stage].parse(res.text, res.stop_reason)
            status = "succeeded"
        except (ValueError, KeyError) as e:   # malformed JSON, usually a max_tokens cut
            parsed, status = {"error": str(e)[:200]}, "truncated" if res.stop_reason == "max_tokens" else "failed"
        store.record_result(res.custom_id, status=status, parsed=parsed, **common)

    def _expire_exhausted(self, name: str) -> None:
        for r in self.ctx.store.rows(name, "pending"):
            if r.attempts >= self.ctx.cfg.max_attempts:
                self.ctx.store.record_result(r.custom_id, status="failed", error="attempts exhausted")

    def _worst(self, cid: str) -> float:
        return float(self.ctx.store.db.execute("SELECT est_worst FROM requests WHERE custom_id=?", (cid,)).fetchone()[0])

    def _expected(self, cid: str) -> float:
        return float(self.ctx.store.db.execute("SELECT est_expected FROM requests WHERE custom_id=?", (cid,)).fetchone()[0])

    # Bedrock requests are sent one by one inside submit(), so a crash mid-chunk can lose the record of
    # what was billed; smaller chunks keep that window small.
    BEDROCK_CHUNK = 50

    def _fit_chunk(self, pending: list) -> list:
        """Largest prefix of one provider's requests whose worst case stays under that provider's hard cap."""
        cfg, store = self.ctx.cfg, self.ctx.store
        provider = cfg.provider(pending[0].model)
        models = cfg.models_of(provider)
        cap = cfg.caps(provider)[1]
        room = cap - store.spent(models) - store.in_flight(models)[0]
        limit = cfg.chunk_max_requests if provider == "anthropic" else min(cfg.chunk_max_requests, self.BEDROCK_CHUNK)
        chunk, used = [], 0.0
        for r in [r for r in pending if cfg.provider(r.model) == provider][:limit]:
            w = self._worst(r.custom_id)
            if used + w > room:
                break
            chunk.append(r)
            used += w
        if not chunk:
            raise BudgetStop(
                f"{provider} hard cap ${cap:.2f}: spent ${store.spent(models):.2f}; even one more request could pass the cap")
        return chunk

    def _guard_plan(self, name: str) -> None:
        """Each provider's bill is checked against its own plan budget (Anthropic: the Console credit)."""
        cfg, store = self.ctx.cfg, self.ctx.store
        if cfg.allow_over_plan:
            return
        p = plan(self.ctx)
        for provider in sorted({m.provider for m in cfg.models.values()}):
            models = cfg.models_of(provider)
            budget = cfg.caps(provider)[0]
            projected = store.spent(models) + store.in_flight(models)[1] + p.total_for(models)
            if projected > budget:
                worst_rows = sorted((r for r in p.rows if r[1] in models), key=lambda r: -r[3])[:5]
                detail = "; ".join(f"{s}/{m} ${v:.2f}" for s, m, _, v in worst_rows)
                raise BudgetStop(
                    f"before stage {name}: projected {provider} total ${projected:.2f} is over its plan budget "
                    f"${budget:.2f} (spent ${store.spent(models):.2f}). Largest remaining: {detail}. "
                    "See README, 'If the budget guard stops the run'.")

    def _check_date(self) -> None:
        if dt.date.today() > self.ctx.cfg.credit_expires:
            self.log(f"warning: today is after credit_expires ({self.ctx.cfg.credit_expires}); runs bill your normal balance")


def status(ctx: Context) -> str:
    cfg = ctx.cfg
    lines = []
    for provider in sorted({m.provider for m in cfg.models.values()}):
        models = cfg.models_of(provider)
        plan_, cap = cfg.caps(provider)
        lines.append(f"{provider}: spent ${ctx.store.spent(models):.2f} of plan ${plan_:.2f} (hard cap ${cap:.2f})")
    q = ctx.store.db.execute("SELECT stage, status, COUNT(*) n, COALESCE(SUM(cost),0) c FROM requests GROUP BY stage, status ORDER BY stage")
    for r in q:
        lines.append(f"  {r['stage']:<17} {r['status']:<10} {r['n']:>5}  ${r['c']:.2f}")
    for b in ctx.store.open_batches():
        lines.append(f"  open batch {b['batch_id']} ({b['stage']}, {b['n_requests']} requests)")
    p = plan(ctx)
    lines.append(f"projected remaining ${p.total:.2f}; projected total ${ctx.store.spent() + p.total:.2f}")
    for k in ("judges_ok", "second_judges_ok", "calibration_misses", "blindtest_rates", "blinding_failed"):
        v = ctx.store.kv_get(k)
        if v is not None:
            lines.append(f"  {k}: {v}")
    return "\n".join(lines)
