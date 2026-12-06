"""Turns finished requests into the pre-registered measures and hypothesis verdicts."""

from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass, field
from typing import Any

from . import proofs as P
from . import textutil
from .context import Context


# -- small statistics helpers (standard library only) ----------------------

def median_ci(xs: list[float], n_boot: int, rng: random.Random) -> tuple[float | None, float | None, float | None]:
    if not xs:
        return None, None, None
    med = statistics.median(xs)
    boots = sorted(statistics.median(rng.choices(xs, k=len(xs))) for _ in range(n_boot))
    return med, boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float | None, float | None, float | None]:
    if n == 0:
        return None, None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0.0, c - h), min(1.0, c + h)


def sign_test(k: int, n: int) -> float | None:
    """Two-sided exact binomial p-value for k successes out of n at p=0.5."""
    if n == 0:
        return None
    tail = sum(math.comb(n, i) for i in range(0, min(k, n - k) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


# -- per-proof measures ----------------------------------------------------

def depth(claims: list[dict[str, Any]]) -> int:
    ids = {c["id"] for c in claims}
    deps = {c["id"]: [d for d in c.get("depends_on", []) if d in ids and d != c["id"]] for c in claims}
    memo: dict[int, int] = {}

    def longest(i: int, seen: frozenset[int]) -> int:
        if i in memo:
            return memo[i]
        best = 1 + max((longest(d, seen | {i}) for d in deps[i] if d not in seen), default=0)
        memo[i] = best
        return best

    return max((longest(c["id"], frozenset()) for c in claims), default=0)


def structure(parsed: dict[str, Any] | None) -> dict[str, Any]:
    claims = (parsed or {}).get("claims", [])
    if not claims:
        return {}
    total = sum(textutil.word_count(c["text"]) for c in claims) or 1
    comp = sum(textutil.word_count(c["text"]) for c in claims if c["kind"] in ("computation", "case_check"))
    return {"claims": len(claims), "depth": depth(claims), "case_splits": parsed.get("case_splits", 0),
            "lemmas": parsed.get("lemmas", 0), "computation_share": comp / total}


@dataclass
class Results:
    proofs: list[dict[str, Any]] = field(default_factory=list)
    comparisons: list[dict[str, Any]] = field(default_factory=list)
    second_comparisons: list[dict[str, Any]] = field(default_factory=list)   # non-Claude judges, per judge
    single_votes: list[dict[str, Any]] = field(default_factory=list)
    labels: dict[tuple[str, str], str] = field(default_factory=dict)
    probe_detail: list[dict[str, Any]] = field(default_factory=list)
    gate: dict[str, str] = field(default_factory=dict)
    hypotheses: dict[str, dict[str, Any]] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)


def labels(ctx: Context) -> tuple[dict[tuple[str, str], str], list[dict[str, Any]]]:
    """Pre-registered rule: known if recognised or completion matches; partly known if any signal is
    partial or the recalled proof uses the key idea; unknown otherwise; leak overrides (tiers B, C)."""
    out, detail = {}, []
    leak_words = int(ctx.cfg.contamination["verbatim_leak_words"])
    c_texts = {(p.gen, p.thm): p.text for p in P.ai_proofs(ctx) if p.arm == "C" and p.sample == 0}
    for r in ctx.store.rows("probe_grade", "succeeded"):
        g, t = r.meta["gen"], r.meta["thm"]
        pg = r.parsed or {}
        rec, comp, recall = pg.get("recognised"), pg.get("completion_matches"), pg.get("recall_same_idea")
        if rec == "yes" or comp == "yes":
            lab = "known"
        elif "partly" in (rec, comp) or recall == "yes":
            lab = "partly known"
        else:
            lab = "unknown"
        run = textutil.longest_shared_run(c_texts.get((g, t), ""), ctx.by_id[t].human_proof)
        if ctx.by_id[t].tier in ("B", "C") and run >= leak_words:
            lab = "leak"
        out[(g, t)] = lab
        detail.append({"gen": g, "thm": t, "tier": ctx.by_id[t].tier, "recognised": rec,
                       "completion_matches": comp, "recall_same_idea": recall, "shared_run_words": run, "label": lab})
    return out, detail


def compute(ctx: Context) -> Results:
    res = Results()
    res.gate = P.gate(ctx)
    res.labels, res.probe_detail = labels(ctx)
    texts = P.restyled(ctx)
    struct = {r.meta["proof"]: structure(r.parsed) for r in ctx.store.rows("extract", "succeeded")}
    ideas = {r.meta["proof"]: (r.parsed or {}).get("same") for r in ctx.store.rows("same_idea", "succeeded")}
    rejected = P.restyle_rejected(ctx)
    human = {p.thm: p for p in P.human_proofs(ctx)}

    for p in P.ai_proofs(ctx):
        t = ctx.by_id[p.thm]
        hk = P.key("H", P.HUMAN, p.thm, 0)
        h_raw = textutil.word_count(textutil.clean(human[p.thm].text))
        row: dict[str, Any] = {
            "proof": p.key, "arm": p.arm, "gen": p.gen, "thm": p.thm, "tier": t.tier, "sample": p.sample,
            "label": res.labels.get((p.gen, p.thm), "unlabelled"), "gate": res.gate.get(p.key, "pending"),
            "truncated": p.truncated, "tagged": p.tagged, "thinking_tokens": p.thinking_tokens,
            "words_raw": textutil.word_count(textutil.clean(p.text)), "human_words_raw": h_raw,
        }
        row["ratio_raw"] = row["words_raw"] / h_raw if h_raw else None
        if p.key in texts and hk in texts:
            row["words_rst"] = textutil.word_count(texts[p.key])
            row["human_words_rst"] = textutil.word_count(texts[hk])
            row["ratio_rst"] = row["words_rst"] / row["human_words_rst"] if row["human_words_rst"] else None
        row["restyle_rejected"] = p.key in rejected
        row["human_restyle_rejected"] = hk in rejected
        for k, v in struct.get(p.key, {}).items():
            row[k] = v
        for k, v in struct.get(hk, {}).items():
            row[f"human_{k}"] = v
        row["same_idea"] = ideas.get(p.key)
        row["hidden_work"] = (p.thinking_tokens / row["words_raw"]) if row["words_raw"] else None
        res.proofs.append(row)

    # Clarity: a comparison is one AI-vs-human pair seen in both orders. With orders_per_judge = 2
    # that is (proof, judge, form); with 1 it is (proof, form), one order from each of two judges.
    # Either way a side wins only if it is chosen in both orders; otherwise the result is "split".
    # The second (non-Claude) panel is scored the same way, per judge, and kept apart from the
    # Claude panel so the pre-registered primary measures are unchanged.
    both = int(ctx.cfg.judging.get("orders_per_judge", 2)) == 2
    meta_of = {row["proof"]: row for row in res.proofs}
    votes: dict[tuple[str, str, str], dict[int, dict[str, str]]] = {}
    second: dict[tuple[str, str, str], dict[int, dict[str, str]]] = {}
    for r in ctx.store.rows("judge", "succeeded"):
        m = r.meta
        vote = {"ai_is": m["ai_is"], "judge": m["judge"], **(r.parsed or {})}
        if m.get("panel") == "second":
            second.setdefault((m["proof"], m["judge"], m["form"]), {})[m["order"]] = vote
        else:
            votes.setdefault((m["proof"], m["judge"] if both else "pair", m["form"]), {})[m["order"]] = vote
    res.comparisons = _combine(votes, meta_of)
    res.second_comparisons = _combine(second, meta_of)
    res.single_votes = _single_votes(votes, second)

    _hypotheses(ctx, res)
    _family_bias(ctx, res)
    _extras(ctx, res)
    return res


def _pick(vote: dict[str, str], q: str) -> str:
    v = vote.get(q)
    return "tie" if v == "tie" else ("ai" if v == vote["ai_is"] else "human")


def _combine(votes: dict[tuple[str, str, str], dict[int, dict[str, str]]],
             meta_of: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """A side wins a comparison only if it is picked in both orders; otherwise it is a split."""
    out_rows = []
    for (proof, judge, form), by_order in votes.items():
        if set(by_order) != {1, 2}:
            continue
        out = {"proof": proof, "judge": judge, "form": form}
        for q in ("overall", "idea", "writeup"):
            a, b = _pick(by_order[1], q), _pick(by_order[2], q)
            out[q] = a if a == b else "split"
        pr = meta_of.get(proof, {})
        out.update({k: pr.get(k) for k in ("arm", "gen", "thm", "tier", "label")})
        out_rows.append(out)
    return out_rows


def _single_votes(claude: dict, second: dict) -> list[dict[str, Any]]:
    """Each Claude judge's single-order pick next to the second panel's pick on the same pair, form and order."""
    rows = []
    for (proof, _, form), by_order in claude.items():
        for order, vote in by_order.items():
            for (p2, j2, f2), by2 in second.items():
                if p2 == proof and f2 == form and order in by2:
                    rows.append({"proof": proof, "form": form, "order": order, "claude_judge": vote["judge"],
                                 "second_judge": j2, "claude": _pick(vote, "overall"),
                                 "second": _pick(by2[order], "overall")})
    return rows


def cohen_kappa(a: list[str], b: list[str]) -> float | None:
    if not a or len(a) != len(b):
        return None
    cats = sorted(set(a) | set(b))
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return None if pe == 1 else (po - pe) / (1 - pe)


def paired_diff_ci(pairs: list[tuple[int, int]], n_boot: int, rng: random.Random) -> tuple[float | None, float | None, float | None]:
    """Mean of (second - claude) over paired 0/1 outcomes, with a 95% bootstrap interval."""
    if not pairs:
        return None, None, None
    diffs = [b - a for a, b in pairs]
    mean = sum(diffs) / len(diffs)
    boots = sorted(sum(rng.choices(diffs, k=len(diffs))) / len(diffs) for _ in range(n_boot))
    return mean, boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]


def _family_bias(ctx: Context, res: Results) -> None:
    """H5. Do Claude judges favour Claude-written proofs more than a non-Claude judge does?
    Same restyled texts, same prompt; the second panel sees both orders, like the Claude pair."""
    second_ok = ctx.store.kv_get("second_judges_ok")
    if not ctx.cfg.second_panel:
        res.hypotheses["H5"] = {"verdict": "not run (no second panel)"}
        return
    if second_ok is not None and not second_ok:
        res.hypotheses["H5"] = {"verdict": "not run (the second-panel judge failed calibration)",
                                "calibration_misses": ctx.store.kv_get("calibration_misses")}
        return
    a = ctx.cfg.analysis
    rng = random.Random(f"{ctx.cfg.seed}:H5")
    nb = int(a["bootstrap"])
    claude = {(c["proof"], c["form"]): c for c in res.comparisons}
    out: dict[str, Any] = {}
    verdicts = []
    for j in sorted({c["judge"] for c in res.second_comparisons}):
        mine = {(c["proof"], c["form"]): c for c in res.second_comparisons if c["judge"] == j}
        keys = sorted(set(mine) & set(claude))
        full = [k for k in keys if k[1] == "full"]
        pairs = [(int(claude[k]["overall"] == "human"), int(mine[k]["overall"] == "human")) for k in full]
        diff = paired_diff_ci(pairs, nb, rng)
        kappa = cohen_kappa([claude[k]["overall"] for k in full], [mine[k]["overall"] for k in full])
        claude_rate = wilson(sum(p[0] for p in pairs), len(pairs))
        second_rate = wilson(sum(p[1] for p in pairs), len(pairs))
        flagged = (diff[0] is not None and diff[1] is not None and diff[0] > float(a.get("family_bias_gap", 0.10))
                   and diff[1] > 0)
        # Robustness: H1's win-rate test on the same unseen arm C pairs, judged by this panel.
        unseen = [k for k in full if mine[k]["arm"] == "C" and mine[k]["label"] == "unknown"]
        h1_second = wilson(sum(mine[k]["overall"] == "human" for k in unseen), len(unseen))
        all_second = wilson(sum(p[1] for p in pairs), len(pairs))
        out[j] = {"n_comparisons": len(pairs), "claude_human_win_rate": claude_rate,
                  "h4_win_test_holds": all_second[0] is not None and all_second[0] > a["h1_human_win_rate"],
                  f"{j}_human_win_rate": second_rate, "difference": diff, "cohen_kappa_overall": kappa,
                  "h1_human_win_rate_unseen": h1_second,
                  "h1_win_test_holds": h1_second[0] is not None and h1_second[0] > a["h1_human_win_rate"],
                  "family_bias_flag": flagged}
        verdicts.append(flagged)
        # Per Claude judge, single order, against this judge on the same pair, form and order.
        per = {}
        for v in res.single_votes:
            if v["second_judge"] != j or v["form"] != "full":
                continue
            d = per.setdefault(v["claude_judge"], [0, 0, 0])
            d[0] += 1
            d[1] += v["claude"] == "human"
            d[2] += v["second"] == "human"
        out[j]["per_claude_judge"] = {cj: {"n": n, "claude_picks_human": k1 / n, f"{j}_picks_human": k2 / n}
                                      for cj, (n, k1, k2) in sorted(per.items()) if n}
        # Correctness: observer grades against the gate.
        out[j]["grading"] = _grading_agreement(ctx, res, j)
    n = min((d["n_comparisons"] for d in out.values()), default=0)
    out["verdict"] = _verdict(any(verdicts), n, n) if n else "no data"
    if out["verdict"] == "supported":
        out["verdict"] = "supported (family bias flagged: report H1 and H4 under both panels)"
    res.hypotheses["H5"] = out


def _grading_agreement(ctx: Context, res: Results, judge: str) -> dict[str, Any]:
    obs = {r.meta["proof"]: (r.parsed or {}).get("verdict") for r in ctx.store.rows("grade", "succeeded")
           if r.meta.get("observer") and r.meta["grader"] == judge}
    keys = [k for k, g in res.gate.items() if g in ("pass", "fail") and k in obs]
    gate = [res.gate[k] for k in keys]
    theirs = ["pass" if obs[k] in ("correct", "minor_gap") else "fail" for k in keys]
    human = [k for k in obs if k.startswith("H-")]
    return {"n": len(keys), "agreement": (sum(x == y for x, y in zip(gate, theirs)) / len(keys)) if keys else None,
            "cohen_kappa": cohen_kappa(gate, theirs),
            "human_proofs_passed": f"{sum(obs[k] in ('correct', 'minor_gap') for k in human)} of {len(human)}"}


def _rate(comps: list[dict[str, Any]], q: str = "overall") -> tuple[int, int]:
    return sum(c[q] == "human" for c in comps), len(comps)


def _hypotheses(ctx: Context, res: Results) -> None:
    a = ctx.cfg.analysis
    rng = random.Random(ctx.cfg.seed)
    nb = int(a["bootstrap"])
    passed = [p for p in res.proofs if p["gate"] == "pass" and p.get("ratio_rst") is not None]
    full = [c for c in res.comparisons if c["form"] == "full"]

    def stratum(arm: str, labels_: tuple[str, ...]) -> tuple[list[float], list[dict]]:
        ratios = [p["ratio_rst"] for p in passed if p["arm"] == arm and p["label"] in labels_]
        comps = [c for c in full if c["arm"] == arm and c["label"] in labels_]
        return ratios, comps

    # H1 on unseen pairs, arm C.
    r_u, c_u = stratum("C", ("unknown",))
    med = median_ci(r_u, nb, rng)
    k, n = _rate(c_u)
    win = wilson(k, n)
    holds = med[0] is not None and win[0] is not None and med[0] > a["h1_median_ratio"] and win[0] > a["h1_human_win_rate"]
    res.hypotheses["H1"] = {"n_proofs": len(r_u), "median_ratio": med, "n_comparisons": n, "human_win_rate": win,
                            "verdict": _verdict(holds, len(r_u), n)}

    # H2: gap larger on unknown than known (arm C); and Tier D vs Tier A.
    r_k, c_k = stratum("C", ("known",))
    mk, mu = median_ci(r_k, nb, rng), med
    wk, wu = wilson(*_rate(c_k)), win
    h2 = all(x is not None for x in (mk[0], mu[0], wk[0], wu[0])) and mu[0] > mk[0] and wu[0] > wk[0]
    tier_a = [p["ratio_rst"] for p in passed if p["arm"] == "C" and p["tier"] == "A"]
    tier_d = [p["ratio_rst"] for p in passed if p["arm"] == "C" and p["tier"] == "D"]
    res.hypotheses["H2"] = {"known_median_ratio": mk, "unknown_median_ratio": mu, "known_human_win_rate": wk,
                            "unknown_human_win_rate": wu, "tierA_median_ratio": median_ci(tier_a, nb, rng),
                            "tierD_median_ratio": median_ci(tier_d, nb, rng),
                            "verdict": _verdict(h2, min(len(r_k), len(r_u)), min(len(c_k), len(c_u)))}

    # H3: paired, S vs C and V vs C on the same (gen, thm, sample).
    by = {(p["gen"], p["thm"], p["sample"], p["arm"]): p["ratio_rst"] for p in passed}
    h3 = {}
    for arm in ("S", "V"):
        pairs = [(by[(g, t, s, "C")], v) for (g, t, s, ar), v in by.items() if ar == arm and (g, t, s, "C") in by]
        shorter = sum(v < c for c, v in pairs)
        ties = sum(v == c for c, v in pairs)
        n_eff = len(pairs) - ties
        comps_c = [c for c in full if c["arm"] == "C"]
        comps_x = [c for c in full if c["arm"] == arm]
        h3[arm] = {"pairs": len(pairs), "shorter_than_C": shorter, "sign_test_p": sign_test(shorter, n_eff),
                   "median_ratio": median_ci([v for _, v in pairs], nb, rng),
                   "human_win_rate_C": wilson(*_rate(comps_c)), f"human_win_rate_{arm}": wilson(*_rate(comps_x))}
    ok3 = any(h3[a_]["pairs"] and h3[a_]["shorter_than_C"] > h3[a_]["pairs"] / 2 and
              (h3[a_]["sign_test_p"] or 1) < 0.05 for a_ in h3)
    h3["verdict"] = _verdict(ok3, max(h3[a_]["pairs"] for a_ in ("S", "V")), 1)
    res.hypotheses["H3"] = h3

    # H4: human preferred across all correct pairs, and AI proofs identifiable before restyling.
    k4, n4 = _rate(full)
    rates = ctx.store.kv_get("blindtest_rates") or {}
    raw = rates.get("raw")
    ok4 = n4 > 0 and k4 / n4 > a["h1_human_win_rate"] and raw is not None and raw > ctx.cfg.judging["blindtest_max_rate"]
    res.hypotheses["H4"] = {"human_win_rate_all": wilson(k4, n4), "n_comparisons": n4,
                            "ai_identified_raw": raw, "ai_identified_restyled": rates.get("rst"),
                            "verdict": _verdict(ok4, n4, n4)}


def _verdict(holds: bool, n1: int, n2: int) -> str:
    if n1 == 0 or n2 == 0:
        return "no data"
    return "supported" if holds else "not supported"


def _extras(ctx: Context, res: Results) -> None:
    # Judge agreement: same outcome from both judges on the same (proof, form).
    by: dict[tuple[str, str], list[str]] = {}
    for c in res.comparisons:
        by.setdefault((c["proof"], c["form"]), []).append(c["overall"])
    both = [v for v in by.values() if len(v) >= 2]
    split = (sum(c["overall"] == "split" for c in res.comparisons) / len(res.comparisons)
             if res.comparisons else None)
    if int(ctx.cfg.judging.get("orders_per_judge", 2)) == 1:
        # Each comparison is one judge per order, so agreement between judges is the non-split share
        # (judge and order effects are confounded here; calibrate measures each judge's order bias).
        res.extra["judge_agreement"] = None if split is None else 1 - split
        res.extra["order_split_rate"] = "same as 1 - judge_agreement (one order per judge)"
    else:
        res.extra["judge_agreement"] = (sum(v[0] == v[1] for v in both) / len(both)) if both else None
        res.extra["order_split_rate"] = split
    # Grader sanity: human proofs should pass.
    hum = [v for k, v in res.gate.items() if k.startswith("H-")]
    res.extra["human_proofs_passing_gate"] = f"{sum(v == 'pass' for v in hum)} of {len(hum)}"
    res.extra["disputed"] = sorted(k for k, v in res.gate.items() if v == "disputed")
    res.extra["calibration_misses"] = ctx.store.kv_get("calibration_misses")
    res.extra["judges_ok"] = ctx.store.kv_get("judges_ok")
    res.extra["second_judges_ok"] = ctx.store.kv_get("second_judges_ok")
    rej = P.restyle_rejected(ctx)
    res.extra["restyle_rejected_ai"] = sum(1 for k in rej if not k.startswith("H-"))
    res.extra["restyle_rejected_human"] = sum(1 for k in rej if k.startswith("H-"))
    res.extra["spent_usd"] = ctx.store.spent()
    for provider in sorted({m.provider for m in ctx.cfg.models.values()}):
        res.extra[f"spent_usd_{provider}"] = ctx.store.spent(ctx.cfg.models_of(provider))
    res.extra["refused"] = len(ctx.store.rows(status="refused"))
    res.extra["failed"] = len(ctx.store.rows(status="failed"))
