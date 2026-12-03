"""Batch backends: the real Message Batches API, and an offline fake for dry runs and tests."""

from __future__ import annotations

import json
import random
import uuid
from dataclasses import dataclass
from typing import Any, Iterator, Protocol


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
