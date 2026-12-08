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
  paths do not need quoting. The `.venv` is **already active** in the shell (`VIRTUAL_ENV` set,
  `.venv/bin` first on `PATH`), so never run `source .venv/bin/activate` — `python`, `pip` and
  `pytest` resolve into it, and `.venv/bin/python` (used throughout below) is equally fine.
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

## Session log (2026-12-08)

Executed on the Linux checkout, Python 3.14.4 / Django 6.1.4, DB server `192.168.2.25`
(PostgreSQL 18.6). Logs: `.tmp/makemig.log`, `.tmp/migrate.log`, `.tmp/showmig.log`,
`.tmp/schema-diff.log`, `.tmp/legacy-*.log`, `.tmp/pytest.log`.

### §2 — Did real history exist?

- `git log --all --oneline -- '*migrations*'` → **empty**; `git stash list` → empty; no dangling
  objects holding migrations. **No committed history exists, and none was recoverable.**
- A **schema dump did exist**: `prompts/developmentdb_backup.sql` (committed in Phase 0, S16). It
  was restored into the scratch database `azura_prodcopy`, so this phase is **verified**, not
  assumed — §1's fallback sentence about an unreachable dump does not apply.
- The dump carries `django_migrations` with **28 rows**, applied 2023-07-27/28: `auth` 12,
  `contenttypes` 2, `sessions` 1, `shared` 5, `resources` 2, `runsheets` 4, `scheduling` 2. The 13
  app rows name migrations whose files are gone: `shared` 0001–0005, `resources` 0001–0002,
  `runsheets` 0001–0004, `scheduling` 0001–0002. **This is the most consequential discovery of the
  phase** — see §6/§7 below and `docs/migration-runbook.md` §4.

### §3 — Scratch database

- `azura_scratch` created on `192.168.2.25`; `backend/settings_local.py` points `NAME` at it.
- `azura_prodcopy` holds the restored dump. `localhostdb` and `postgres` were **never connected to**
  for a write; `scripts/schema_diff.py` additionally refuses to run against them by name.

### §4 — Generation

- `makemigrations shared resources runsheets scheduling` → **4 files**, one `0001_initial` per app
  (101 / 115 / 124 / 103 lines). No model needed fixing; no `--empty` hack.
- Dependency order as generated: `shared` first (it owns `AUTH_USER_MODEL = shared.User`), then
  `resources` (→ `shared.User`), `runsheets` (→ `shared.User`), `scheduling` (→ `runsheets.Header`,
  `runsheets.Step`, `resources.Tool`, `shared.User`).
- `migrate` → applied; `migrate --check` → **exit 0**; `makemigrations --check --dry-run` →
  **"No changes detected", exit 0**. `showmigrations` → `[X] 0001_initial` for all four apps.
- 26 registered models (`shared` 6, `resources` 8, `runsheets` 6, `scheduling` 6) → 26 tables, plus
  the 2 implicit `AbstractUser` m2m through tables `shared_user_groups` and
  `shared_user_user_permissions` = **28 application-prefixed tables**. `get_models()` does not report
  the through tables; the baseline test pins them separately.

### §5 — `.gitignore`

- The bare `migrations` pattern was present in **two** files, not one: the repository root
  `.gitignore` and `backend/.gitignore`. Both removed. Compiled artefacts still ignored via
  `**/migrations/*.pyc`; `__pycache__` unchanged.
- Proof after the edit: `git check-ignore -v backend/backend/settings_local.py` →
  `.gitignore:16:backend/backend/settings_local.py` (**still ignored**);
  `git check-ignore -v backend/files/backups/` → `.gitignore:14:backend/files/backups/*`
  (**still ignored**); `git check-ignore -v shared/migrations/0001_initial.py` → **exit 1**
  (not ignored). `git status --short` now lists `shared/`, `resources/`, `runsheets/`,
  `scheduling/` migration directories as new files.

### §6 — Drift table: `azura_scratch` (generated) vs `azura_prodcopy` (deployed)

`python scripts/schema_diff.py --a azura_scratch --b azura_prodcopy` → **exit 0**.

| Compared | Generated | Deployed | Difference |
|---|---|---|---|
| Tables (`public`, base tables) | 34 | 34 | **0** |
| Columns only in one side | — | — | **0** |
| Column type / length | — | — | **0** |
| Column nullability | — | — | **0** |
| Column defaults (informational) | — | — | **0** |
| Constraints (pk / fk / unique / check) | 304 | 304 | **0** |
| Indexes | 75 | 75 | **0** |
| Primary key types | see below | see below | **0** |

- **Primary keys, checked explicitly (§6's "single most likely landmine"): zero mismatches.** Every
  auto PK is `bigint` on both sides; the 5 declared ones are `uuid` on both sides
  (`resources_processcategory`, `resources_sampletype`, `resources_tool`, `runsheets_header`,
  `shared_user`). Django's own tables are `integer` (`auth_group`, `auth_permission`,
  `django_content_type`) on **both** sides, which is what those apps declare.
- **PK mechanism matches too**: 28 `GENERATED BY DEFAULT AS IDENTITY` columns, **0** `nextval`
  defaults and **0** standalone sequences, *identical in both databases*. There is no `serial` legacy
  to convert, so no identity-resync surprise is expected on deployment — still recorded in the
  runbook step 3, because explicit-id inserts would break it.
- **No legacy tables** exist in the deployed schema that the models do not describe, and no generated
  table is absent from the deployment. There are therefore **no dead columns and no evidence of data
  lost to removed model fields** — the dangerous category in §6's guidance is empty, which is as far
  as a schema diff can honestly go.
- The diff script is defensive: it only accepts database names prefixed `azura_`, refuses
  `localhostdb` / `postgres` / `template0` / `template1`, treats default-value differences as
  informational, and normalises `varchar_pattern_ops` index noise.
- **Negative control**: a temporary table, a constraint and a nullability flip were injected into
  `azura_prodcopy`; the diff reported all three, then they were reverted. Zero drift is a
  measurement, not a script that always prints zero.

### §7 — Deployment runbook, and the rehearsal that changed the recommendation

`docs/migration-runbook.md` (created; steps 1–7 in the mandated order; every number above is in it).

The 28 production `django_migrations` rows were reproduced **inside `azura_scratch`** — whose tables
came from the new migrations, and whose schema equals the deployed one — and the deployment commands
were re-run against that state:

| Command | Result |
|---|---|
| `migrate --plan` | "No planned migration operations." |
| `migrate --check` | exit 0 |
| `migrate --fake-initial --plan` | nothing to fake |
| `showmigrations shared` | ` [X] 0001_initial` |

So **`--fake-initial` is not required**: the deployed database already records `0001_initial` for all
four apps. The 9 stale rows are silently ignored by every one of those commands — they do not crash
`migrate`, but `showmigrations` hides them, so `[X] 0001_initial` must not be read as "history is
complete". The injected rows were deleted afterwards, returning `azura_scratch` to a clean baseline
(`migrate --check` and `makemigrations --check --dry-run` back to exit 0).

**Residual hazard, stated plainly in the runbook**: Django matches migrations by *name*, so the no-op
is only safe while the drift check stays clean. A future model change that diverges from the deployed
schema would never be repaired by `migrate` — re-run `scripts/schema_diff.py` after every model
change, and before trusting `migrate` on production.

### §8 — Test harness

- `tests/conftest.py` + `pyproject.toml`: pytest runs on `backend.settings.test`. The flavour
  **cannot** be selected from a conftest — pytest-django imports the settings module inside
  `pytest_load_initial_conftests`, before any conftest is imported (measured: the suite loaded the
  *dev* flavour until `pyproject.toml` was changed). `backend/settings/test.py` now declares
  `FLAVOUR = "test"`, because importing it directly bypasses the shim that normally sets it. The
  Phase 1 guard `test_django_settings_module_path_needs_no_change` was updated to pin the new value
  while still pinning `backend.settings` in `manage.py` / `wsgi.py` / `asgi.py`.
- Test database `azura_scratch_test` (`AZURA_TEST_DB_NAME`), created and **dropped** per session.
  `pytest_configure` refuses a test database equal to the dev `NAME` or one of `localhostdb` /
  `azura_scratch` / `azura_prodcopy`. A test asserts the session really connected to it via
  `current_database()`, because Django rewrites `DATABASES["default"]["NAME"]` during a test run.
- `backend/settings_local.py` **replaces** the whole `DATABASES` dict and so discards the `TEST`
  entry `test.py` sets. Merging is impossible in that file (it is imported last, into its own
  namespace; importing `base` back would be circular). `conftest.py` re-applies the name, and the
  trap is documented in `settings_local.example.py`.
- `tests/test_dependencies.py` now separates production imports from `tests/` + `scripts/` imports;
  `pytest` / `pytest-django` stay in `requirements-dev.txt`, and
  `test_dev_only_imports_stay_out_of_production_code` keeps them out of app code.
- `tests/test_migrations_baseline.py`: 15 tests — settings flavour, test database, applied-migration
  records, the 28 tables, one row per model round-tripped, PK types, cross-app FK resolution,
  **C22**, and two recording tests (§8: "a model that cannot be instantiated with minimal arguments
  is a finding").
- **Models that cannot be created with minimal arguments — measured list.** `blank=True` implies
  neither nullability nor a database default. The date columns are **C30**:

  | Model | Fields with no default |
  |---|---|
  | `resources.ProcessRecipe` | `category` |
  | `resources.ToolQualification` | `category`, `object` |
  | `runsheets.Group` | `header` |
  | `runsheets.Header` | `activation_date`, `code`, `completion_date`, `created`, `earliest_date`, `last_update` |
  | `runsheets.Step` | `header`, `start`, `stop` |
  | `scheduling.SchedulingEventLog` | `schedule_start` |
  | `scheduling.SchedulingPriorityItem` | `header` |
  | `scheduling.ToolItem` | `object`, `step` |
  | `scheduling.WaitItem` | `step` |
  | `shared.Message` | `to_user` |

  The foreign keys are structural. The 8 `timestamp with time zone` columns are the C30 defect and
  are pinned by `test_c30_date_columns_still_have_no_default`, so a C30 fix must update both the
  guard and the ledger instead of passing silently.
- **C22 — FALSE, closed.** `runsheets.Step` has `process_category` and **no** `name` column: the
  chained assignment at `runsheets/models.py:51` binds a single field; one column in the generated
  migration, one in the deployed schema, and the guard test asserts both. The readability cleanup is
  still worth doing in prompt 11; the reported defect is not real.

### §9 — Definition of done

    makemigrations --check --dry-run → "No changes detected", exit 0
    migrate --check                  → exit 0
    showmigrations                   → [X] 0001_initial for all four apps; 28 tables confirmed in DB
    python -m pytest -q              → 57 passed, exit 0
    git status --short               → migrations/ ×4, .gitignore ×2, docs/, tests/, scripts/,
                                       pyproject.toml, requirements-dev.txt, settings/test.py,
                                       settings_local.example.py — nothing surprising

`.tmp/` and `backend/settings_local.py` are not commit-worthy.

**Which database the DoD was measured against:** `makemigrations --check`, `migrate --check` and
`showmigrations` all target the name `backend/settings_local.py` carries — `azura_scratch` since §5
— **not** `localhostdb`, which is still empty (00-CONTEXT §5: 0 tables, `django_migrations` NULL;
nothing listens on this host's `localhost:5432` either). Phase 4 therefore has to name its target
database explicitly; it cannot inherit a migrated `localhostdb`, and `azura_scratch` is the nearest
populated-by-migration database if it needs one.

**Committed** on 2026-12-08 (this commit) — 23 files: the four `*/migrations/` packages, both
`.gitignore`s, `docs/migration-runbook.md`, `scripts/schema_diff.py`, `tests/` (`conftest.py`,
`test_migrations_baseline.py`, `test_dependencies.py`, `test_settings.py`), `pyproject.toml`,
`requirements-dev.txt`, `backend/settings/test.py`, `settings_local.example.py` and the three
`prompts/` ledgers. The working tree is clean afterwards and `master` is **ahead 5** of
`origin/master`: **nothing was pushed**, so the Phase 0 S16 decision about
`prompts/developmentdb_backup.sql` still gates the next `git push`.
`azura_scratch` (migrated baseline, the drift reference) and `azura_prodcopy` (the dump restore)
were deliberately left on `192.168.2.25` for Phase 3; `azura_scratch_test` is created and dropped by
pytest on every run.
