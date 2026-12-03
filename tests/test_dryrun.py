import json

from psim import freeze, report
from tests.conftest import make_runner, set_value


def test_full_dry_run_and_resume(study) -> None:
    ctx, runner = make_runner(study)
    runner.run_all()
    n = len(ctx.store.rows())
    assert n > 0 and not ctx.store.open_batches()
    assert all(r.status == "succeeded" for r in ctx.store.rows())
    report.write(ctx)
    hyp = json.loads((ctx.results_dir / "hypotheses.json").read_text())
    assert set(hyp) >= {"H1", "H2", "H3", "H4"}
    # A second run finds nothing left to do and spends nothing more.
    spent = ctx.store.spent()
    ctx2, runner2 = make_runner(study)
    runner2.run_all()
    assert len(ctx2.store.rows()) == n and ctx2.store.spent() == spent


def test_failed_requests_are_retried(study) -> None:
    ctx, runner = make_runner(study, fail_rate=0.2)
    runner.run_stage("generate")
    rows = ctx.store.rows("generate")
    assert sum(r.status == "succeeded" for r in rows) >= 0.95 * len(rows)


def test_reading_export_is_blind(study) -> None:
    ctx, runner = make_runner(study)
    runner.run_all()
    folder = report.export_reading(ctx, 5)
    pairs = (folder / "pairs.md").read_text()
    assert "fable" not in pairs and "opus" not in pairs and "sonnet" not in pairs
    assert (folder / "sealed" / "key.json").exists()


def test_freeze_detects_changes(study) -> None:
    freeze.freeze(study)
    assert freeze.check(study)[0]
    set_value(study, "seed", "1")
    ok, why = freeze.check(study)
    assert not ok and any("config.toml" in w for w in why)
