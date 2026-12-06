# 19 — Phase 7: Quality gates, deployment hardening, ledger reconciliation

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Phases 0-6 must be complete first. This prompt closes the rebuild: tooling, deploy, and a full accounting against the
defect ledger. **On the current Linux checkout none of that exists yet** (fresh clone of v1.34,
2026-12-06 — `00-CONTEXT.md` §9): verify before starting; if prompts 01-18 have not been run
here, run them first.

## 0. Ground rules

- Shell is **bash** on Linux (POSIX conventions; no PowerShell). Where an exit code matters,
  append `; echo "exit=$?"` to the command and read it back. Non-zero means it failed, however
  tidy the output looks.
- The repo path is `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`). No spaces —
  paths do not need quoting. Activate the venv with `source .venv/bin/activate` if you prefer,
  but calling `.venv/bin/python` directly is equally fine.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first;
  `rm -rf .tmp` last.
- **Ask me before:** `git push`/`reset`/`clean`; non-scratch DB; any `rm -rf` outside `.tmp`;
  new runtime dependency; changing any URL path, verb, or response field.
- Read before you write. Plan, implement, verify with real output.

## 1. Task 1 — Ledger reconciliation (most important task here)

Open `prompts/00-CONTEXT.md` §6. Go through **every** row — B1-B9, S1-S15, C1-C34, Q1-Q8 — and produce
`docs/ledger.md`:

| ID | Status | Where | Evidence |
|---|---|---|---|
| B1 | fixed | `backend/settings/base.py` | `manage.py check` exit 0 |

Statuses: `fixed` (with the test or command that proves it) · `deferred-contract` (needs my decision, with
the decision written out) · `deferred-approved` (deliberately left, with the reason) · `not-a-defect`
(with proof the original analysis was wrong) · `open`.

**Do not mark anything `fixed` without naming the test or command that demonstrates it.** If an earlier
prompt's report claims a fix but no test exists, that row is `open`. Be blunt — this table is what I use to
decide whether we can deploy.

Add a second table: every contract decision deferred by earlier prompts, collected in one place, each with
your recommendation.

## 2. Task 2 — Static analysis that actually runs

- **Ruff:** widen beyond the Phase 0 starter — `E`, `F`, `W`, `B`, `C4`, `SIM`, `UP`, `RET`, `PIE`, `RUF`.
  Run `ruff check --statistics` to `.tmp/ruff-stats.log`, then fix each finding or add a targeted `noqa`
  with a reason comment. **No blanket ignores.** Report the final violation count per rule.
- Add `ruff format` and land formatting in **one commit containing nothing else**.
- **mypy:** there are two configs, `mypy.cfg` and `mypy.build.cfg`, and mypy has never run here. Read both,
  work out which was meant for what, consolidate to one (preferring `[tool.mypy]` in `pyproject.toml`, then
  delete the stale files and say so). Get mypy running at all, then scope `disallow_untyped_defs = true` to
  the modules written during Phases 3-6 and keep the legacy apps permissive. Report the error count. **Do
  not attempt to type 10,000 lines.**
- Add `pip-audit`; report findings. Ask me before any upgrade that changes a major version.

## 3. Task 3 — Deprecation sweep

Run the suite with warnings escalated, to catch Django 6.1 removals still lurking:

    cd ~/git/Azura-ELN/backend && .venv/bin/python -W error::DeprecationWarning -W error::PendingDeprecationWarning -m pytest -q > .tmp/deprecation.log 2>&1; echo "exit=$?"

Report every distinct deprecation, where it originates, and whether it is ours or a dependency's. A
dependency deprecation matters most — it is next upgrade's breakage.

## 4. Task 4 — Deployment hardening

Review and fix `uwsgi/uwsgi.ini`, then write `docs/deployment.md`:

- **Process model:** `workers`, `threads`, `master`, `harakiri`, `max-requests` — and the interaction with
  the single scheduler from prompt 15. Verify `max-requests` recycling cannot orphan a scheduler child.
- **Privileges:** does uwsgi drop to a non-root user? Is the app directory writable by it? It must **not**
  be — that, combined with the `tar.extractall()` finding from prompt 06, is how a breach becomes
  persistent. State the required permissions explicitly.
- **Static and media:** `STATIC_ROOT` + `collectstatic` working; `MEDIA_ROOT` **not** served directly;
  `backend/files/backups/` unreachable over HTTP. **Test that last one against a running server; do not
  assume it.**
- **Secrets:** an env-var manifest for everything Phase 1 externalised, including `BACKUP_ENCRYPTION_KEY`
  and its version list. Confirm `settings_local.py` is not needed on the server.
- **Logs:** rotation configured, writable by the app user, and no credentials in logs (prompt 05 §3.8).
- **Health:** add a read-only `GET /healthz` checking the DB, returning 200/503. This is **additive**, so it
  does not break the frozen contract — but say explicitly that you are adding it.
- **`check --deploy`:** make it pass for the production flavour, or list each remaining warning with a
  written justification. Do not silence warnings silently.

    cd ~/git/Azura-ELN/backend && DJANGO_SETTINGS_MODULE=backend.settings.prod .venv/bin/python manage.py check --deploy > .tmp/deploy-check.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && DJANGO_SETTINGS_MODULE=backend.settings.prod .venv/bin/python manage.py collectstatic --noinput; echo "exit=$?"
## 5. Task 5 — Operational runbooks

Consolidate what earlier prompts produced and fill the gaps. `docs/` must contain, and you must verify each
file exists and is internally consistent:

`migration-runbook.md` · `backup-rotation.md` · `backup-duplication.md` · `deployment.md` · `ledger.md` ·
`auth-flows.md` · `runsheet-states.md` · `schedule-jobs.md` · `scheduling-map.md` · `previous-id.md` ·
`step-name-column.md` · `api/shared.md` · `api/resources.md` · `api/runsheets.md` · `api/scheduling.md`.

Add anything missing, notably **`oncall.md`**: what to check when the scheduler does not run, when a
schedule looks wrong, and when a restore fails — and where the evidence lives for each
(`SchedulingEventLog`, `BackupEventLog`, log files, and the specific queries to run).

If `docs/api/scheduling.md` does not exist from prompt 15, write it now.

## 6. Task 6 — CI

Add a workflow (GitHub Actions unless the repo already uses something else — check for `.github/`) running:
`ruff check`, `ruff format --check`, `manage.py check`, `makemigrations --check --dry-run`, `pytest -q`.
It needs a PostgreSQL service container. `.gitignore` no longer excludes `migrations`, so the migration
check in CI is meaningful — that is the regression guard Phase 2 bought us.

Do not add a deploy step. **Do not add secrets to CI.**

## 7. Final verification matrix

Paste the real output of every command, then a summary table:

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q > .tmp/final-pytest.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check . > .tmp/final-ruff.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rnE '^\s*print\(' --include='*.py' --exclude-dir=.venv . | wc -l; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rnE 'except\s*:' --include='*.py' --exclude-dir=.venv . | wc -l; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rnE 'extractall\(\)|pickle\.load|django\.setup\(\)' --include='*.py' --exclude-dir=.venv .; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q --collect-only 2>&1 | tail -3; echo "exit=$?"

## 8. Report format

1. **`docs/ledger.md` in full.** This is the deliverable that matters most.
2. The consolidated contract-decision list, with your recommendation for each.
3. Ruff and mypy counts, before and after.
4. The deprecation table — ours versus third-party.
5. Deployment changes and the required filesystem permissions.
6. **Proof that `backend/files/backups/` is unreachable over HTTP**, from a live server.
7. `check --deploy` remaining warnings with justifications.
8. Tests added across the whole rebuild, and total suite runtime.
9. **Your honest assessment: is this safe to deploy?** What would you still want tested first?
