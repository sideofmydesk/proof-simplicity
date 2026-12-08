# Proof Simplicity Study

Side Of My Desk™ Research. Do AI proofs read like a mathematician's? This folder is the
whole study: the theorems, the prompts, a runner for Anthropic's Message Batches API, the
scoring and the report. The design is in `PREREGISTRATION.md`.

It runs on any Linux machine with Python 3.10 or newer and outbound HTTPS. Nothing runs
locally but polling: the models work on Anthropic's side through the Batch API, so the
server stays almost idle (a few MB of memory, one poll a minute). The worked example below
is the `claude-dev` server (Ubuntu 24.04 arm64), in `/srv/workspaces/proof-simplicity`.

## Defaults (change any of them in `config.toml` before the freeze)

| Setting | Default | Where |
|---|---|---|
| Run size | standard: 24 theorems, 1 sample per cell | `samples_per_cell = 1` (2 = stronger study, about twice the cost) |
| Generators | Fable 5.2, Opus 5.5, Sonnet 5.5 at high effort | `[study] generators`, `[stages.generate]` |
| Arms | C (cold), S (simplicity asked), V (self-simplify), plus the memory probes | `[study] arms` |
| Judges | the same three, never their own proofs; two per pair | `[judging] panel`, `judges_per_item` |
| Second judge (not Claude) | Amazon Ergo 1.0 on Bedrock: every pair in both orders, plus an observer grade of every proof; reported beside the Claude panel (H5), never mixed into it | `second_panel` (`[]` = off), `[models.ergo]` |
| Pair order | judge 1 sees the AI proof first, judge 2 second; a side wins only if both pick it | `orders_per_judge = 1` (2 = each judge sees both orders, about +$15) |
| Graders | two per proof, never the generator; human proofs by Opus and Sonnet | `grader_order` |
| Grading effort | low for tiers A and D (classical proofs), medium for B and C | `easy_grade_tiers`, `[stages.grade_easy]` |
| Memory probes | low effort, so the model recalls rather than re-derives | `[stages.probe_recall]`, `[stages.probe_completion]` |
| Length control | claims-only comparison for arm C | `trimmed_form_arms = ["C"]` |
| Judge calibration | drop a judge that misses more than 2 of 10 | `calibration_max_misses` |
| Blinding test | stop if restyled AI proofs are spotted more than 65% of the time | `blindtest_max_rate` |
| Leak flag | 25 shared words with the human proof (tiers B, C) | `verbatim_leak_words` |
| H1 pass marks | median length ratio above 1.5 and human wins above 60% | `[analysis]` |
| Budget | $120.60, your Console credit (expires Dec 11, 2026): both the plan stop and the hard cap | `plan_usd`, `hard_cap_usd` in `[budget]` |
| Bedrock budget | $30 plan stop, $40 hard cap, billed to the Side Of My Desk™ AWS account | `bedrock_plan_usd`, `bedrock_hard_cap_usd` |
| Your blind reading | 20 pairs | `human_reading_pairs` |
| Seed | 20261203 | `[study] seed` |

**Cost.** `python -m psim plan` prints the projection per stage and model. With all 24
theorems it is **$93.73** on Anthropic at batch prices, plus about **$21** on Amazon Bedrock for
Ergo (about $11 judging, $10 grading, at $1.10 / $3.30 per million tokens with no batch
discount, planned at three times a Claude judge's output because Ergo reasons before it
answers). Both assume every proof passes the correctness gate (the most expensive case).
Fewer passing proofs cost less. The two bills are separate: Bedrock never draws on the
Anthropic credit.

**Budget guard.** Two limits, both enforced before anything is sent:

- *Plan budget ($120.60).* Before each batch, money spent + money in flight + the projected rest
  must stay under it. Projections switch from the estimates in `config.toml` to observed
  token counts as soon as 3 answers of a kind exist, so a model that thinks far longer than
  planned stops the run early instead of late.
- *Hard cap ($120.60).* No batch is sent whose worst case (every request using its full
  `max_tokens`) could take total spend past it. This holds even with `allow_over_plan = true`.
- *Bedrock limits ($30 plan, $40 hard cap).* The same two checks, on Bedrock spend alone.

As a second wall, give the API key its own Console workspace whose spend limit equals your remaining credit (step 4).

**Credit date.** The credit expires on December 11, 2026. Check your balance in the Console before the run and set both budget values to it if it is below $120.60. The runner warns if it is run after that date.

## 1. Put the folder on the server

The study lives in the private repo `sideofmydesk/proof-simplicity`. On the server, as the
workspace owner, with GitHub access set up for that account (`gh auth login`, or an SSH key
added to GitHub):

```bash
cd /srv/workspaces
git clone https://github.com/sideofmydesk/proof-simplicity.git    # or git@github.com:sideofmydesk/proof-simplicity.git
cd proof-simplicity
```

Or, from a computer that has the `.tar.gz`:

```bash
scp proof-simplicity.tar.gz claude-dev:/srv/workspaces/
ssh claude-dev
cd /srv/workspaces && tar xzf proof-simplicity.tar.gz && cd proof-simplicity
```

If you ssh in as yourself rather than as `claude`, run the rest as the workspace owner
(`sudo -iu claude` if you have that right, or ask whoever does). No step needs root.

## 2. Python environment

```bash
cd /srv/workspaces/proof-simplicity
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
```

If `python3 -m venv` says `ensurepip is not available` (the `python3-venv` package is
missing and there is no sudo), use uv, which installs into your home folder:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh     # installs ~/.local/bin/uv
~/.local/bin/uv venv .venv && . .venv/bin/activate
~/.local/bin/uv pip install -r requirements.txt
```

Then check it works offline, with no key and no cost:

```bash
pip install pytest && python -m pytest -q tests    # 19 tests, about 2 minutes
python -m psim check
```

## 3. Replace the human proofs with the source text

The proxy this package was built behind blocked Wikipedia, ProofWiki, arXiv and the
olympiad sites, so the human proofs in `theorems/A`, `B` and `C` are careful
reconstructions, marked `"verbatim": false`. The study compares AI proofs with the real
human text, so each one needs replacing before the freeze. `psim check` lists them.

For each file: open `human_proof_source.url`, copy the proof exactly as published into
`human_proof` (keep LaTeX between `$` signs; JSON needs `\\` for each backslash and `\n` for
line breaks), set `"verbatim": true`, and update `retrieved`. Then redo the matching tier D
translation (`D01` is the disguise of `A01`, and so on) from the new text, step for step.

Licences: the Wikipedia proofs are CC BY-SA 4.0 and can be published with the results.
The olympiad solutions (tier B) and some papers (tier C) are all rights reserved: use them
in the study, but publish only their source links, not the text.

Also read each theorem once: is the statement right, and is the proof under a page? `psim
check` prints anything that breaks the rules in `theorems/SCHEMA.md`.

## 4. Your API key (you place it; it never goes in this folder)

1. In the Claude Console, create a workspace for this study, set its spend limit to your remaining credit (at most $120.60),
   and create an API key in it. The $120.60 credit that expires on December 11, 2026 is
   used first.
2. On the server, make a private env file and paste the key into it:

```bash
mkdir -p ~/.config/proof-simplicity
install -m 600 /dev/null ~/.config/proof-simplicity/api.env
nano ~/.config/proof-simplicity/api.env      # one line: ANTHROPIC_API_KEY=sk-ant-...
```

3. Load it only in the shell that runs the study:

```bash
set -a; . ~/.config/proof-simplicity/api.env; set +a
```

The runner only checks that the variable is set; the Anthropic SDK reads it. Nothing in
this folder stores, prints or logs the key, and `.gitignore` keeps `*.env` out of git.

## 4b. AWS access for the Ergo judge (you set it up; it never goes in this folder)

Ergo runs in the Side Of My Desk™ AWS account (somd-automation), us-east-1, through the
inference profile `us.amazon.ergo-1.0`. claude-dev is not an AWS machine, so it needs its own
credentials. The runner uses the standard AWS chain (`AWS_PROFILE`, `~/.aws`), never prints or
stores them, and only calls `bedrock:InvokeModel`.

1. In IAM, create a user only for this study (for example `proof-simplicity-runner`) with this
   inline policy and nothing else (put your account ID in place of `<ACCOUNT_ID>`):

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": "bedrock:InvokeModel",
    "Resource": [
      "arn:aws:bedrock:us-east-1:<ACCOUNT_ID>:inference-profile/us.amazon.ergo-1.0",
      "arn:aws:bedrock:*::foundation-model/amazon.ergo-1.0"
    ]
  }]
}
```

2. Create one access key for it, and on the server put it in a profile of its own:

```bash
aws configure --profile proof-simplicity     # region us-east-1; writes ~/.aws/credentials (mode 600)
```

   No AWS CLI? Create `~/.aws/credentials` yourself with `install -m 600 /dev/null ~/.aws/credentials`
   and a `[proof-simplicity]` section holding `aws_access_key_id` and `aws_secret_access_key`.

3. In the shell that runs the study: `export AWS_PROFILE=proof-simplicity`.
4. Check it with one real call (a few cents on Bedrock, nothing on Anthropic):

```bash
python -m psim smoke     # expect: ergo: stop=end_turn verdict='correct'
```

   If the answer does not parse as JSON, try `structured_output = true` under `[models.ergo]`.
5. Optional second wall: an AWS Budgets alert at $30 on that account.
6. After the run, delete the access key in IAM.

IAM Identity Center (`aws configure sso`, then `aws sso login --use-device-code`) also works and
needs no long-lived key, but its session can expire during a long run; Ergo requests then fail
and are retried, and `psim run` after a fresh `aws sso login` finishes them.

To run without Ergo, set `second_panel = []` before the freeze; H5 is then reported as not run.

## 5. Freeze and publish the plan

When `psim check` shows no problems:

```bash
python -m psim freeze        # writes FREEZE.json (sha256 of everything that defines the study)
```

Publish `PREREGISTRATION.md`, `FREEZE.json` and the folder (for example a Zenodo upload)
before the paid run. After the freeze, changing any theorem, prompt, config value or code
makes `psim run` refuse to start until you freeze again and note why under "Deviations" in
`PREREGISTRATION.md`.

## 6. Run it

Use tmux so the run survives a dropped ssh connection:

```bash
tmux new -s proofs
cd /srv/workspaces/proof-simplicity && . .venv/bin/activate
set -a; . ~/.config/proof-simplicity/api.env; set +a
export AWS_PROFILE=proof-simplicity
python -m psim plan                        # last look at the projected cost
python -m psim run 2>&1 | tee -a run.log
```

Detach with `Ctrl-b d`, reattach with `tmux attach -t proofs`. Without tmux:
`nohup python -m psim run >> run.log 2>&1 &`.

The run goes stage by stage (order in `PREREGISTRATION.md`). Each stage is one or more
batches; most finish within an hour, and the API allows up to 24 hours. Everything is kept
in `data/state.sqlite`, so the run can be stopped and started again at any time: `psim run`
collects batches still in flight, skips what is done, and resends only failures (up to 3
tries each).

While it runs, from another shell:

```bash
python -m psim status      # spend so far, requests per stage, batches in flight
```

## 7. Results

```bash
python -m psim report
```

writes to `results/`:

- `report.md`: the hypotheses with their verdicts, plus tables and the method checks.
- `proofs.csv`: one row per proof.
- `comparisons.csv`: one row per clarity comparison (Claude panel).
- `comparisons_second_panel.csv`: the same comparisons judged by Ergo.
- `labels.csv`: what each model knew.
- `hypotheses.json`: the same verdicts, machine-readable.
- `human_review.csv`: proofs the two graders disagreed on.

**Disputed proofs.** Read each one in `human_review.csv`, and put your call in
`human_review_decisions.csv`, one row per proof under the header `proof_key,decision` (`pass` or `fail`). Then run `psim run`
again (it picks those proofs up for the later stages) and `psim report`.

**Your blind reading.**

```bash
python -m psim export-reading
```

writes `results/human_reading/pairs.md` (20 pairs, AI and human in random order, no
labels) and `responses.csv` for your picks. The key is in `sealed/key.json`; don't open it
until you have finished.

## If something stops the run

**The budget guard stopped it.** The message names the stages driving the projection.
Nothing over budget was sent. Choose one:

- Accept a higher spend: raise `plan_usd` (and `hard_cap_usd` if needed), or set
  `allow_over_plan = true`.
- Shrink the rest: for example `trimmed_form_arms = []`, or a lower judge `est_out`.

Either is a config change, so `psim freeze` again and note it under "Deviations".

**The blinding test failed** (judges spot the restyled AI proof more than 65% of the time).
Set `restyle_prompt = "restyle_strict.txt"`, delete the restyle results so they are redone:

```bash
sqlite3 data/state.sqlite "DELETE FROM requests WHERE stage IN ('restyle','fidelity','extract','blindtest'); DELETE FROM kv WHERE key IN ('blinding_failed','blindtest_rates');"
```

then freeze again and run. To go on anyway and report the weaker blinding, run
`python -m psim run --accept-blinding-risk`.

**Ergo failed calibration** (preferred the padded proof on more than 2 of 10). The run goes on
without it, and H5 is reported as not run.

**Ergo requests fail** (throttling, an expired AWS session, access denied). They are retried up
to 3 times each; after that they are marked failed and the rest of the study carries on. Fix
the cause, then run `psim run` again: it resends only what is missing.

**Fewer than two judges passed calibration.** The run stops before judging. The report
lists each judge's misses. That is a finding in itself; talk it through before going on.

**You want to stop now.** `Ctrl-c` stops the runner; batches already sent keep going and
are billed. `python -m psim cancel` asks the API to cancel them too. `psim run` later
collects whatever finished.

## Trying it offline first

Every command takes `--dry-run`, which uses a fake model with meaningless answers, no API
key and no cost, and keeps its state in `data/dryrun.sqlite` and `results/dryrun/`:

```bash
python -m psim run --dry-run --accept-blinding-risk && python -m psim report --dry-run
```

The fake judges answer at random, so the dry run usually fails the blinding test; the flag
lets it go on.

## Not built

The Lean add-on in the plan (formal proofs of the tier A theorems through Claude Code on
`claude-dev`) is not part of this package.

## Folder

| Path | What |
|---|---|
| `config.toml` | every setting above |
| `PREREGISTRATION.md` | hypotheses, rules and analysis, fixed before the run |
| `theorems/` | the 24 theorems with human proofs and sources (`SCHEMA.md` for the format) |
| `calibration/` | 4 extra known-answer items for judge calibration |
| `prompts/` | every prompt sent to a model |
| `psim/` | the runner (`python -m psim --help`) |
| `tests/` | offline tests |
| `data/`, `results/` | made by the run; not in git |

## Licence

Text, prompts, theorem notes and results: CC BY 4.0. Code (`psim/`, `tests/`): MIT
(`LICENSE`). Third-party proof texts keep their own licences, given in each theorem file. Seven of them
(B01 to B06 and C03) are not included here because their sources do not allow redistribution;
each file links its source. COMMIT-MAP.md explains the one history rewrite this caused.
Contact: research@sideofmydesk.com.
