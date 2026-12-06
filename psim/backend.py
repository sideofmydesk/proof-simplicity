"""Batch backends: Anthropic's Message Batches API, Amazon Bedrock (Converse), a router between
them, and an offline fake for dry runs and tests.

Every request is stored in the Anthropic Messages shape. The Bedrock backend translates it.
"""

from __future__ import annotations

import json
import random
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Protocol


@dataclass
class Result:
    custom_id: str
    kind: str                     # succeeded | errored | canceled | expired
    text: str = ""
    stop_reason: str | None = None
    error: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0


class Backend(Protocol):
    def submit(self, requests: list[tuple[str, dict[str, Any]]]) -> str: ...
    def is_ended(self, batch_id: str) -> bool: ...
    def results(self, batch_id: str) -> Iterator[Result]: ...
    def cancel(self, batch_id: str) -> None: ...


class AnthropicBackend:
    """Uses ANTHROPIC_API_KEY from the environment. The key is never read or logged here."""

    def __init__(self) -> None:
        import anthropic  # imported lazily so dry runs work without the package

        self._client = anthropic.Anthropic()

    def submit(self, requests: list[tuple[str, dict[str, Any]]]) -> str:
        batch = self._client.messages.batches.create(
            requests=[{"custom_id": cid, "params": params} for cid, params in requests]
        )
        return batch.id

    def is_ended(self, batch_id: str) -> bool:
        return self._client.messages.batches.retrieve(batch_id).processing_status == "ended"

    def results(self, batch_id: str) -> Iterator[Result]:
        for item in self._client.messages.batches.results(batch_id):
            r = item.result
            if r.type == "succeeded":
                msg = r.message
                text = "".join(b.text for b in msg.content if b.type == "text")
                u = msg.usage
                details = getattr(u, "output_tokens_details", None)
                yield Result(
                    custom_id=item.custom_id, kind="succeeded", text=text, stop_reason=msg.stop_reason,
                    input_tokens=u.input_tokens or 0, output_tokens=u.output_tokens or 0,
                    thinking_tokens=(getattr(details, "thinking_tokens", 0) or 0) if details else 0,
                    cache_read=u.cache_read_input_tokens or 0, cache_write=u.cache_creation_input_tokens or 0,
                )
            elif r.type == "errored":
                yield Result(custom_id=item.custom_id, kind="errored", error=f"{r.error.type}: {getattr(r.error, 'error', r.error)}")
            else:
                yield Result(custom_id=item.custom_id, kind=r.type)

    def cancel(self, batch_id: str) -> None:
        self._client.messages.batches.cancel(batch_id)


class BedrockBackend:
    """Amazon Bedrock through the Converse API, one call per request (a few at a time).

    Bedrock has no batch endpoint that fits here (its batch jobs need S3 buckets and a service
    role), and the second-panel judge is cheap, so requests are sent one by one when a "batch"
    is submitted. Each answer is written to data/bedrock/<batch>.jsonl as it arrives, so a run
    that is interrupted can collect what finished. Credentials come from the standard AWS chain
    (AWS_PROFILE, ~/.aws, or environment variables); nothing here reads or logs them.
    """

    PREFIX = "bedrock_"

    def __init__(self, folder: Path, regions: dict[str, str], structured: frozenset[str] = frozenset(),
                 workers: int = 4, client_factory: Callable[[str], Any] | None = None) -> None:
        self.folder = folder
        self.folder.mkdir(parents=True, exist_ok=True)
        self.regions = regions            # model id -> region
        self.structured = structured      # model ids that take outputConfig.textFormat
        self.workers = workers
        self._factory = client_factory or _boto_client
        self._clients: dict[str, Any] = {}

    def submit(self, requests: list[tuple[str, dict[str, Any]]]) -> str:
        bid = self.PREFIX + uuid.uuid4().hex[:16]
        path = self.folder / f"{bid}.jsonl"
        with path.open("w", encoding="utf-8") as f, ThreadPoolExecutor(self.workers) as pool:
            for res in pool.map(lambda r: self._call(*r), requests):
                f.write(json.dumps(asdict(res)) + "\n")
                f.flush()
        (self.folder / f"{bid}.done").touch()
        return bid

    def is_ended(self, batch_id: str) -> bool:
        # A batch interrupted mid-way has no .done file: collect what it has, the rest is resent.
        return (self.folder / f"{batch_id}.jsonl").exists()

    def results(self, batch_id: str) -> Iterator[Result]:
        path = self.folder / f"{batch_id}.jsonl"
        if not path.exists():
            return
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                yield Result(**json.loads(line))

    def cancel(self, batch_id: str) -> None:
        """Nothing runs in the background, so there is nothing to cancel."""

    # -- one request ----------------------------------------------------
    def _client(self, region: str) -> Any:
        if region not in self._clients:
            self._clients[region] = self._factory(region)
        return self._clients[region]

    def _call(self, custom_id: str, params: dict[str, Any]) -> Result:
        model_id = params["model"]
        try:
            resp = self._client(self.regions[model_id]).converse(**to_converse(params, model_id in self.structured))
        except Exception as e:  # noqa: BLE001 - every failure is recorded and retried by the runner
            return Result(custom_id=custom_id, kind="errored", error=f"{type(e).__name__}: {str(e)[:300]}")
        return from_converse(custom_id, resp, json_wanted=bool((params.get("output_config") or {}).get("format")))


def _boto_client(region: str) -> Any:
    import boto3  # imported lazily so the Anthropic-only and dry runs work without it
    from botocore.config import Config as BotoConfig

    return boto3.client("bedrock-runtime", region_name=region,
                        config=BotoConfig(read_timeout=900, retries={"max_attempts": 8, "mode": "adaptive"}))


JSON_INSTRUCTION = ("\n\nAnswer with one JSON object and nothing else (no code fence, no comments). "
                    "It must match this JSON Schema:\n")


def to_converse(params: dict[str, Any], structured: bool = False) -> dict[str, Any]:
    """Anthropic Messages request -> Bedrock Converse request. The JSON schema always goes into the
    prompt; with structured = True it is also sent as outputConfig.textFormat."""
    fmt = (params.get("output_config") or {}).get("format")
    messages = []
    for i, m in enumerate(params["messages"]):
        text = m["content"]
        if fmt and i == len(params["messages"]) - 1:
            text += JSON_INSTRUCTION + json.dumps(fmt["schema"])
        messages.append({"role": m["role"], "content": [{"text": text}]})
    req: dict[str, Any] = {"modelId": params["model"], "messages": messages,
                           "inferenceConfig": {"maxTokens": int(params["max_tokens"])}}
    if params.get("system"):
        req["system"] = [{"text": params["system"]}]
    if fmt and structured:
        req["outputConfig"] = {"textFormat": {"type": "json_schema", "structure": {
            "jsonSchema": {"schema": json.dumps(fmt["schema"]), "name": "answer"}}}}
    return req


_STOP = {"end_turn": "end_turn", "stop_sequence": "end_turn", "max_tokens": "max_tokens",
         "model_context_window_exceeded": "max_tokens", "guardrail_intervened": "refusal",
         "content_filtered": "refusal"}


def from_converse(custom_id: str, resp: dict[str, Any], json_wanted: bool = False) -> Result:
    blocks = resp.get("output", {}).get("message", {}).get("content", [])
    text = "".join(b["text"] for b in blocks if "text" in b)
    reasoning = "".join(((b.get("reasoningContent") or {}).get("reasoningText") or {}).get("text", "")
                        for b in blocks)
    usage = resp.get("usage", {})
    out_tokens = int(usage.get("outputTokens", 0))
    if json_wanted:
        text = extract_json(text)
    return Result(
        custom_id=custom_id, kind="succeeded", text=text,
        stop_reason=_STOP.get(resp.get("stopReason", ""), resp.get("stopReason")),
        input_tokens=int(usage.get("inputTokens", 0)), output_tokens=out_tokens,
        # Bedrock reports no separate count; estimate the reasoning share from its length.
        thinking_tokens=min(out_tokens, len(reasoning) // 4),
        cache_read=int(usage.get("cacheReadInputTokens", 0) or 0),
        cache_write=int(usage.get("cacheWriteInputTokens", 0) or 0),
    )


def extract_json(text: str) -> str:
    """The outermost JSON object in a reply that may carry a code fence or a sentence around it."""
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if 0 <= start < end else text


class RoutedBackend:
    """Sends each batch to the backend of its models' provider. A batch never mixes providers."""

    def __init__(self, by_provider: dict[str, Backend], provider_of_model_id: dict[str, str]) -> None:
        self.by_provider = by_provider
        self.provider_of = provider_of_model_id

    def submit(self, requests: list[tuple[str, dict[str, Any]]]) -> str:
        providers = {self.provider_of[p["model"]] for _, p in requests}
        if len(providers) != 1:
            raise ValueError(f"a batch must use one provider, got {sorted(providers)}")
        return self.by_provider[providers.pop()].submit(requests)

    def _for(self, batch_id: str) -> Backend:
        if batch_id.startswith(BedrockBackend.PREFIX) and "bedrock" in self.by_provider:
            return self.by_provider["bedrock"]
        return self.by_provider["anthropic"]

    def is_ended(self, batch_id: str) -> bool:
        return self._for(batch_id).is_ended(batch_id)

    def results(self, batch_id: str) -> Iterator[Result]:
        return self._for(batch_id).results(batch_id)

    def cancel(self, batch_id: str) -> None:
        self._for(batch_id).cancel(batch_id)


class FakeBackend:
    """Offline stand-in. Produces well-formed answers (schema-valid JSON, tagged proofs)
    so the whole pipeline can be exercised for free. Answers carry no meaning."""

    def __init__(self, seed: int = 0, fail_rate: float = 0.0, usage_scale: int = 1) -> None:
        self.rng = random.Random(seed)
        self.fail_rate = fail_rate
        self.usage_scale = usage_scale  # tests raise this to trip the budget guard
        self.batches: dict[str, list[tuple[str, dict[str, Any]]]] = {}

    def submit(self, requests: list[tuple[str, dict[str, Any]]]) -> str:
        bid = "fakebatch_" + uuid.uuid4().hex[:16]
        self.batches[bid] = list(requests)
        return bid

    def is_ended(self, batch_id: str) -> bool:
        return True

    def cancel(self, batch_id: str) -> None:
        self.batches.pop(batch_id, None)

    def results(self, batch_id: str) -> Iterator[Result]:
        for cid, params in self.batches.get(batch_id, []):
            if self.rng.random() < self.fail_rate:
                yield Result(custom_id=cid, kind="errored", error="api_error: fake")
                continue
            fmt = (params.get("output_config") or {}).get("format")
            if fmt:
                answer = self._from_schema(fmt["schema"])
                if cid.startswith("cal-") and isinstance(answer, dict):
                    # Play a well-calibrated judge on known-answer items (the clean proof is shown
                    # first in order 1) so a dry run gets past calibration. Answers stay meaningless.
                    answer["overall"] = cid.rsplit("-", 1)[1]
                text = json.dumps(answer)
            else:
                n = self.rng.randint(60, 400)
                body = " ".join(self.rng.choice(["so", "hence", "$x$", "claim", "because", "then", "$a_i<a_j$"]) for _ in range(n))
                text = f"<recognition>not recognised</recognition>\n<proof>{body}.</proof>\n<continuation>{body}.</continuation>"
            mt = int(params["max_tokens"])
            out = min(mt, self.rng.randint(mt // 16, mt // 4) * self.usage_scale)  # about the planning estimates; never past max_tokens, like the API
            yield Result(
                custom_id=cid, kind="succeeded", text=text, stop_reason="end_turn",
                input_tokens=sum(len(m["content"]) for m in params["messages"]) // 3,
                output_tokens=out, thinking_tokens=int(out * 0.8),
            )

    def _from_schema(self, s: dict[str, Any]) -> Any:
        t = s.get("type")
        if "enum" in s:
            return self.rng.choice(s["enum"])
        if t == "object":
            return {k: self._from_schema(v) for k, v in s.get("properties", {}).items()}
        if t == "array":
            return [self._from_schema(s["items"]) for _ in range(self.rng.randint(1, 4))]
        if t == "integer":
            return self.rng.randint(0, 3)
        if t == "number":
            return round(self.rng.uniform(0.5, 1.0), 2)
        if t == "boolean":
            return self.rng.random() < 0.8
        return "text"
