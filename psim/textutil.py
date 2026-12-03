"""Text helpers: tag extraction, cleaning, word counts and overlap."""

from __future__ import annotations

import re

_TAG = r"<{tag}>\s*(.*?)\s*</{tag}>"

# Phrases that give away a writer's style rather than mathematics. Stripped
# from every proof, human and AI alike, before restyling and before counting.
TELL_PATTERNS = [
    r"\bLet'?s\b",
    r"\bGreat question\b[.!]?",
    r"\bWe now verify( that)?\b",
    r"\bNote that\b",
    r"\bObserve that\b",
    r"\bIt is easy to see that\b",
    r"\bClearly,?\s",
    r"\bObviously,?\s",
    r"\bIndeed,?\s",
]
_MARKERS = re.compile(r"(?im)^\s*(\*\*|__)?\s*(proof|solution)\s*[.:]?\s*(\*\*|__)?\s*[.:]?\s*")
_END = re.compile(r"(\$\\blacksquare\$|\$\\square\$|∎|□|\bQ\.?E\.?D\.?)\s*$", re.I)
_HEADING = re.compile(r"(?m)^\s{0,3}#{1,6}\s.*$")


def extract_tag(text: str, tag: str) -> str | None:
    m = re.search(_TAG.format(tag=tag), text, re.S)
    return m.group(1).strip() if m else None


def extract_proof(text: str) -> tuple[str, bool]:
    """Returns (proof, tagged). Untagged answers fall back to the whole text."""
    body = extract_tag(text, "proof")
    if body is not None:
        return body, True
    return text.strip(), False


def clean(text: str) -> str:
    """Removes headings, Proof/QED markers and stylistic tells."""
    t = _HEADING.sub("", text)
    t = _MARKERS.sub("", t, count=1)
    t = _END.sub("", t.strip())
    for pat in TELL_PATTERNS:
        t = re.sub(pat, "", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def words(text: str) -> list[str]:
    """Whitespace words after dropping Markdown emphasis and list numbering."""
    t = re.sub(r"[*_`>#]", " ", text)
    t = re.sub(r"(?m)^\s*\d+[.)]\s+", " ", t)
    return [w for w in t.split() if any(ch.isalnum() for ch in w)]


def word_count(text: str) -> int:
    return len(words(text))


def _norm_words(text: str) -> list[str]:
    return [re.sub(r"[^\w]", "", w.lower()) for w in words(text) if re.sub(r"[^\w]", "", w)]


def longest_shared_run(a: str, b: str) -> int:
    """Length in words of the longest run of words shared word-for-word by a and b."""
    x, y = _norm_words(a), _norm_words(b)
    if not x or not y:
        return 0
    best = 0
    prev = [0] * (len(y) + 1)
    for i in range(1, len(x) + 1):
        cur = [0] * (len(y) + 1)
        xi = x[i - 1]
        for j in range(1, len(y) + 1):
            if xi == y[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def split_for_completion(proof: str, share: float) -> tuple[str, str]:
    """Splits a proof at the sentence boundary nearest `share` of its words."""
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z$\\(])", proof.strip())
    if len(sentences) < 2:
        ws = proof.split()
        k = max(1, int(len(ws) * share))
        return " ".join(ws[:k]), " ".join(ws[k:])
    total = sum(len(s.split()) for s in sentences)
    target, run, cut = total * share, 0, 1
    best_gap = float("inf")
    for i, s in enumerate(sentences[:-1], start=1):
        run += len(s.split())
        if abs(run - target) < best_gap:
            best_gap, cut = abs(run - target), i
    return " ".join(sentences[:cut]), " ".join(sentences[cut:])
