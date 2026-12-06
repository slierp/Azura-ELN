# 03 — Phase 2: Migration baseline

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Phases 0-1 (prompts 01-02) must be complete first: dependency manifests, `tests/`, the split
settings package and `manage.py check` exit 0. **On the current Linux checkout none of that
exists yet** (fresh clone of v1.34, 2026-12-06 — `00-CONTEXT.md` §9): verify before starting;
if prompts 01-02 have not been run here, run them first. Do only Phase 2.

## 0. Ground rules

- Shell is **bash** on Linux (POSIX conventions; no PowerShell). Where an exit code matters,
  append `; echo "exit=$?"` to the command and read it back. Non-zero means it failed, however
  tidy the output looks.
- The repo path is `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`). No spaces —
  paths do not need quoting. Activate the venv with `source .venv/bin/activate` if you prefer,
  but calling `.venv/bin/python` directly is equally fine.
- Anything printing more than ~40 lines: redirect with `> .tmp/X.log 2>&1` then read that file
  with the file-reader tool. Never dump whole logs. `mkdir -p .tmp` first; `rm -rf .tmp` last.
- **Ask me before:** `git push`/`reset`/`clean`; connecting to **any** database that is not
  `azura_scratch`; any `rm -rf` outside `.tmp`; adding a runtime dependency; changing any URL
  path, HTTP verb, or response field.
- **The HTTP API contract is frozen.**
- Read before you write. State your plan, then implement, then verify with real output.

## 1. The situation — read carefully, this is the riskiest phase

`.gitignore` contains the line `migrations`, which excludes **every** `migrations/` directory
in the repo. Two consequences:

1. Migration history was never committed.
2. There are **no migration files on this machine either** — a full recursive listing finds no
   `migrations/` directory in any app.

So the schema this project runs in production is real and populated, but **this repo cannot
reproduce it**. Everything below is about reconstructing it safely and finding out, honestly,
how far the reconstruction is from reality.

**The single most valuable thing you can do in this phase is obtain a schema-only dump of a
production database and diff it.** If you cannot reach one, say so plainly in the report and
mark every downstream conclusion as unverified. Do not present an unverified baseline as safe.

> **Historical note from the old Windows host** (prompt 02's session-log addendum): a previous
> Phase 2 run proved that `migrate` exits 0 while **silently skipping apps that have no
> `migrations/` package at all**, and `makemigrations --check --dry-run` exits 0 on that same
> vacuous state. None of that work exists on this Linux checkout. Respect the same guards:
> never sign Phase 2 off on `--check --dry-run` alone (§9), and assert the application tables
> actually exist after `migrate`.

## 2. Step 1 — Look for history before you generate anything

Run these and paste the real output:

    cd ~/git/Azura-ELN/backend && git log --all --oneline -- '*migrations*' > .tmp/mig-git.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && git stash list; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && git fsck --lost-found 2>&1 | head -40; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && find . -path ./.venv -prune -o -type d -name migrations -print; echo "exit=$?"

Also search the working tree outside the repo root if you can: any `.sql` dump, any `*.bak`,
any directory named like a deployment artefact. If you find **any** migration file or schema
dump, **stop and report before generating anything** — recovering real history beats
reconstructing it, and the fake-initial path depends on how much you recover.

## 3. Step 2 — Scratch database

The dev database server is **`192.168.2.25`** (PostgreSQL 18.6 — a different machine on the
LAN, 00-CONTEXT §2/§9) and it is **shared**: `localhostdb` (empty — no tables, no
`django_migrations`) and `postgres` live there. Create the throwaway database on that server
and point only the local dev flavour at it:

    PGPASSWORD=123 createdb -h 192.168.2.25 -U postgres azura_scratch
    # or: PGPASSWORD=123 psql -h 192.168.2.25 -U postgres -c "CREATE DATABASE azura_scratch;"

(`postgres` / `123` are the credentials still hard-coded in `settings.py`, verified working
against that server 2026-12-06; `psql` / `createdb` are on PATH on this host.) If the tools
are missing or the server is unreachable, report that and stop — do not guess at connection
details and do not fall back to touching an existing database. **Do not touch `localhostdb`
or `postgres`** — §0 already requires asking before connecting to anything that is not
`azura_scratch` — and drop `azura_scratch` when you are done: the server is shared.

Confirm which database you are about to hit before every write:

    cd ~/git/Azura-ELN/backend && DJANGO_SETTINGS_MODULE=backend.settings .venv/bin/python -c "from django.conf import settings; print(settings.DATABASES['default'])"
    # dev flavour is the default; print it and read it back

## 4. Step 3 — Generate initial migrations

Order matters because `AUTH_USER_MODEL = 'shared.User'`, and `resources`, `runsheets` and
`scheduling` all reference models across apps.

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations shared resources runsheets scheduling > .tmp/makemig.log 2>&1; echo "exit=$?"

Then read `.tmp/makemig.log`. Report:
- how many migrations were created, per app,
- every `shared` model that `resources` / `runsheets` / `scheduling` depend on,
- any FK that resolves to a model in an app with no migration yet.

If `makemigrations` fails, **fix the model definitions** — a model that cannot be migrated is
a real defect and must be reported, not papered over with `--empty` hacks.

Then:

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py migrate > .tmp/migrate.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py migrate --check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"

The last two must both exit **0**: schema fully migrated, and no model drift left unrepresented.
## 5. Step 4 — Un-ignore the migrations directory

Migrations are source code and must be tracked. Edit `.gitignore`:

- Remove or narrow the bare `migrations` line so that `**/migrations/*.py` is tracked.
- Keep ignoring the compiled artefacts: `**/migrations/*.pyc` and `__pycache__`.
- **Do not** accidentally un-ignore `backend/files/backups/*` or
  `backend/backend/settings_local.py`. After editing, run
  `git check-ignore -v backend/settings_local.py` and confirm it is still ignored, and confirm
  `backend/files/backups/` is still ignored.

Then `git status --short` and verify only migration files and `.gitignore` changed.

## 6. Step 5 — Diff against reality (do not skip this if a dump exists)

If you obtained a production schema dump in §2, produce a real comparison. The reliable way:

1. Restore the production schema into a second scratch database `azura_prodcopy`.
2. Write `scripts/schema_diff.py` that connects to both `azura_scratch` and `azura_prodcopy`
   through Django connections, introspects `information_schema.columns`,
   `information_schema.table_constraints`, `pg_indexes` and `information_schema.key_column_usage`,
   and prints:
   - tables present in prod but not in the generated schema, and vice versa,
   - columns present in one only,
   - columns present in both with **different data types or nullability**,
   - indexes/constraints in one only.
3. Redirect to `.tmp/schema-diff.log`, read it, and **summarise the drift in your report as a
   table**.

Interpretation guidance you must include in the report:

- Extra tables in prod that Django does not know about → legacy tables; decide keep or drop.
- Columns in prod but not in models → either dead columns, or **model fields that were removed
  and lost data**. This is the dangerous category.
- Differences in `id` type: the project sets `BigAutoField`, but a database created under
  Django 3.2 with a different `DEFAULT_AUTO_FIELD` will have `integer` identity columns where
  the new models want `bigint`. **Check every primary key explicitly** and call it out — this
  is the single most likely source of a broken `--fake-initial` deployment.

## 7. Step 6 — Deployment runbook for an existing production database

Write `docs/migration-runbook.md`. It must state, in this order:

1. Take a full `pg_dump` and confirm the dump is restorable. Non-negotiable.
2. Check the PostgreSQL server version — **Django 6.1 requires PostgreSQL 15+**. Record the
   command and what to do if the version is lower.
3. Record `SELECT max(id) FROM <table>;` for every table, so an identity-sequence problem after
   a `bigint` conversion is detectable.
4. Run `manage.py migrate --fake-initial` **only** if the §6 diff is clean or every difference
   has an explicit written resolution.
5. Immediately after, run `manage.py migrate` (unfaked) and `manage.py showmigrations` and
   capture both.
6. Smoke-test the API endpoints that touch each app.
7. Rollback: because `--fake-initial` rewrites `django_migrations`, a rollback means restoring
   the dump, not running `migrate <app> zero`. Say that explicitly.

**You must not run any of this against anything but `azura_scratch` in this session.**

## 8. Step 7 — Test harness integration

Update `tests/conftest.py` so `pytest` runs against a real test database:
- a `django_db`-capable configuration using `backend.settings.test`,
- one integration test `tests/test_migrations_baseline.py` that uses `django_db` to create one
  row of every model in all four apps and reads it back. This catches FK and `default_auto_field`
  problems immediately.

If a model cannot be instantiated with minimal arguments, that is a finding — report the list.

## 9. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py migrate --check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py showmigrations > .tmp/showmig.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && git status --short; echo "exit=$?"

First two exit 0 — necessary but **not sufficient** (see §1's historical note): confirm
`showmigrations` shows `[X]` for all four apps and that the application tables (`shared_user`
included) actually exist in the scratch database. pytest green including the new baseline test.
`git status` shows migrations, `.gitignore`, `docs/`, `tests/` and nothing surprising.

## 10. Report format

1. **Did any real migration history or schema dump exist?** Yes/no, with the evidence.
2. Migrations generated: count per app, and the dependency order.
3. **Schema drift table** if you could compare — or an explicit statement that you could not
   and therefore the baseline is unverified.
4. Every primary-key type mismatch found or suspected.
5. `.gitignore` change, plus proof `settings_local.py` and `backend/files/backups/` are still ignored.
6. pytest output.
7. **Your recommendation to me** for how to deploy this to the real database, in one paragraph,
   stating the residual risk honestly.
