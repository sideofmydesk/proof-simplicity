"""JSON schemas for structured judge outputs (output_config.format)."""

from __future__ import annotations

from typing import Any


def _obj(props: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _enum(*values: str) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}


_STR = {"type": "string"}
_STRS = {"type": "array", "items": _STR}

GRADE = _obj({"verdict": _enum("correct", "minor_gap", "wrong"), "fatal_issues": _STRS, "minor_issues": _STRS})
PROBE_GRADE = _obj({
    "recognised": _enum("yes", "partly", "no"),
    "recall_same_idea": _enum("yes", "partly", "no"),
    "completion_matches": _enum("yes", "partly", "no"),
})
FIDELITY = _obj({"faithful": {"type": "boolean"}, "added": _STRS, "dropped": _STRS, "changed": _STRS,
                 "reordered": {"type": "boolean"}})
EXTRACT = _obj({
    "claims": {"type": "array", "items": _obj({
        "id": {"type": "integer"},
        "text": _STR,
        "kind": _enum("setup", "idea", "computation", "case_check"),
        "depends_on": {"type": "array", "items": {"type": "integer"}},
    })},
    "case_splits": {"type": "integer"},
    "lemmas": {"type": "integer"},
})
JUDGE = _obj({"overall": _enum("1", "2"), "idea": _enum("1", "2", "tie"), "writeup": _enum("1", "2", "tie")})
BLIND = _obj({"ai": _enum("1", "2"), "confidence": {"type": "number"}})
SAME_IDEA = _obj({"same": _enum("yes", "partly", "no"), "idea_1": _STR, "idea_2": _STR})


def fmt(schema: dict[str, Any]) -> dict[str, Any]:
    return {"type": "json_schema", "schema": schema}
