"""Command line: python -m psim <command>. Run from the study folder."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import config as config_mod
from . import freeze as freeze_mod
from . import report as report_mod
from .backend import AnthropicBackend, FakeBackend
from .context import Context
from .runner import BudgetStop, Runner, plan, status
from .stages import PIPELINE, STAGES
from .store import Store
from .theorems import problems


def _ctx(root: Path, dry: bool) -> Context:
    cfg = config_mod.load(root)
    db = cfg.data_dir / ("dryrun.sqlite" if dry else "state.sqlite")
    return Context(cfg, Store(db), results_dir=cfg.results_dir / "dryrun" if dry else None)


def cmd_check(a: argparse.Namespace) -> int:
    ctx = _ctx(a.root, False)
    print(f"theorems: {len(ctx.theorems)} ({', '.join(t.id for t in ctx.theorems)})")
    print(f"calibration items: {len(ctx.calibration)}")
    probs = problems(ctx.theorems)
    if len(ctx.calibration) < 10:
        probs.append(f"need 10 calibration items, have {len(ctx.calibration)}")
    for tier in ctx.cfg.tiers:
        n = sum(t.tier == tier for t in ctx.theorems)
        if n != 6:
            probs.append(f"tier {tier} has {n} theorems; the plan has 6")
    ok, why = freeze_mod.check(ctx.cfg.root)
    print("frozen: yes" if ok else "frozen: no")
    print("API key in environment: " + ("yes" if os.environ.get("ANTHROPIC_API_KEY") else "no (needed only for `run`)"))
    for p in probs + ([] if ok else why):
        print("  - " + p)
    p = plan(ctx)
    print(f"projected cost at batch prices: ${p.total:.2f} (plan ${ctx.cfg.plan_usd:.2f}, hard cap ${ctx.cfg.hard_cap_usd:.2f})")
    return 0 if not probs else 1


def cmd_plan(a: argparse.Namespace) -> int:
    ctx = _ctx(a.root, a.dry_run)
    p = plan(ctx)
    print(f"{'stage':<17}{'model':<8}{'requests':>9}{'expected':>11}")
    for stage, model, n, usd in p.rows:
        if n:
            print(f"{stage:<17}{model:<8}{n:>9}{usd:>10.2f}")
    print(f"{'total':<34}{p.total:>10.2f}   (+ ${ctx.store.spent():.2f} already spent)")
    return 0


def cmd_freeze(a: argparse.Namespace) -> int:
    ctx = _ctx(a.root, False)
    probs = problems(ctx.theorems)
    if probs and not a.force:
        print("not freezing; fix these first (or pass --force to freeze anyway and record why):")
        for p in probs:
            print("  - " + p)
        return 1
    print("frozen: sha256 " + freeze_mod.freeze(ctx.cfg.root))
    print("Next: publish PREREGISTRATION.md, FREEZE.json and this folder (Zenodo), then `psim run`.")
    return 0


def cmd_run(a: argparse.Namespace) -> int:
    ctx = _ctx(a.root, a.dry_run)
    if not a.dry_run:
        ok, why = freeze_mod.check(ctx.cfg.root)
        if not ok:
            print("refusing to run: the study is not frozen or changed since the freeze")
            for w in why[:20]:
                print("  - " + w)
            return 2
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("refusing to run: ANTHROPIC_API_KEY is not set (see README, step 4)")
            return 2
        backend = AnthropicBackend()
    else:
        backend = FakeBackend(seed=ctx.cfg.seed)
    if a.accept_blinding_risk:
        ctx.store.kv_set("accept_blinding_risk", True)
    runner = Runner(ctx, backend, sleep=(lambda s: None) if a.dry_run else __import__("time").sleep)
    try:
        if a.stage:
            for s in a.stage:
                runner.collect_open()
                runner.run_stage(s)
        else:
            runner.run_all()
    except BudgetStop as e:
        print(f"STOPPED by the budget guard: {e}")
        return 3
    except RuntimeError as e:
        print(f"STOPPED: {e}")
        return 4
    print(status(ctx))
    if a.dry_run:
        report_mod.write(ctx)
        print(f"dry-run report: {ctx.results_dir / 'report.md'} (fake answers, no meaning)")
    return 0


def cmd_status(a: argparse.Namespace) -> int:
    print(status(_ctx(a.root, a.dry_run)))
    return 0


def cmd_report(a: argparse.Namespace) -> int:
    ctx = _ctx(a.root, a.dry_run)
    report_mod.write(ctx)
    print(f"wrote {ctx.results_dir}/report.md, proofs.csv, comparisons.csv, labels.csv, human_review.csv")
    return 0


def cmd_reading(a: argparse.Namespace) -> int:
    folder = report_mod.export_reading(_ctx(a.root, a.dry_run), a.n)
    print(f"wrote {folder}/pairs.md and responses.csv; the key is in {folder}/sealed/key.json")
    return 0


def cmd_cancel(a: argparse.Namespace) -> int:
    ctx = _ctx(a.root, False)
    backend = AnthropicBackend()
    for b in ctx.store.open_batches():
        backend.cancel(b["batch_id"])
        print(f"cancel requested: {b['batch_id']} ({b['stage']}); run `psim run` later to collect what finished")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="psim", description="Proof Simplicity Study runner")
    ap.add_argument("--root", type=Path, default=Path("."), help="study folder (default: current folder)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="validate theorems, freeze and projected cost").set_defaults(fn=cmd_check)
    p = sub.add_parser("plan", help="projected cost per stage and model")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_plan)
    p = sub.add_parser("freeze", help="hash the pre-registered study")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_freeze)
    p = sub.add_parser("run", help="run the pipeline (or named stages)")
    p.add_argument("--stage", action="append", choices=sorted(STAGES), help="run only this stage (repeatable)")
    p.add_argument("--dry-run", action="store_true", help="offline fake answers, no API calls, no cost")
    p.add_argument("--accept-blinding-risk", action="store_true", help="judge even if the blinding test failed")
    p.set_defaults(fn=cmd_run)
    for name, fn, help_ in (("status", cmd_status, "spend and progress"), ("report", cmd_report, "write results/")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("--dry-run", action="store_true")
        p.set_defaults(fn=fn)
    p = sub.add_parser("export-reading", help="blind pairs for a human reader")
    p.add_argument("--n", type=int)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_reading)
    sub.add_parser("cancel", help="cancel batches in flight").set_defaults(fn=cmd_cancel)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
