# Run state (overnight 6–7 Dec 2026)

Side Of My Desk™ proof-simplicity study. Live log for the overnight run; newest entries at the bottom.

## Setup

- Runner: tmux session `psim-run` (`tmux attach -t psim-run`), output appended to `run.log`.
- Env: `. .venv/bin/activate && . ~/.psim-key && export AWS_PROFILE=proof-simplicity`.
- Caps unchanged: Anthropic $120.60 plan and hard cap; Bedrock $30 plan, $40 hard cap.
- DB backup taken before any change: `data/state.sqlite.bak-20261207-pre-deviation`.

## Log

- **03:00** Start: $23.27 Anthropic, $2.78 Bedrock. Run stopped at blinding (raw 1.0, rst 1.0).
  Calibration had not run: Haiku refused all 10 calib_bloat requests, and the runner counted
  that as zero misses, so all judges "passed" without being tested.
- **03:05** Deviations 1–2 written in PREREGISTRATION.md: `restyle_strict.txt`; padding by
  Sonnet with a reworded `bloat.txt`; an untested calibration item now counts as a miss.
  Superseded rows (calib_bloat, restyle, fidelity, extract, blindtest; 704 rows) were archived
  in the DB as `superseded_*` / status `superseded`, not deleted, so their $1.76 still counts
  towards the caps. (The README's `DELETE` recipe would have dropped that spend from the guard.)
  Tests 19/19 passed. Refroze, committed 463fcb2 (local, not pushed).
- **03:10** `calib_bloat` alone: Sonnet made all 10 padded proofs ($0.08). They are 1.3–14×
  the clean length (median about 7×), longer than the "about twice" asked for, so calibration is
  an easy test. No wording about padding leaked into the texts.
- **03:12** Full `psim run` started in tmux `psim-run`.
- **03:12–03:24** Restyle (strict), fidelity and extract all redone. Then **calibrate stopped the
  run** (exit 4): `only 1 judges passed calibration (['fable']); the plan needs at least 2`.
- **03:30** Stopped there on purpose (see "Decision needed"). `psim report` written to `results/`.

## Summary (for Ian)

**Where it stands: STOPPED at calibration, by the pre-registered rule. Judging has not run.**
I did not go past it. Getting past it means relaxing `calibration_max_misses` or retuning the
padding until judges pass, and either one changes a pre-registered rule after seeing the
result. The README says: "talk it through before going on."

**What changed tonight** (Deviations 1–2 in PREREGISTRATION.md; refroze; commits 463fcb2, c518e76, local only, not pushed)
- Restyle: `restyle.txt` → `restyle_strict.txt`. Restyle, fidelity and extract redone.
- Calibration padding: Haiku → Sonnet 5.5, with a reworded `bloat.txt` (says openly it is for
  judge calibration). All 10 padded proofs were made; Haiku had refused all 10.
- Bug fixed in `psim/stages.py`: an untested calibration item now counts as a miss. Before,
  zero padded proofs meant zero misses, and every judge "passed" untested.
- The superseded first-round rows were archived in the DB (status `superseded`), not deleted,
  so their spend still counts towards the caps. Backup: `data/state.sqlite.bak-20261207-pre-deviation`.

**Calibration result** (10 items, both orders; a miss = the padded proof preferred in either order)

| Judge | Misses | Items missed | Passes (≤2)? |
|---|---|---|---|
| Fable 5.2 | 1 | calA05 | yes |
| Opus 5.5 | 4 | calA02, calA03, calA05, calA06 | **no** |
| Sonnet 5.5 | 4 | calA02, calA03, calA05, calA06 | **no** |
| Ergo 1.0 | 1 | calA05 | yes |

- Every miss is on a tier A item (the real Wikipedia proofs). The four textbook items K01–K04
  were never missed. All 80 answers parsed: no refusals, no errors.
- calA05 is a weak item. Its "clean" human proof writes out all 32 strings, and after restyling
  the padded version is only 1.16× longer (571 vs 660 words). Every judge missed it.
- Otherwise the restyled padded proofs are 1.8–5.6× longer, yet Opus and Sonnet still preferred
  them on calA02/03/06: they favour the explicit long version over the terse human one. That
  bears directly on H1/H4.

**Blinding result:** not re-measured. Blindtest comes after calibrate in the pipeline, so it
did not run with the strict restyle. First round (old restyle): raw 1.0, restyled 1.0. Because
blindtest never ran, `--accept-blinding-risk` was not used and there is no Deviation 3.

**Also worth knowing before deciding:** only 2 of 70 generator × theorem labels are `unknown`
(50 known, 18 partly known; tiers B and C are mostly "partly known" through the completion
probe). H1 is about `unknown` pairs, so it will likely end as "too few pairs" even after
judging. `report.md` shows H3 as "supported", but that is the length part only; the win-rate
part needs judging.

**Final spend:** Anthropic **$25.58** of $120.60; Bedrock **$2.90** of $40. Tonight cost $2.31
Anthropic and $0.12 Bedrock. Caps untouched.

**human_review.csv:** **14** disputed proofs await your decision (`human_review_decisions.csv`
is still empty).

**Decision needed (any of these is a new deviation plus a refreeze):**
1. Accept the stop: report calibration failure as the finding.
2. Go on with Fable as the only Claude judge (it then sees both orders; the runner supports
   that), plus Ergo. Needs the "at least 2 judges" rule relaxed.
3. Replace or drop calA05 as a defective item and re-score (Opus and Sonnet would still miss 3,
   so they would still fail).
Once decided, `python -m psim run` resumes from calibrate. Blindtest, judging and same_idea
are about $25 projected (planner: $24.81 remaining, $53.29 total).
