"""Second-panel (non-Claude) judge on Amazon Bedrock: request translation, routing and budgets. Offline."""

from __future__ import annotations

import json
from typing import Any

import pytest

from psim import proofs as P
from psim import report
from psim.backend import BedrockBackend, FakeBackend, RoutedBackend, from_converse, to_converse
from psim.runner import BudgetStop, Runner
from tests.conftest import make_runner, set_value

SCHEMA = {"type": "object", "properties": {"overall": {"type": "string", "enum": ["1", "2"]}},
          "required": ["overall"], "additionalProperties": False}
PARAMS = {"model": "us.amazon.ergo-1.0", "max_tokens": 16000, "system": "You are a judge.",
          "messages": [{"role": "user", "content": "Which proof?"}],
          "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}}}


def test_request_translation_is_valid_converse() -> None:
    botocore = pytest.importorskip("botocore")
    from botocore.stub import Stubber
    import boto3

    req = to_converse(PARAMS)
    assert req["inferenceConfig"] == {"maxTokens": 16000}
    assert req["system"] == [{"text": "You are a judge."}]
    assert json.dumps(SCHEMA) in req["messages"][0]["content"][0]["text"]
    assert "outputConfig" not in req
    assert "outputConfig" in to_converse(PARAMS, structured=True)
    # The real Converse service model accepts both shapes.
    client = boto3.client("bedrock-runtime", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")
    resp = {"output": {"message": {"role": "assistant", "content": [{"text": "{}"}]}}, "stopReason": "end_turn",
            "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2}, "metrics": {"latencyMs": 1}}
    with Stubber(client) as stub:
        for structured in (False, True):
            r = to_converse(PARAMS, structured)
            stub.add_response("converse", resp, r)
            client.converse(**r)
    assert botocore


def test_response_translation_keeps_answer_drops_reasoning() -> None:
    resp = {"output": {"message": {"content": [
        {"reasoningContent": {"reasoningText": {"text": "x" * 400}}},
        {"text": 'Here it is:\n```json\n{"overall": "2"}\n```'}]}},
        "stopReason": "end_turn", "usage": {"inputTokens": 900, "outputTokens": 300}}
    r = from_converse("jdg-x", resp, json_wanted=True)
    assert json.loads(r.text) == {"overall": "2"}
    assert (r.input_tokens, r.output_tokens, r.thinking_tokens) == (900, 300, 100)
    assert from_converse("a", {**resp, "stopReason": "max_tokens"}).stop_reason == "max_tokens"
    assert from_converse("a", {**resp, "stopReason": "content_filtered"}).stop_reason == "refusal"


class _StubClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def converse(self, **req: Any) -> dict[str, Any]:
        self.calls.append(req)
        if "boom" in req["messages"][0]["content"][0]["text"]:
            raise RuntimeError("ThrottlingException")
        return {"output": {"message": {"content": [{"text": '{"overall": "1"}'}]}}, "stopReason": "end_turn",
                "usage": {"inputTokens": 10, "outputTokens": 20}}


def test_bedrock_backend_persists_results_and_records_errors(tmp_path) -> None:
    stub = _StubClient()
    be = BedrockBackend(tmp_path, {"us.amazon.ergo-1.0": "us-east-1"}, client_factory=lambda region: stub)
    bad = {**PARAMS, "messages": [{"role": "user", "content": "boom"}]}
    bid = be.submit([("a", PARAMS), ("b", bad)])
    assert bid.startswith("bedrock_") and be.is_ended(bid)
    got = {r.custom_id: r for r in be.results(bid)}
    assert got["a"].kind == "succeeded" and json.loads(got["a"].text) == {"overall": "1"}
    assert got["b"].kind == "errored" and "Throttling" in (got["b"].error or "")
    # A new process (resume) reads the same answers from disk.
    again = BedrockBackend(tmp_path, {}, client_factory=lambda region: stub)
    assert {r.custom_id for r in again.results(bid)} == {"a", "b"}


class _FakeBedrock(FakeBackend):
    def submit(self, requests):  # type: ignore[override]
        bid = super().submit(requests)
        new = BedrockBackend.PREFIX + bid
        self.batches[new] = self.batches.pop(bid)
        return new


def _routed(ctx) -> tuple[RoutedBackend, FakeBackend, _FakeBedrock]:
    a, b = FakeBackend(seed=1), _FakeBedrock(seed=2)
    ids = {m.id: m.provider for m in ctx.cfg.models.values()}
    return RoutedBackend({"anthropic": a, "bedrock": b}, ids), a, b


def test_router_never_mixes_providers_and_ergo_goes_to_bedrock(study) -> None:
    ctx, _ = make_runner(study)
    routed, anth, bed = _routed(ctx)
    runner = Runner(ctx, routed, sleep=lambda s: None, log=lambda m: None)
    runner.run_all()
    ergo_id = ctx.cfg.model("ergo").id
    assert anth.batches and bed.batches
    assert all(p["model"] != ergo_id for reqs in anth.batches.values() for _, p in reqs)
    assert all(p["model"] == ergo_id for reqs in bed.batches.values() for _, p in reqs)
    assert all(p["max_tokens"] >= 8192 for reqs in bed.batches.values() for _, p in reqs)
    with pytest.raises(ValueError):
        routed.submit([("x", {"model": ergo_id}), ("y", {"model": ctx.cfg.model("opus").id})])


def test_second_panel_is_kept_out_of_the_gate_and_the_claude_verdicts(study) -> None:
    ctx, runner = make_runner(study)
    runner.run_all()
    res = report.write(ctx)
    assert all(c["judge"] != "ergo" for c in res.comparisons)
    assert res.second_comparisons and all(c["judge"] == "ergo" for c in res.second_comparisons)
    gate_with = P.gate(ctx)
    ctx.store.db.execute("DELETE FROM requests WHERE stage='grade' AND json_extract(meta,'$.observer')")
    assert P.gate(ctx) == gate_with
    h5 = json.loads((ctx.results_dir / "hypotheses.json").read_text())["H5"]
    assert "ergo" in h5 and "cohen_kappa_overall" in h5["ergo"] and "grading" in h5["ergo"]


def test_bedrock_has_its_own_hard_cap(study) -> None:
    set_value(study, "bedrock_plan_usd", "0.5")
    set_value(study, "bedrock_hard_cap_usd", "0.5")
    ctx, runner = make_runner(study)
    with pytest.raises(BudgetStop) as e:
        runner.run_all()
    assert "bedrock" in str(e.value)
    assert ctx.store.spent(ctx.cfg.models_of("bedrock")) <= 0.5


def test_second_panel_off(study) -> None:
    set_value(study, "second_panel", "[]")
    ctx, runner = make_runner(study)
    runner.run_all()
    assert all(r.model != "ergo" for r in ctx.store.rows())
    res = report.write(ctx)
    assert res.hypotheses["H5"]["verdict"].startswith("not run")


def test_smoke_command_offline(study, monkeypatch, capsys) -> None:
    from psim import cli

    class Stub:
        def converse(self, **req: Any) -> dict[str, Any]:
            return {"output": {"message": {"content": [{"text": '{"verdict": "correct", "fatal_issues": [], "minor_issues": []}'}]}},
                    "stopReason": "end_turn", "usage": {"inputTokens": 800, "outputTokens": 2000}}

    monkeypatch.setattr(cli, "_aws_credentials_found", lambda: True)
    monkeypatch.setattr(cli, "AnthropicBackend", lambda: FakeBackend())
    monkeypatch.setattr(cli, "BedrockBackend", lambda folder, regions, structured: BedrockBackend(
        folder, regions, structured, client_factory=lambda r: Stub()))
    assert cli.main(["--root", str(study), "smoke"]) == 0
    assert "verdict='correct'" in capsys.readouterr().out
