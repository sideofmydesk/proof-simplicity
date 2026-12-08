# Commit map

On 8 December 2026, before the study's code was made public, its history was rewritten once.
That rewritten history was pushed to this new repository. Every commit ID changed, but
nothing else in the study did.

The history from before the rewrite is kept in the private repository
sideofmydesk/proof-simplicity-archive. It
still holds the seven texts, so it will not be made public.

What the rewrite did:

- **Removed seven human proof texts from every commit.** These were the six olympiad
  solutions (B01 to B06) and theorem C03. Their sources do not allow redistribution.
  In each of those files, `human_proof` now says the text is not included, and
  `human_proof_source.url` links the source.
- **Removed AWS details from STATE.md.** One STATE.md entry named an AWS access key ID
  and an account number. The entry now says they were removed; the key itself was
  deleted on 7 December 2026.

Each commit keeps its original author, date and message. The two commits that touched
the seven files also carry a note naming the original commit ID.

## Checking the published pre-registration

The plan and FREEZE.json published before the run (DOI 10.5281/zenodo.24907715) match
the freeze commit below. FREEZE.json is unchanged and lists SHA-256 hashes for 69 files.
In this public copy, 62 of them still match. The seven theorem files listed above no
longer match, because their proof texts were removed. Restoring each text from its source
URL restores those hashes too. Until all seven are restored, `psim run` reports them as
changed since the freeze and will not start.

## Old and new commit IDs

| Old | New | Commit |
|---|---|---|
| e50cc60 | 0076d33 | Proof Simplicity Study: pre-registered runner, theorems, prompts and tests |
| 2b26f87 | eef6ea6 | README: clone from the private repo |
| fa76878 | 25211f9 | Add Amazon Ergo on Bedrock as a second, non-Claude judge |
| ca0ac86 | 2a17f80 | Replace human proofs in tiers A-C with verbatim source text; redo tier D |
| a7e46a7 | 3c81c85 | Replace C02 (Tan, associahedra; proof too long) with Garami 2026, Cor 2.3 |
| a800344 | c33a83b | Freeze study plan |
| 9df4fb4 | c8a3248 | Second freeze: strict restyle and working calibration |
| 463fcb2 | b85204b | Deviations 1-2: strict restyle after failed blinding test; Sonnet pads calibration proofs |
| c518e76 | c443fd0 | Add STATE.md for the overnight run |
| 608ef59 | f7184fc | STATE.md: run stopped at calibration (only Fable passed); summary for Ian |
| 4d39ee2 | ac125b0 | STATE.md: correct padding ratios and projection |
| 50d0d63 | 4fe5d61 | Deviation 3: go on with Fable as the only Claude judge (Ian's call) |
| b991a6a | 8570608 | STATE.md: blinding failed again under strict restyle (12/12); waiting for Ian |
| 2586505 | 1b35e0e | STATE.md: exact spend |
| 836033e | 063dc95 | Deviation 4: judge despite failed blinding (Ian's call) |
| f70c1d7 | 6d3ca40 | STATE.md: run complete; final summary |
| 3f3e006 | ea4042f | STATE.md: correct H1 explanation |
| b2f00aa | 561a4d3 | Deviation 5: add psim run --retry-failed; resend Ergo's failed judge requests |
| 966cac2 | b94e84d | STATE.md: Ergo retry results |
| b1ce6ea | 48bb53b | Deviation 6: Ergo min_max_tokens 32000; add --retry-truncated; resend cut-off judge requests |
| 62139cc | b209f04 | Fix name clash in --retry-* that crashed the closing status print; refreeze |
| 662c18e | b91ba1b | STATE.md: Ergo token-limit retry results |
| ce8312a | fe7a15f | Deviation 7: apply Ian's human-review decisions (A02, B02, B04 pass); report states undecided disputes are excluded; refreeze |
| 3a3499b | e63b3b6 | STATE.md: AWS key removal attempt |
| f3d51c8 | 629ba1b | Add final study report (results/report.md, force-added; results/ is git-ignored) |

The branch `claude/fix-blinding-calibration` (old 9df4fb4) was never used for the run.

IDs quoted in STATE.md and in older notes are the old ones; use this table to find each one now.
