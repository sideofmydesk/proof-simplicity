"""Loading and validating the theorem set."""

from __future__ import annotations

import re

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REQUIRED = ("id", "tier", "label", "statement", "human_proof", "human_proof_source", "recognition_key", "central_idea")


@dataclass(frozen=True)
class Theorem:
    id: str
    tier: str
    label: str
    statement: str
    human_proof: str
    source: dict[str, Any]
    recognition_key: dict[str, Any]
    central_idea: str
    first_published: str
    disguise_of: str | None
    raw: dict[str, Any]


def load_all(root: Path, tiers: tuple[str, ...]) -> list[Theorem]:
    out: list[Theorem] = []
    for tier in tiers:
        for path in sorted((root / "theorems" / tier).glob("*.json")):
            out.append(load_one(path))
    ids = [t.id for t in out]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate theorem ids")
    return out


def load_one(path: Path) -> Theorem:
    d = json.loads(path.read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED if not d.get(k)]
    if missing:
        raise ValueError(f"{path.name}: missing {', '.join(missing)}")
    if d["id"] != path.stem:
        raise ValueError(f"{path.name}: id {d['id']!r} does not match the file name")
    if d["tier"] != path.parent.name:
        raise ValueError(f"{path.name}: tier {d['tier']!r} does not match its folder")
    return Theorem(
        id=d["id"],
        tier=d["tier"],
        label=d["label"],
        statement=d["statement"].strip(),
        human_proof=d["human_proof"].strip(),
        source=d["human_proof_source"],
        recognition_key=d["recognition_key"],
        central_idea=d["central_idea"],
        first_published=str(d.get("first_published", "")),
        disguise_of=d.get("disguise_of"),
        raw=d,
    )


def problems(theorems: list[Theorem]) -> list[str]:
    """Checks that should pass before the freeze. Returns human-readable problems."""
    found: list[str] = []
    by_id = {t.id: t for t in theorems}
    for t in theorems:
        if t.tier in ("B", "C"):
            if not str(t.raw.get("ai_involvement", "")).strip().lower().startswith("none known"):
                found.append(f"{t.id}: ai_involvement must start with 'none known'")
            if not t.first_published or t.first_published < "2026-07-01":
                found.append(f"{t.id}: first_published must be on or after 2026-07-01")
        if t.tier == "D" and t.disguise_of not in by_id:
            found.append(f"{t.id}: disguise_of must name a loaded Tier A theorem")
        if not t.source.get("verbatim", False) and t.tier != "D":
            found.append(f"{t.id}: human proof is not verbatim from its source; replace it with the source text (see README)")
        # Disguises (tier D) must not name what they disguise. Tiers A-C may use their own vocabulary.
        key = (t.raw.get("recognition_key", {}) or {}) if t.tier == "D" else {}
        giveaways = set()
        for phrase in list(key.get("names", [])) + list(key.get("people", [])):
            low = phrase.lower()
            giveaways.add(low)
            giveaways.update(w.strip("'’s,.()") for w in low.split() if len(w) > 4 and w[0].isalpha())
        giveaways -= {"theorem", "lemma", "problem", "proof", "proposition", "every", "there", "infinitely",
                      "general", "statement", "result", "elements", "subsequence", "argument"}
        stmt = t.statement.lower()
        for w in sorted(g for g in giveaways if g):
            if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", stmt):
                found.append(f"{t.id}: statement contains {w!r} from its recognition key, which may name the result")
        if len(t.human_proof.split()) > 900:
            found.append(f"{t.id}: human proof is over 900 words (plan says one page or less)")
    return found
