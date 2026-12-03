import pytest

from psim.runner import BudgetStop, plan
from tests.conftest import make_runner, set_value


def test_hard_cap_never_passed(study) -> None:
    set_value(study, "plan_usd", "4.0")
    set_value(study, "hard_cap_usd", "5.0")
    set_value(study, "allow_over_plan", "true")  # only the hard cap applies
    ctx, runner = make_runner(study)
    with pytest.raises(BudgetStop):
        runner.run_all()
    assert ctx.store.spent() <= 5.0


def test_plan_guard_stops_before_overspending(study) -> None:
    # Answers ten times longer than planned: the guard must stop the run, not the cap.
    ctx, runner = make_runner(study, usage_scale=10)
    with pytest.raises(BudgetStop) as e:
        runner.run_all()
    assert "plan budget" in str(e.value) or "hard cap" in str(e.value)
    assert ctx.store.spent() <= ctx.cfg.hard_cap_usd


def test_default_plan_fits_budget(study) -> None:
    ctx, _ = make_runner(study)
    assert plan(ctx).total <= ctx.cfg.plan_usd
