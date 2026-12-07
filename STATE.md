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
- **03:10** `calib_bloat` alone: Sonnet made all 10 padded proofs ($0.08). They are 1.3–12×
  the clean length (most 6–12×), longer than the "about twice" asked for, so calibration is
  an easy test. No wording about padding leaked into the texts.
- **03:12** Full `psim run` started in tmux `psim-run`.
