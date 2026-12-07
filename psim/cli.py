"""Command line: python -m psim <command>. Run from the study folder."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import config as config_mod
from . import freeze as freeze_mod
from . import report as report_mod
from .backend import AnthropicBackend, Backend, BedrockBackend, FakeBackend, RoutedBackend
from .context import Context
from .runner import BudgetStop, Runner, plan, status
from .stages import PIPELINE, STAGES
from .store import Store
from .theorems import problems


def _ctx(root: Path, dry: bool) -> Context:
    cfg = config_mod.load(root)
    db = cfg.data_dir / ("dryrun.sqlite" if dry else "state.sqlite")
    return Context(cfg, Store(db), results_dir=cfg.results_dir / "dryrun" if dry else None)


def _uses_bedrock(ctx: Context) -> bool:
    used = set(ctx.cfg.generators) | set(ctx.cfg.judging["panel"]) | set(ctx.cfg.second_panel) | \
        {s.model for s in ctx.cfg.stages.values() if s.model}
    return any(ctx.cfg.provider(m) == "bedrock" for m in used)


def _aws_credentials_found() -> bool:
    """True if boto3 finds AWS credentials (profile, ~/.aws or environment). Nothing is printed or stored."""
    try:
        import boto3
    except ModuleNotFoundError:
        return False
    return boto3.Session().get_credentials() is not None


def _real_backend(ctx: Context) -> Backend:
    cfg = ctx.cfg
    by_provider: dict[str, Backend] = {"anthropic": AnthropicBackend()}
    if _uses_bedrock(ctx):
        bedrock = [m for m in cfg.models.values() if m.provider == "bedrock"]
        by_provider["bedrock"] = BedrockBackend(
            cfg.data_dir / "bedrock", regions={m.id: m.region or "us-east-1" for m in bedrock},
            structured=frozenset(m.id for m in bedrock if m.structured_output))
    return RoutedBackend(by_provider, {m.id: m.provider for m in cfg.models.values()})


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
    if _uses_bedrock(ctx):
        print("AWS credentials for Bedrock: " + ("found" if _aws_credentials_found() else "not found (needed only for `run`; README step 4b)"))
    for p in probs + ([] if ok else why):
        print("  - " + p)
    p = plan(ctx)
    for provider in sorted({m.provider for m in ctx.cfg.models.values()}):
        plan_, cap = ctx.cfg.caps(provider)
        print(f"projected {provider} cost: ${p.total_for(ctx.cfg.models_of(provider)):.2f} (plan ${plan_:.2f}, hard cap ${cap:.2f})")
    return 0 if not probs else 1


def cmd_plan(a: argparse.Namespace) -> int:
    ctx = _ctx(a.root, a.dry_run)
    p = plan(ctx)
    print(f"{'stage':<17}{'model':<8}{'requests':>9}{'expected':>11}")
    for stage, model, n, usd in p.rows:
        if n:
            print(f"{stage:<17}{model:<8}{n:>9}{usd:>10.2f}")
    for provider in sorted({m.provider for m in ctx.cfg.models.values()}):
        models = ctx.cfg.models_of(provider)
        print(f"{'total ' + provider:<34}{p.total_for(models):>10.2f}   (+ ${ctx.store.spent(models):.2f} already spent; "
              f"plan ${ctx.cfg.caps(provider)[0]:.2f})")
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
        if _uses_bedrock(ctx) and not _aws_credentials_found():
            print("refusing to run: no AWS credentials for the Bedrock judge (see README, step 4b), "
                  "or set second_panel = [] and freeze again to run without it")
            return 2
        backend: Backend = _real_backend(ctx)
    else:
        backend = FakeBackend(seed=ctx.cfg.seed)
    if a.accept_blinding_risk:
        ctx.store.kv_set("accept_blinding_risk", True)
    for status, models in (("failed", a.retry_failed), ("truncated", a.retry_truncated)):
        if not models:
            continue
        if not a.stage:
            print(f"refusing to run: --retry-{status} needs --stage")
            return 2
        n = ctx.store.reset_failed(a.stage, models, status)
        print(f"reset {n} {status} requests to pending ({', '.join(a.stage)}; {', '.join(models)})")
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


def cmd_smoke(a: argparse.Namespace) -> int:
    """One real request per second-panel model (a known-correct calibration proof to grade), to check
    credentials, model access and that the answer parses. Costs a few cents on Bedrock; nothing else."""
    import json as json_
    from . import schemas
    from .stages import parse_json

    ctx = _ctx(a.root, False)
    if not _uses_bedrock(ctx):
        print("no Bedrock model in this study")
        return 0
    if not _aws_credentials_found():
        print("no AWS credentials found (README step 4b)")
        return 2
    item = ctx.calibration[-1]
    backend = _real_backend(ctx)
    code = 0
    for j in ctx.cfg.second_panel:
        sp = ctx.spec(f"smoke-{j}", "grade", j, ctx.prompt("grade.txt", STATEMENT=item["statement"], PROOF=item["proof"]),
                      system=ctx.prompt("grader.system.txt"), schema=schemas.GRADE)
        bid = backend.submit([(sp.custom_id, sp.params)])
        for r in backend.results(bid):
            if r.kind != "succeeded":
                print(f"{j}: FAILED: {r.error}")
                code = 1
                continue
            try:
                verdict = parse_json(r.text, r.stop_reason).get("verdict")
            except ValueError:
                verdict = None
            cost = __import__("psim.pricing", fromlist=["usd"]).usd(ctx.cfg, j, r.input_tokens, r.output_tokens)
            print(f"{j}: stop={r.stop_reason} verdict={verdict!r} (expected 'correct') "
                  f"tokens in/out {r.input_tokens}/{r.output_tokens}, about ${cost:.3f}")
            if verdict is None:
                print("  the answer did not parse as JSON: " + json_.dumps(r.text[:300]))
                code = 1
    return code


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
    backend = _real_backend(ctx)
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
    p.add_argument("--retry-failed", metavar="MODEL", action="append",
                   help="resend this model's requests marked 'failed' in the --stage stages (repeatable)")
    p.add_argument("--retry-truncated", metavar="MODEL", action="append",
                   help="resend this model's requests cut off at max_tokens in the --stage stages (repeatable)")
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
    sub.add_parser("smoke", help="one paid test call per Bedrock judge (a few cents)").set_defaults(fn=cmd_smoke)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
