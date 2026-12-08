# Run state (overnight 6–7 Dec 2026)

Side Of My Desk™ proof-simplicity study. Live log for the overnight run; newest entries at the bottom.
Commit IDs in this file predate the 8 Dec 2026 history rewrite; COMMIT-MAP.md gives each one's new ID.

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

## Calibration order split

Read-only check of the 80 live `calibrate` rows (all `succeeded`). Order 1 shows the clean proof
first (correct answer "1"); order 2 shows the padded proof first (correct answer "2").
K01–K04, calA01 and calA04: all four judges were correct in both orders (not shown).

| Judge | Item | Order 1 overall | Order 2 overall | Missed in |
|---|---|---|---|---|
| Fable | calA05 | 2 ✗ | 1 ✗ | both orders |
| Opus | calA02 | 1 ✓ | 1 ✗ | order 2 only |
| Opus | calA03 | 2 ✗ | 1 ✗ | both orders |
| Opus | calA05 | 2 ✗ | 1 ✗ | both orders |
| Opus | calA06 | 1 ✓ | 1 ✗ | order 2 only |
| Sonnet | calA02 | 2 ✗ | 1 ✗ | both orders |
| Sonnet | calA03 | 2 ✗ | 1 ✗ | both orders |
| Sonnet | calA05 | 2 ✗ | 1 ✗ | both orders |
| Sonnet | calA06 | 2 ✗ | 1 ✗ | both orders |
| Ergo | calA05 | 2 ✗ | 1 ✗ | both orders |

**Position bias (share of "1" in 20 overall answers):** Fable 10/20, Opus 12/20, Sonnet 10/20,
Ergo 10/20. The two extra "1"s for Opus are exactly its two one-order misses.

**Idea / write-up on missed items** (the number shown, then which proof it points to):
- idea: "tie" on every missed item, for every judge, in both orders.
- write-up:
  - Fable calA05: padded / padded
  - Opus calA02: clean / padded
  - Opus calA03: padded / clean
  - Opus calA05: padded / padded
  - Opus calA06: clean / clean
  - Sonnet calA02: clean / padded
  - Sonnet calA03: padded / clean
  - Sonnet calA05: padded / clean
  - Sonnet calA06: clean / clean
  - Ergo calA05: padded / padded

  For several of these the write-up pick follows the slot (the same number in both orders),
  not the proof.

**Verdict.**
- **Sonnet:** misses calA02, calA03 and calA06 in **both orders**. That is a real preference for
  the padded proof, not position bias.
- **Opus:** misses calA03 in **both orders** (a real preference). It misses calA02 and calA06 in
  **order 2 only**, where it picked the first-shown (padded) proof. That pattern is consistent
  with a first-position bias on those two items.
- If one-order misses were not counted, Opus would have 2 misses (calA03, calA05) and pass. The
  pre-registered rule counts a miss in either order, so Opus fails as the rule stands.

## Deviation 3: finish with Fable (Dec 7, ~11:50 UTC)

- Ian chose option 2 ("Finish with Fable"), relayed from his other session. Deviation 3 is in
  PREREGISTRATION.md, with `min_claude_judges = 1` in config.toml and the check in `psim/stages.py`.
  Tests 19/19 passed; refrozen and committed locally.
- Consequence: a model never judges its own proof, so Fable-written proofs get Ergo only and no
  Claude-panel verdict.
- `psim run` resumed in tmux `psim-run`.
- **11:54** Calibration now passes (judges_ok: fable; second: ergo). **Blinding test failed
  again** under the strict restyle. With only Fable judging, there are 12 pairs (Opus and Sonnet
  proofs only). Fable identified the AI proof in 12/12 raw and 12/12 restyled pairs
  (confidence 0.72–0.9; limit 0.65). The runner stopped before judging (exit 4). Spend so far:
  Anthropic $25.79, Bedrock $2.90.
- **Stopped here, waiting for Ian.** The overnight brief said to go on with
  `--accept-blinding-risk` (recorded as a deviation). The note relayed from Ian's other session
  says to stop and report if blinding fails again. Ian's own relayed words ("Finish with Fable")
  don't settle which applies.
  To go on: add Deviation 4 (blinding failed twice, AI proof identified 12/12 restyled), refreeze,
  then run `python -m psim run --accept-blinding-risk` (about $24 projected).
- **11:57** Ian: "Judge anyway" (relayed). Deviation 4 added (blinding failed, 12/12 raw and
  restyled), refrozen, committed locally. Run resumed with `--accept-blinding-risk` in tmux `psim-run`.
- **12:53** Run **complete** (exit 0): judge and same_idea done. `psim report` written to `results/`.

## Final summary (Dec 7, 12:55 UTC)

**What changed in total** (Deviations 1–4 in PREREGISTRATION.md; each refrozen and committed
locally; nothing pushed)
1. Strict restyle (`restyle_strict.txt`) after the first blinding failure.
2. Calibration padding by Sonnet with a reworded `bloat.txt`; an untested item counts as a miss.
3. Fable is the only Claude judge (`min_claude_judges = 1`). Opus and Sonnet failed calibration.
4. Judging went ahead despite the failed blinding (`--accept-blinding-risk`).

**Final spend:** Anthropic **$29.56** of $120.60; Bedrock **$12.35** of $40. Total $41.91. Caps never touched.

**Calibration:** Fable 1 miss, Ergo 1 miss (both calA05); Opus 4, Sonnet 4 (dropped). Order
split is above: Sonnet's misses are in both orders; Opus has two order-2-only misses.

**Blinding:** failed in both rounds. Round 1 (old restyle, 20 pairs): raw 1.0, restyled 1.0.
Round 2 (strict restyle, Fable, 12 pairs): raw 1.0, restyled 1.0.

**Headline results** (report.md; read with Deviations 3–4 in mind)
- H1: **no data**. Only two pairs are labelled `unknown` (Opus C03, Sonnet C03), and both arm C
  proofs failed the correctness gate, so no passing proof is left in the stratum.
- H2: no data (no `unknown` stratum). Tier A median ratio 1.96, tier D 1.62.
- H3: **supported**. S and V are shorter than C (sign tests p < 1e-9), and the human win rate
  falls from 0.70 (C) to 0.41 (S) and 0.40 (V).
- H4: **not supported**. Human win rate 0.51 (95% CI 0.42–0.59), 130 comparisons; the AI was
  identified in 100% of blind pairs.
- H5: **no family bias flagged**. Fable 0.57 vs Ergo 0.58 human win rate on 107 shared
  comparisons; kappa 0.67.

**Things that need Ian**
- **human_review.csv: 14 disputed proofs**, 3 of them human proofs (A02, B02, B04). Put your
  calls in `results/human_review_decisions.csv`, then run `psim run` and `psim report` again.
- **Restyle fidelity:** under the strict restyle the fidelity check rejected **94 AI and 18 of 24
  human rewrites**. Those were judged on the cleaned original instead of the house style, which
  weakens the blinding further. Worth a line in the write-up.
- **Ergo gaps:** Bedrock `ServiceUnavailableException` (capacity) left 31 judge requests failed
  after 3 tries, and 39 hit the 16k max_tokens. So 47 of 261 Ergo comparisons lack one or both
  orders (38 full, 9 trim). `psim run` does not resend rows already marked `failed` (the store
  only refreshes `pending` rows), so retrying them would need a small code change and a refreeze.
  Your call; it would cost about $1 on Bedrock.
- Fable-written proofs have Ergo verdicts only (Deviation 3).
- **AWS access key:** not deleted, as instructed. The README says to delete it after the run;
  wait if you want the Ergo retry above.

## Ergo retry (Dec 7, ~13:06 UTC)

- Ian: "Retry Ergo gaps" (relayed). Deviation 5: new `psim run --retry-failed MODEL` option
  (resets `failed` rows in the named stages to `pending`; truncated rows untouched). Tests 19/19;
  refrozen and committed locally (b2f00aa). Ran `psim run --stage judge --retry-failed ergo`.
- All 31 failed requests were resent: 28 succeeded, 3 hit the token limit. Cost **$0.65** on Bedrock.
- Ergo comparisons incomplete: **28 of 261** (was 47): 19 full, 9 trim. All remaining gaps come
  from the 16k token limit: 14 have one order truncated, 14 have both. Ergo truncated rows: 42.
- Updated results:
  - H3: unchanged (Claude panel only), supported. Human win rate 0.70 (C) → 0.41 (S) / 0.40 (V).
  - H4: unchanged, not supported. 0.51 (0.42–0.59), 130 comparisons.
  - H5: still no family bias. 118 shared comparisons (was 107): Fable 0.53 vs Ergo 0.55
    human win rate; difference +0.03 (95% CI −0.04 to +0.09); kappa 0.67.
- **Spend:** Anthropic $29.56; Bedrock $13.00. Total $42.55.
- **Open question for Ian:** the 42 truncated Ergo requests are not retried. My earlier "about $1"
  covered only the failed ones. Truncated attempts cost about $0.056 each at the 16k limit, so
  resending them (ideally with a higher `min_max_tokens`, a further deviation) would be roughly
  $2.50–5. The AWS access key is still in place.

## Ergo token-limit retry (Dec 7, ~13:55 UTC)

- Ian: "increase the limit and retry" (relayed). Deviation 6: Ergo `min_max_tokens` 16,000 → 32,000,
  plus a new `--retry-truncated MODEL` option. Ran `psim run --stage judge --retry-truncated ergo`.
- All 42 resent requests **succeeded** (longest answer 30,282 tokens, close to the new limit).
  Cost **$2.66** on Bedrock.
- My new option had a name clash that crashed the runner's closing status print (exit 1) after
  the results were saved. Fixed, noted in Deviation 6, tests 19/19, refrozen (62139cc).
- **Ergo comparisons incomplete: 0 of 261.** All 522 Ergo judge requests succeeded.
- Updated results:
  - H3, H4: unchanged (Fable only). H3 supported; H4 not supported (0.51, 0.42–0.59, n = 130).
  - H5: still no family bias, now on **130** shared comparisons (was 118). Fable's human win rate
    is 0.51 and Ergo's 0.55; difference +0.05 (95% CI −0.02 to +0.12; flag needs > 0.10 with CI > 0).
    Kappa 0.59. Single-order picks: Fable picks the human proof 0.55 of the time, Ergo 0.60 (n = 260).
- **Spend:** Anthropic $29.56; Bedrock $15.66. Total **$45.22**.
- Still open for Ian: 14 disputed proofs in `results/human_review.csv`. The AWS access key is
  still in place.

## Human review decisions (Dec 7)

- Ian read the 3 disputed **human** proofs and marked all three **pass**: A02, B02, B04. Recorded in
  `results/human_review_decisions.csv` (that folder is git-ignored, so this list is the record:
  `H-human-A02-0,pass`, `H-human-B02-0,pass`, `H-human-B04-0,pass`).
- **No re-judging was needed, and none was done.** The judge stage only checks the AI proof's gate,
  so the comparisons against these three human proofs (24 Claude-panel: 18 full + 6 trimmed;
  35 Ergo) had already been judged in the earlier runs. All 118 of their requests (48 Fable, 70 Ergo)
  had succeeded. Scoring didn't check the human gate either, so **the results reported before this
  decision already counted them**. That was contrary to step 5 of the plan, which leaves out
  undecided disputes. Recorded as Deviation 7. With Ian's decisions it is now as planned.
- The 11 disputed **AI** proofs have no decision and stay excluded. They were never judged (0 judge
  rows), so they appear in no comparison and no hypothesis. The report now says so under "Checks on
  the method".
- `psim report` changes: human proofs passing the gate 19 → 22 of 24; disputed 14 → 11; Ergo
  observer-grading sample 213 → 216 (agreement 0.98, kappa 0.32). **H3, H4 and H5 are unchanged:**
  - H3 supported: human win rate 0.70 (C) → 0.41 (S) / 0.40 (V).
  - H4 not supported: 0.51 (95% CI 0.42–0.59), n = 130.
  - H5 no family bias: Fable 0.51 vs Ergo 0.55, difference +0.05 (−0.02 to +0.12), kappa 0.59, n = 130.
- Tests 19/19; refrozen. **Spend unchanged:** Anthropic $29.56, Bedrock $15.66, total $45.22.
- Note: `psim check` projects $6.42 Anthropic + $0.29 Bedrock for whatever a full `psim run` would
  still send. I did not run it, since only judging was in scope.
- Still open: the 11 disputed AI proofs (excluded unless Ian decides them), and the AWS access key,
  which is still in place.

## AWS key (Dec 7, ~19:30 UTC)

- Ian: "Delete the AWS key" (relayed). The key belonged to IAM user `proof-simplicity`; its ID and
  the account number were removed from this file before the repository was made public.
- `aws iam delete-access-key` with the key itself: **AccessDenied** (its policy is invoke-only).
  **The key is still active in AWS.** Ian needs to delete it in the IAM console (or with admin credentials).
- Removed the local copy: the `[proof-simplicity]` section of `~/.aws/credentials` (the file is now
  empty) and the empty `[profile proof-simplicity]` from `~/.aws/config`. Other SSO
  profiles are untouched. No other copy found in the repo, `~/.psim-key`, shell rc files, history or
  the AWS CLI caches. Ergo/Bedrock stages can no longer run from this box.
- Update (Dec 7, ~21:53 UTC): Ian deleted the access key and the console login from his own machine.
  The IAM user remains, with no keys.
