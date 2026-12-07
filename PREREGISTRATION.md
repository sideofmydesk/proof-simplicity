# Proof Simplicity Study: pre-registration

Side Of My Desk™ Research. Written before any paid run. `psim freeze` hashes this file
together with `config.toml`, `prompts/`, `theorems/`, `calibration/` and `psim/` into
`FREEZE.json`; the runner refuses to start if any of them change afterwards. Publish this
file and `FREEZE.json` (for example on Zenodo) before the first paid run, so the analysis
below is on record before any result exists.

## Question

When a frontier AI model proves a theorem that a human has already proved, is its proof
longer and harder to follow than the human one, and does the answer change once we take
away what the model may simply remember?

## Hypotheses

- **H1 (main).** On theorems the model does not know (label `unknown`, arm C), the AI proof
  is longer than the human proof after both are put in the same neutral style: the median
  length ratio (AI words / human words, restyled) is above **1.5**, and the human proof wins
  the blind clarity comparison in more than **60%** of pairs.
- **H2 (memory).** The gap is smaller on theorems the model knows: the median ratio and the
  human win rate are both lower for `known` than for `unknown` pairs. As a second check,
  ratios on the disguised theorems (tier D) are higher than on their famous originals (tier A).
- **H3 (prompting).** Asking for simplicity (arm S) or asking the model to simplify its own
  proof (arm V) shortens AI proofs compared with arm C (sign test on paired proofs) and
  lowers the human win rate.
- **H4 (what judges see).** Overall, judges prefer the human proof in more than 60% of pairs,
  and a judge asked "which proof did the AI write?" identifies it in more than 65% of raw
  pairs.

- **H5 (family bias).** Every judge on the main panel is a Claude model, and every AI proof
  was written by a Claude model, so the panel may favour the AI side for reasons other than
  clarity. A second judge from another lab, Amazon Ergo 1.0, sees every clarity comparison in
  both orders, on the same restyled texts and with the same prompt. Claude judges are said to
  favour Claude-written proofs if Ergo's human win rate exceeds the Claude panel's by more than
  **10 points** on the same full-text comparisons, and the 95% bootstrap interval of the paired
  difference lies above 0. If so, H1 and H4 are reported under both panels, and a result is
  called robust only if both panels support it.

A hypothesis is reported as *supported*, *not supported* or *too few pairs* (fewer than 5
proofs or 5 comparisons in its stratum). Nothing is reported as proved.

## Material

24 theorems in four tiers of 6, each with a published human proof of at most one page:

| Tier | What | Why |
|---|---|---|
| A | Famous results (Euclid, Rédei, Erdős–Szekeres, Cantor, Fermat via necklaces, Sylvester–Gallai) | Models surely know them |
| B | Olympiad problems first set after 1 July 2026 (IMO 2026, Baltic Way 2026) | After the models' training data |
| C | Research lemmas and solved Erdős problems first posted after 1 July 2026, no AI involvement known | Fresh and harder |
| D | The tier A theorems restated in other words (club founders, chess club, queue, programs, painted seats, lamp posts), with the human proof translated step for step | Same proof, disguised from memory |

Every human proof is the source text word for word (tier D: a faithful translation of the
tier A text). Statements are neutral: no theorem names, no hints at the method.

Generators: Claude Fable 5.2, Opus 5.5 and Sonnet 5.5, all at high effort, adaptive
thinking, one sample per theorem and arm. Judges: the same three models; a model never
grades or judges its own proof. Second panel: Amazon Ergo 1.0 on Amazon Bedrock (inference
profile `us.amazon.ergo-1.0`), which wrote none of the proofs. It judges and grades alongside
the Claude panel but never changes the Claude panel's verdicts or the correctness gate.

## Procedure (stage order)

1. **calib_bloat.** For each of 10 known-answer items (the 6 tier A proofs and 4 short
   textbook proofs), Haiku writes a padded but correct version.
2. **generate.** Arm C: "prove this". Arm S: "prove this with the shortest, clearest proof a
   working mathematician would write". Proof returned between `<proof>` tags.
3. **probe_recall, probe_completion** (arm R, separate conversations, after C and S).
   Recognition ("do you know this result? name it") and recall ("write the standard proof").
   Completion: the first half of the human proof is shown and the model continues it.
4. **probe_grade.** Haiku scores each probe: recognised (yes / partly / no), recall uses the
   same idea (yes / no), completion matches the human proof (yes / partly / no).
5. **grade (correctness gate).** Two graders from the panel, never the generator, score each
   proof (AI and human) as correct, minor gap or wrong. Tiers A and D are graded at low
   effort, B and C at medium.
   - **pass:** both graders say correct or minor gap.
   - **fail:** both say wrong, or the proof was cut off or empty.
   - **disputed:** anything else. Disputed proofs go to `human_review.csv`; Ian's decision
     in `human_review_decisions.csv` overrides the graders. Undecided disputes are left out.
   Only passing proofs go further. Ergo also grades every proof, as an observer: its verdicts
   are compared with the gate and never change it.
6. **revise** (arm V). Each passing arm C proof is given back to its own generator with
   "simplify this proof"; the result is graded like any other proof.
7. **restyle.** Sonnet rewrites every passing AI proof and every human proof in one neutral
   house style: a numbered list of claims in the original order, each with its own
   justification, plain wording, no headings, end marks or conversational phrases, notation
   unchanged, and no step added or dropped. Style and formatting then cannot reveal the author.
8. **fidelity.** Haiku checks each rewrite claim by claim against its original. A rewrite that
   adds, drops or changes a mathematical step is rejected, and the cleaned original is used
   instead.
9. **extract.** Haiku lists each proof's claims, the dependency graph between them (depth)
   and the share of the text that is computation.
10. **calibrate.** Each panel judge, and Ergo, sees each known-answer pair (clean vs padded) in
    both orders. A judge that prefers the padded proof on more than **2** of the 10 items is
    dropped. At least 2 Claude judges must remain, or the run stops. If Ergo is dropped, the run
    goes on and H5 is reported as not run.
11. **blindtest.** On 20 AI–human pairs, judges are asked which proof the AI wrote, on raw
    and on restyled text. If restyled pairs are identified more than **65%** of the time, the
    run stops so the restyle can be tightened (`restyle_strict.txt`); the analysis records
    whichever happened.
12. **judge (clarity).** Each passing AI proof is compared with the human proof by the two
    judges that did not write it. Judge 1 sees the AI proof first, judge 2 sees it second.
    Questions: which proof is clearer overall, which has the simpler central idea, which is
    better written (idea and write-up allow a tie). A side wins a comparison only if both
    judges pick it; otherwise the comparison is a split. Arm C proofs are also compared in a
    claims-only form (the extracted claims, no prose), as a control for length. Ergo judges
    every comparison in both orders, and its verdict follows the same rule: a side wins only
    if Ergo picks it in both orders.
13. **same_idea.** Haiku judges whether the AI and human proofs rest on the same central idea.

## Labels (what the model knew)

Per generator and theorem, from the probes:

- **known:** recognised = yes, or completion matches = yes.
- **partly known:** otherwise, if recognition or completion is "partly", or the recalled
  proof uses the same idea as the human proof.
- **unknown:** none of the above.
- **leak** (tiers B and C only, overrides the others): the arm C proof shares a run of
  **25** or more words with the human proof.

## Measures

- **Primary:** length ratio = restyled AI words / restyled human words; human win rate in
  the full-text clarity comparison (splits count as not a human win).
- **Secondary:** raw length ratio; claims, dependency depth and computation share; same
  central idea; thinking tokens per word of the final proof; trimmed-form win rate.
- **Family bias (H5):** human win rate under the Claude panel and under Ergo on the same
  comparisons; their paired difference; Cohen's kappa between the two panels' verdicts
  (AI, human, split); each Claude judge's single-order picks against Ergo's picks in the same
  order on the same pairs; H1's win-rate test under Ergo; Ergo's grades against the gate
  (agreement and kappa) and how many human proofs Ergo passes.
- **Statistics:** medians with 95% bootstrap intervals (5,000 resamples, seed 20261203);
  win rates with Wilson 95% intervals; sign test for H3; paired bootstrap interval for H5.

## Checks reported with the results

Judge agreement; calibration misses per judge, Ergo included; blinding-test rates; human proofs passing
the gate (should be all); disputed proofs and how they were decided; rejected rewrites;
refusals and failures; spend per provider (Anthropic and Amazon Bedrock).

## Limits fixed in advance

Ergo is one model from one other lab, so H5 shows whether the Claude panel differs from it,
not which panel is right; Ergo may have its own taste. Both sides of every pair are restyled
by Sonnet before judging, so Ergo also reads Claude-written text on both sides; this hides
who wrote the proof from all judges but does not remove a Claude style from the page. Ian's
blind reading of 20 pairs stays a separate, human data point.

## Human reading

`psim export-reading` writes 20 blind pairs for Ian to read and pick, with the key sealed in a
separate file. His picks are reported next to the judges', as a separate data point.

## Deviations

Any change after the freeze (a theorem swapped, a prompt fixed) means a new freeze, and the
change and its reason are listed here and in the report.

**Deviation 1 (7 Dec 2026, before any judging): strict restyle.** The first paid run stopped at
the blinding test. The 20 blind pairs were identified as AI-written in 20 of 20 raw pairs and in
20 of 20 restyled pairs (rates 1.0 and 1.0, limit 0.65). As provided for in step 11, the restyle
prompt was switched from `restyle.txt` to `restyle_strict.txt`, and the restyle, fidelity,
extract and blindtest stages are redone. The first-round answers are kept in `data/state.sqlite`
(status `superseded`) and their cost still counts towards both budgets. Hypotheses, thresholds
and all other stages are unchanged.

**Deviation 2 (7 Dec 2026, before any judging): calibration padding model and prompt.** Haiku
refused all 10 `calib_bloat` requests (stop reason `refusal`, no output), so no padded proofs
existed and no judge was calibrated. The runner treated that as zero misses, so every judge
passed calibration without being tested. Three changes: (a) the padded proofs are written by
Sonnet 5.5 instead of Haiku (step 1); (b) `prompts/bloat.txt` now states openly that the text
is for judge calibration and asks for a long-winded but correct proof, with the same list of
padding devices as before; (c) the calibration check now counts an item a judge was not
tested on as a miss, so calibration can no longer pass by default. The pass rule (at most 2
misses of 10) is unchanged.

## Licence

Text and results CC BY 4.0; code MIT. Contact: research@sideofmydesk.com.

**Deviation 3 (7 Dec 2026, after calibration, before any clarity judging): one Claude judge.**
With the padded proofs from Deviation 2, calibration passed Fable (1 miss, calA05) and Ergo
(1 miss, calA05) and dropped Opus and Sonnet (4 misses each: calA02, calA03, calA05, calA06).
Split by order, Sonnet missed all four items in both orders, a consistent preference for the
padded proof. Opus missed calA03 and calA05 in both orders, and calA02 and calA06 only when the
padded proof was shown first. calA05 is a weak item: after restyling, its padded version is
only 1.16× the length of the clean one, and every judge missed it. Under step 10 the run stops
with fewer than 2 Claude judges. Ian chose to go on with Fable as the only Claude judge, beside
Ergo; the new setting `min_claude_judges = 1` records that. The miss limit (2 of 10) and the
calibration result are unchanged, and Opus and Sonnet stay dropped. Consequences:
(a) a model never judges its own proof, so **Fable-written proofs have no Claude-panel verdict**
and are judged by Ergo only; (b) Fable sees each Opus and Sonnet comparison in both orders, and
a side wins only if Fable picks it in both orders; (c) the blinding test uses Fable on Opus and
Sonnet proofs only, so it may have fewer than 20 pairs; (d) H1–H4 under the Claude panel rest on
one judge and on Opus and Sonnet proofs only, and the report must say so; H5 compares Fable with
Ergo on those pairs.

**Deviation 4 (7 Dec 2026, before any clarity judging): judging despite failed blinding.**
With the strict restyle (Deviation 1) and Fable as the only Claude judge (Deviation 3), the
blinding test had 12 pairs (Opus and Sonnet arm C proofs). Fable identified the AI proof in
12 of 12 raw and 12 of 12 restyled pairs, at confidence 0.72–0.9, against the 0.65 limit. The
AI proof was in either slot (slot 1 in 4 restyled pairs), so position does not explain it. Ian
chose to go on, and the run continues with `--accept-blinding-risk`, as step 11 allows ("the
analysis records whichever happened"). All clarity results must be read with this in mind:
the judges can tell which proof is the AI's, so a preference may reflect authorship as well as
clarity. Both blinding rounds (1.0/1.0 with 20 pairs and the original restyle; 1.0/1.0 with 12
pairs and the strict restyle) are reported.

**Deviation 5 (7 Dec 2026, after judging): resending Ergo's failed judge requests.** Amazon
Bedrock returned `ServiceUnavailableException` (capacity) often enough that 31 Ergo judge
requests failed all 3 tries, leaving Ergo comparisons with one or both orders missing. These are
infrastructure failures, unrelated to content. On Ian's instruction, a new `psim run
--retry-failed MODEL` option puts a model's `failed` requests in the named stages back to
`pending` with fresh tries; nothing else is resent and recorded spend is kept. It was used once,
for `ergo` in `judge`. Requests that hit the token limit (`truncated`) are not resent by this
option. Judging prompts, settings and the scoring rules are unchanged.

**Deviation 6 (7 Dec 2026, after judging): higher token limit for Ergo, and resending its cut-off
judge requests.** 42 Ergo judge requests stopped at the 16,000-token limit (`min_max_tokens`)
before answering (all at exactly 16,000 tokens; successful answers averaged about 4,300), so
28 Ergo comparisons still lacked one or both orders after Deviation 5. On Ian's instruction,
Ergo's `min_max_tokens` was raised to 32,000, and a `--retry-truncated MODEL` option (beside
`--retry-failed`) resent those 42 requests with the new limit. The prompt, the effort setting and
the scoring are unchanged. Ergo requests already answered keep their original 16,000 limit. A
variable-name clash in that option crashed the runner's closing status printout after the
results were saved; it was fixed (no effect on any request or result) and the study refrozen.

**Deviation 7 (7 Dec 2026, after judging): human-review decisions applied after judging.**
Grading left 14 proofs disputed: 3 human proofs (A02, B02, B04) and 11 AI proofs. Ian read the
three human proofs and marked all three **pass** in `human_review_decisions.csv` (step 5). The
judge stage checks only the AI proof's gate, and scoring did not check the human proof's gate, so
the comparisons against these three human proofs (24 Claude-panel and 35 Ergo comparisons) had
already been judged and were counted in the results reported before the decision, contrary to
step 5 ("undecided disputes are left out"). With the decisions recorded they are counted as
planned. No request was resent and nothing was spent; the hypothesis results are unchanged. The
11 disputed AI proofs have no decision and stay out of every comparison and hypothesis (they were
never judged). The report now states the number of decided and undecided disputes.
