# Azura ELN Backend — Rebuild Prompt Library

Self-contained prompts for driving an AI coding agent through the Django 6.1 / PostgreSQL
rebuild of this backend. Each numbered prompt is written to be pasted into a **completely
empty context window**. It carries its own ground rules, its own context, and its own
definition of done. Do not summarise them; paste them verbatim.

## Operating model

Run **one prompt per session**. Finish it, commit it, then start the next session with the
next prompt. Sessions that cross two phases drift and produce regressions.

Between sessions, commit the work and record the result at the bottom of the prompt file in
the `## Session log` block (create it the first time you finish that prompt). Anything **not**
specific to one prompt — host and tooling facts, corrections to the context file or to the prompt
library itself, decisions that outlive a phase — goes at the end of `90-session-log.md`. That file
is also where every "see §9" reference in the prompts resolves.

## Order

| # | Prompt | Phase | Est. effort |
|---|---|---|---|
| 00 | `00-CONTEXT.md` | reference, not a task | — |
| 01 | `01-phase-0-baseline.md` | 0 — tooling, deps, harness | 0.5 day |
| 02 | `02-phase-1-settings.md` | 1 — settings & config hardening | 0.5 day |
| 03 | `03-phase-2-migrations.md` | 2 — migration baseline | 0.5 day |
| 04 | `04-phase-3-shared.md` | 3 — `shared` overview + dispatch | — |
| 05 | `05-sub-shared-auth.md` | 3a — auth, email, secrets | 1 day |
| 06 | `06-sub-shared-backup.md` | 3b — backup deduplication | 0.5 day |
| 07 | `07-sub-shared-files.md` | 3c — file paths, uploads, security | 0.5 day |
| 08 | `08-phase-4-resources.md` | 4 — `resources` overview + dispatch | — |
| 09 | `09-sub-resources-access.md` | 4a — category access control (correctness) | 1 day |
| 10 | `10-sub-resources-crud.md` | 4b — resource CRUD, qualifications | 0.5 day |
| 11 | `11-phase-5-runsheets.md` | 5 — `runsheets` overview + dispatch | — |
| 12 | `12-sub-runsheets-header.md` | 5a — header lifecycle, groups, states | 1 day |
| 13 | `13-sub-runsheets-steps.md` | 5b — step CRUD, dependencies, items | 1 day |
| 14 | `14-sub-runsheets-utilization.md` | 5c — utilization report + pandas cleanup | 0.5 day |
| 15 | `15-phase-6-scheduling.md` | 6 — `scheduling` overview + dispatch | — |
| 16 | `16-sub-scheduling-worker.md` | 6a — worker lifecycle, dead code, Cython | 1 day |
| 17 | `17-sub-scheduling-jobs.md` | 6b — start/cancel/replace, atomicity | 1 day |
| 18 | `18-sub-scheduling-items-feed.md` | 6c — item writes + `/feed` auth | 0.5 day |
| 19 | `19-phase-7-quality-deploy.md` | 7 — tests, ruff, deploy hardening | 1 day |
| 20 | `20-phase-8-hardening.md` | 8 — post-Phase-7 hardening overview + dispatch | — |
| 21 | `21-sub-shared-backup-uuid-encoder.md` | 8a — internal backup 500 on UUID keys (F14) | 0.25 day |
| 22 | `22-sub-settings-shared-cache.md` | 8b — per-process cache vs 4 workers (H1) | 0.5 day |
| 23 | `23-sub-shared-auth-openid-rotation.md` | 8c — logout/password revocation, `openid` index (H2) | 0.5 day |
| 24 | `24-sub-quality-python-floor.md` | 8d — Python 3.13 syntax floor, PEP 758 sites (H4) | 0.25 day |
| 25 | `25-sub-quality-ci-gates.md` | 8e — `pip-audit`, mypy non-regression, two proofs (H5) | 0.5 day |
| 26 | `26-sub-scheduling-chain-copy.md` | 8f — inert load-matrix copy in the scheduler (C15) | 0.5 day |
| 27 | `27-sub-docs-ledger-reconciliation.md` | 8g — reconcile `docs/ledger.md` (H3) | 0.5 day |
| 90 | `90-session-log.md` | session journal — reference, not a task | — |

Total: roughly 15 working days of agent+reviewer time.

Phase 8 (20-27) is **contingent**: it presumes 01-19 are committed and that the tree passes the
matrix in `20` §4. `20` is overview and dispatch only — it carries the findings table and the ground
rules, and pastes none of its own work. Each of 21-27 is written for an empty context window and
must be finished, verified and committed on its own. **Run 27 last**: it describes what 21-26 did,
so running it earlier guarantees stale output.

## Rules for using these prompts

1. **Do not skip Phase 0, 1 or 2.** Nothing else in the list produces verifiable results
   until `manage.py check` passes and a migration baseline exists.
2. **Do not merge two prompts.** If an agent says "I also did a bit of phase 5", stop it.
3. **Do not let an agent mark its own definition of done.** The DoD sections contain
   commands. You run them, or you make the agent paste the real output.
4. If an agent reports it needs to change the HTTP contract, **it is wrong or the prompt is
   wrong**. Either way, stop and reconcile before continuing. The frontend is frozen.
5. Every prompt ends by asking for a `git diff --stat` and an explicit list of endpoints
   touched. Read that list. It is your regression surface.

## Prerequisites before prompt 01

- Python 3.14 venv exists at `.venv` (already true).
- Django 6.1 is installed there (already true).
- `git status` clean.

## Known open questions to resolve as you go

Record answers in `00-CONTEXT.md` under `## Open questions` when you resolve them, so later
sessions inherit them instead of re-asking.
