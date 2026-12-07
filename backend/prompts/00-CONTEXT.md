# 00 — Project Context (read this; it is referenced by every other prompt)

This is the single source of truth about the codebase. Other prompts inline a copy of the
parts they need, but this file holds the complete version. Keep it updated.

---

## 1. What this project is

**Azura ELN** is an electronic lab notebook. This repo is the **backend only**: Django +
Django REST Framework serving a JSON API to an Angular frontend that lives in a separate
repo and **will not change**.

Four Django apps:

| App | Lines | What it owns |
|---|---|---|
| `shared` | ~2,440 | auth, users, verification tokens, email, backup, file storage, base models, pagination |
| `resources` | ~1,870 | tools, operators, process categories, qualifications, prefixes |
| `runsheets` | ~2,390 | experiment headers, groups, steps, tool/wait items, utilization |
| `scheduling` | ~3,360 | schedule settings, background scheduling worker, schedule items, feed |

`backend/` holds settings/urls/wsgi/asgi. `cython/` holds an optional compiled build.
`uwsgi/` holds the deploy config. `shared/html/` holds 5 email templates.

**Total ~10,000 lines of application code, zero real tests** (the four `tests.py` files are
the 3-line Django stub).

## 2. Environment facts (updated 2026-12-06 — migrated from Windows to Linux)

- Linux (Ubuntu-based, kernel 7.0.0-43-generic, x86_64), bash 5.3. No PowerShell; use POSIX
  shell conventions — activate the venv with `source .venv/bin/activate`, not
  `.venv\Scripts\Activate.ps1`.
- Repo path: `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`). No spaces —
  paths no longer need quoting.
- Python 3.14.4 (`/usr/bin/python3.14`); venv `.venv` in repo root, freshly created on this
  Linux host. It currently contains **only** `Django 6.1.4`, `asgiref 3.13.0`,
  `sqlparse 0.6.1`, `pip 25.1.1`.
- **No `requirements.txt` or any dependency manifest exists.** Dependencies are only
  discoverable from imports. Full third-party list imported by the code: `pandas`, `numpy`,
  `cryptography`, `PyJWT` (`jwt`), `djangorestframework` (`rest_framework`), `pyotp`,
  `django_ical`, `APScheduler` (`apscheduler`), `six`, `line_profiler` (`cython` /
  `setuptools` are optional-build only). **None of these are installed in the new venv yet** —
  until they are, the app cannot even be imported.
  > **Superseded 2026-12-07** (see the Phase 0 and Phase 0-audit entries in §9). Three
  > corrections: (a) `line_profiler` has **zero** imports — it appears only inside a
  > `"""…"""` block at `scheduling/utils.py:9`; `Cython` is **not** optional-build, it is
  > imported unconditionally at `scheduling/utils_mixin.py:17`; (b) imports are not the whole
  > story — `django-cors-headers`, the PostgreSQL driver and `Pillow` are runtime
  > requirements with no `import` statement anywhere (B10); (c) the venv now has every
  > pinned runtime dependency installed.
- **No migration files are tracked.** `.gitignore` line `migrations` excludes every
  `migrations/` directory. Any migration history exists only on whatever machine created it
  (the old Windows host or a prod server — see §8).
- Git state: fresh clone of the open-source release **v1.34** (`master` @ `6d94286`, tracking
  `origin/master`); `prompts/` is the only untracked addition. This checkout has **no**
  `tests/`, no `docs/`, no `backend/files/`, no `backend/settings_local.py`.
- Database engine intended: PostgreSQL. Django 6.1 requires **PostgreSQL 15+**. The dev
  database server is **`192.168.2.25:5432`** — a different machine on the LAN (this host is
  192.168.2.5), running **PostgreSQL 18.6** (Ubuntu build); verified reachable 2026-12-06.
  Database **`localhostdb` already exists there but is empty**: 0 tables in `public`, no
  `django_migrations` — no migrations have ever been applied to it. The credentials
  hard-coded in `settings.py` (`postgres` / `123`) are accepted by that server. Encoding
  UTF8, collation `en_US.UTF-8` — no CP1252 surprises for ordering-sensitive or golden-file
  tests. `settings.py` still points at host `localhost`; prompt 02 externalises the
  connection and its `settings_local.py` must set the host to `192.168.2.25`. A local
  PostgreSQL 18.6 also runs on this machine but is **not** the target.

## 3. `.gitignore` contents (relevant)

```
.vs  *.pyc  *.pyo  __pycache__  .mypy_cache
migrations                          <-- ALL migration dirs are untracked
backend/files/backups/*
backend/files/profile_pictures/*
backend/backend/settings_local.py   <-- local settings file is expected but never imported
build  dist  .angular
```

Note: `.venv` is **not** in the repo `.gitignore` (an earlier revision of this doc claimed it
was). It is excluded by the `.gitignore` file `venv` generates inside `.venv/` itself —
`git status --ignored` shows `!! .venv/`.

Two consequences: (a) migrations must be reconstructed or recovered, (b) `settings_local.py`
is a convention the settings module does not actually implement yet — Phase 1 fixes that.

## 4. Frozen API contract

The following are **contract**. Changing any of them breaks the frontend.

- All URL paths in `backend/urls.py`, `shared/urls.py`, `resources/urls.py`,
  `runsheets/urls.py`, `scheduling/urls.py`.
- **HTTP verbs, including the non-standard ones.** Several read operations are `PUT`, and
  several deletes are `PUT` with a body. These are deliberate; do not "correct" them to
  GET/DELETE.
- JSON response shapes — key names, nesting, casing, the pagination envelope.
- Cookie and header names, including the auth token transport.
- Status codes, including non-2xx used as meaningful signals to the frontend.

**Before touching any view, list every endpoint it serves and the shape it returns.** If you
cannot prove the shape is preserved, do not change the view.

## 5. Repo map with sizes

```
manage.py                          22
backend/settings.py               168    <-- single flat settings file, Phase 1 splits it
backend/urls.py                    25
backend/wsgi.py / asgi.py         16/16
shared/views.py                   712    shared/assistant.py        296
shared/serializers.py             275    shared/services.py         285
shared/tools.py                   428    shared/models.py            66
shared/utils.py                    18    shared/urls.py             45
resources/views.py                739    resources/services.py      344
resources/assistant.py            252    resources/serializers.py   114
resources/models.py                77    resources/urls.py          43
runsheets/views.py               1288    runsheets/services.py      312
runsheets/assistant.py            214    runsheets/utils.py         200
runsheets/serializers.py          123    runsheets/models.py        103
runsheets/urls.py                  38
scheduling/utils.py              1640    scheduling/views.py        687   <-- largest app file
scheduling/utils_mixin.py         655    scheduling/data.py         462   <-- static tz tables
scheduling/services.py            245    scheduling/models.py       116
scheduling/mule.py                153    scheduling/serializers.py   85
scheduling/urls.py                 24
cython/setup.py                    53
uwsgi/uwsgi.ini                    --
mypy.cfg / mypy.build.cfg          --
```

Line counts were recorded on the old Windows host and are consistently **1 higher** than
`wc -l` on this Linux checkout (e.g. `shared/views.py` is 711 here, listed as 712;
`backend/settings.py` is 167 vs 168). Treat every count above as ±1.

## 6. Defect ledger

Severity: **B**locks running · **C**orrectness · **S**ecurity · **Q**uality/maintainability

> **State of this checkout (2026-12-06):** this Linux repo is a **fresh clone of v1.34** and
> every defect below is **present in this checkout** — verified: no `tests/`, no `docs/`,
> no `shared/backup.py`, and the §6.1 blockers (B1–B9) are all still in the source. Prompts
> 01–19 prescribe the fix work.
>
> **State after Phase 1 (2026-12-07):** **B1–B5 and B7 are closed**, and B6 is closed for the three
> scheduling modules that needed it — `backend/settings.py` is now the `backend/settings/` package,
> secrets are out of tracked source, and no module queries the DB at import time. Measurement
> downgraded four of the six claims: **B4 was the only one that actually stopped `manage.py check`**,
> while B1 (the `postgresql_psycopg2` alias is still rewritten at `django/db/utils.py:112`), B2
> (`USE_L10N` is inert, it does not raise), B3 and B5 (inert no-op app entries) never broke anything.
> B8/B10 are closed (Phase 0); B9 stays open for Phase 2. S1/S3/S11 no longer have values in tracked
> code — they live in the untracked `backend/settings_local.py` or `AZURA_*` environment variables.
> Full measurements in §9.

### 6.1 Blocks the app from starting (all in Phase 1/2)

| ID | Location | Defect |
|---|---|---|
| B1 | `backend/settings.py` `DATABASES` | Engine `django.db.backends.postgresql_psycopg2` — **alias removed in Django 6.0**. Must be `django.db.backends.postgresql`. |
| B2 | `backend/settings.py` | `USE_L10N = True` — setting removed; raises in Django 6.x. |
| B3 | `backend/settings.py` `INSTALLED_APPS` | `'multiprocessing'` is not a Django app; `AppConfig.create` fails on it. |
| B4 | `backend/settings.py` `INSTALLED_APPS` | `'django_filters'` listed but not installed and never used in code. |
| B5 | `backend/settings.py` `INSTALLED_APPS` | `'django.contrib.postgres'` listed but no contrib.postgres fields/indexes used. |
| B6 | `scheduling/utils.py:1-2`, `utils_mixin.py:1-2`, `services.py` | `import django; django.setup()` **at module import time**. Breaks under any WSGI/ASGI/management command and risks app-registry recursion. |
| B7 | `scheduling/views.py` | Module-level code performs **database queries at import time**. Fails before the DB is ready and makes `manage.py check` unreliable. |
| B8 | repo root | No dependency manifest → nothing is reproducible, no install, no CI. |
| B9 | repo | No migration files → `migrate` builds nothing; no schema can be created from a clone. |
| B10 | `requirements.in` / `requirements.txt` | **Found by the 2026-12-07 audit of prompt 01.** The AST-only inventory (prompt 01 §3.1) could not see three hard runtime requirements, so a clean `pip install -r requirements.txt` still could not start the app: `django-cors-headers` (`settings.py:60` `INSTALLED_APPS` + `:73` `MIDDLEWARE`, dotted-path strings that are never imported — `AppConfig.create` died with `ModuleNotFoundError: No module named 'corsheaders'`), the PostgreSQL DB-API driver (`settings.py:107` `ENGINE` → Django raises `ImproperlyConfigured: Error loading psycopg2 or psycopg module`), and `Pillow` (`shared/models.py:18` `models.ImageField`, which DRF validates through Django's `forms.ImageField` → `from PIL import Image`, and which `check` fails as `fields.E210`). **Closed 2026-12-07**: all three declared and pinned; regression guards `test_every_installed_app_and_middleware_is_declared`, `test_database_engine_driver_is_declared`, `test_imagefield_use_declares_pillow` added to `tests/test_dependencies.py`. See §9. |

### 6.2 Security

| ID | Location | Defect |
|---|---|---|
| S1 | `backend/settings.py` | `SECRET_KEY` hard-coded. |
| S2 | `backend/settings.py` | `DEBUG = True` and `ALLOWED_HOSTS = []`. |
| S3 | `backend/settings.py` | Database password hard-coded in plaintext. |
| S4 | `shared/` auth | Email verification / password-reset tokens: verify entropy, expiry, single-use invalidation, constant-time comparison. |
| S5 | profile picture upload | Path built from user-supplied filename without sanitisation → path traversal; stored under a web-servable path. |
| S6 | `scheduling` `/feed` | Returns schedule data with **insufficient authentication / ownership scoping**. |
| S7 | broad `except:` across all apps | Swallows auth and integrity errors, hides attacks, corrupts the audit trail. |
| S8 | `uwsgi/uwsgi.ini` | Review `harakiri`, `vacuum`, `chmod`, privileges, and static-file serving assumptions. |
| **S9** | `shared/views.py:369-375, 456-465` | **CRITICAL — forgeable 2FA handoff token.** The `user_id` blob passed from `LoginView` to `LoginOTPView` is Fernet-encrypted with a key derived from `year + month + day`. Keyspace is ~100 values and today's key is computable from the source. Anyone can mint a blob for any user UUID, reducing `LoginOTPView` to a **pure TOTP oracle** with no attempt limit, no lockout and no consumed-token tracking → full authentication bypass. Also uncaught `InvalidToken` → 500, and `getattr(user,'is_staff')` on a `None` user → 500. Prompt 05 §3.0. |
| **S10** | `shared/assistant.py:234`, `resources/assistant.py:97`, `runsheets/assistant.py:97` | **CRITICAL — `tar.extractall()` with no `filter=` on an uploaded archive.** On Python 3.12 the default is `fully_trusted`, so `..` members, absolute paths and symlinks let a client-supplied tar write anywhere the uwsgi user can write, including the source tree → code execution. Prompt 06 §1.1. |
| **S11** | `shared/assistant.py:24,38` + `settings.BACKUP_ENCRYPTION_KEY` | Backup "encryption" key is `670019062215440` — a ~50-bit static integer hard-coded in a tracked file, with no salt or stretching, and derived as `base64.b64encode(key.to_bytes(32,'big'))` (not url-safe; a naive rotation breaks `Fernet()`). Combined with S12, a captured backup is a full disclosure of every user **including TOTP seeds**. Prompt 06 §1.3. |
| **S12** | `shared/assistant.py:257`, `resources/assistant.py:120-223` | **`pickle.load()` on decrypted backup content.** The payload is plain `serializer.data`, so pickle buys nothing and adds an RCE primitive for anyone holding the key. Prompt 06 §1.2. |
| **S13** | `scheduling/views.py:638-643`, `shared/models.py:47` | iCal feed is a single global plaintext password, compared with `==`, arriving as a **query parameter** (so it lands in access logs and `Referer`), cached at process import, and empty is its default value — determine whether empty means "allow all". Prompt 18 §1. |
| **S14** | `shared/views.py:263-324` | JWT HS256 with no revocation: logout clears cookies only, so a stolen access token survives logout and password change. `AutoLoginView` decodes with `verify_exp=False` and re-checks manually. |
| **S15** | `shared/urls.py:34` + `shared/tools.py:422` | `files/profile_pictures/<str:path>` — `<str:path>` admits `..`; if joined onto `MEDIA_ROOT` the traversal target of interest is `backups/`. Prompt 07 §1. |
| **S16** | `prompts/developmentdb_backup.sql`, committed in `a0746db` (Phase 0) | **A real `pg_dump` is now in git.** One `shared_user` row — superuser `root` / `info@azura-eln.com` with a `pbkdf2_sha256$870000$…` hash (`otp_base32` is `NULL`, `shared_globals.ical_password` empty) — plus dev datasets for every app table and the full `django_migrations` history. `origin` is `https://github.com/slierp/Azura-ELN.git` and `a0746db` is **local only** (`master` ahead 1), so nothing is published yet — but the next `git push` publishes it. Decide before pushing: drop the file, or keep it as Phase 2 evidence with `shared_user` redacted. §9 has the details. |

### 6.3 Correctness

| ID | Location | Defect |
|---|---|---|
| C1 | `resources/views.py` `RestrictedCategoriesMixin` (~L142-174) | Category restriction **does not correctly cascade to grandchildren**. A user restricted to a parent can still reach sub-sub-categories, or is over-restricted. Needs a real recursive tree walk, verified with a 3-level fixture. |
| C2 | `resources/views.py` `get_prefix_list` (~L10-24) | Prefix allocation: check for races producing duplicate prefixes and for behaviour when the sequence is exhausted. |
| C3 | multi-app | Multi-step writes (header → groups → steps → items) are **not wrapped in `transaction.atomic()`**. Partial failure leaves orphaned rows. |
| C4 | `runsheets/views.py` | N+1 patterns in list endpoints; per-row queries inside loops. |
| C5 | `scheduling/utils.py` `get_category_tree` (L1577) | `self.categories.copy()` of the whole frame **per step**; `.item()` raises `ValueError` if the name matches >1 category; silently returns `[]` for an unknown category name, making a step unschedulable with no diagnostic. |
| C6 | `scheduling/utils.py` `process_resource_availability` (L738) | `availability_set` is bound only inside an earlier `if len(resources):` block but referenced at L777 → `UnboundLocalError` risk. `relevant_resources` leaks between the weekday and business-hours passes. |
| C7 | `scheduling/utils.py` L996, L1003 | `all_steps['operator_stop'].str.len()` — `.str` accessor on a nullable column; fails or silently misbehaves depending on dtype. |
| C8 | `scheduling/utils.py` L862-866 | `steps['tool'] & steps['tool_needed']` assumes both non-null booleans; nullable DB columns propagate `None` and break the truth tests downstream in the mixin. |
| C9 | `scheduling/utils.py` L957-959 | `no_batches = amount / batch_size` then `fillna(0)` then `ceil`. A `batch_size` of 0 yields `inf`, not NaN, so the divide-by-zero guard does not fire. |
| C10 | `scheduling/utils_mixin.py` L302 | `np.where(resource_lock[:,1] == first_index)[0][0]` — bare `[0]` on a possibly-empty result → `IndexError` inside the scheduling hot loop. Same pattern at L607, L611, L639, L643. |
| C11 | `scheduling/utils_mixin.py` L276-287 | `resource_load_np` / `resource_ids_np` etc. assigned only via `if not resource_type: ... else:` with no initialisation — a future third type silently reuses the wrong arrays. |
| C12 | `scheduling/utils_mixin.py` L127 | `np.ceil(timedelta / timedelta).item()` then `int()` — float rounding can add one spurious interval. Needs epsilon, or integer-minutes arithmetic throughout. |
| C13 | `scheduling/utils_mixin.py` L227 / L254 | `all_steps_np[step_index + 1 : last_step_in_sheet, ...]` — **off-by-one**: the final step of the sheet is excluded from both the block and the unblock, so it can stay blocked forever. |
| C14 | `scheduling/utils_mixin.py` L629 | `time_remaining == timedelta(0)` exact equality to detect completion; should be `<= timedelta(0)`. |
| C15 | `scheduling/utils_mixin.py` L342 | Copies the entire resource-load array **per step per chain check** — O(n²) memory churn in the hot loop. |
| C16 | `scheduling/utils.py` `run` / `run_scheduling` | Worker is a `multiprocessing.Process` subclass held in a **module-level singleton**. Under multi-worker uwsgi each worker spawns its own; restart and double-start are unguarded. |
| C17 | `scheduling/mule.py` | A separate uwsgi mule also runs scheduling — confirm whether the mule **and** the in-process singleton can run concurrently and double-schedule. |
| C18 | backup models/views | **Duplicated across `shared` and `runsheets`** — two code paths over one schema, and they have already drifted. |
| C19 | `shared/utils.py` (18 lines) | Nearly empty; helpers are scattered across `tools.py` / `services.py` / `assistant.py`, producing copy-paste divergence. |
| C20 | everywhere | `print()` in request paths instead of logging. **28 occurrences repo-wide.** |
| **C21** | `runsheets/views.py:998,1042`; `runsheets/utils.py:77` | **Double-decode of `JSONField` values.** `json.loads(step_instance.notes)` and `pd.read_json(stop_groups)` — Django already deserialises `JSONField`. Either the paths are dead, or writers store a JSON *string* inside the JSON column. Same bug class in both places; resolve once. Prompts 13 §1, 14 §2. |
| **C22** | `runsheets/models.py:52` | `process_category = name = models.CharField(blank=True, max_length=16)` — a **chained assignment**, not a comment. **The predicted consequence is FALSE** (measured Phase 2): `Step` has **no** `name` column, because `Field.set_attributes_from_name` does `self.name = self.name or name` and the field keeps its first binding. Downgraded to a readability defect; still worth cleaning up. See §9.23.3 and `test_step_has_no_stray_name_column_defect_c22_is_false`. Prompt 11 §3. |
| **C23** | `scheduling/utils_mixin.py:296-300` | `np.intersect1d` returns **sorted** values, so `available_and_qualified[0]` picks the lexicographically smallest **UUID**. Which tool a lab gets is decided by random bytes, not by `Tool.previous_id` or name. Prompt 16 §5. |
| **C24** | `scheduling/utils.py:1007` | `all_steps['duration'].dt.ceil('15 min')` — interval rounding hard-coded to 15 minutes while the interval itself comes from settings; a non-15-minute interval produces schedules that do not tile the grid. Prompt 16 §3. |
| **C25** | `shared/services.py:94-96,155-157` (+ resources, runsheets) | **Delete-before-save**: `instance.users.delete()` then `serializer.save()` — a failed save leaves the user with **no backup at all**. Compounded by temp files created in the process CWD (`temp01.pickle`, `glob.glob("temp*.pickle")`) which **collide across uwsgi workers**. Prompt 06 §3.1-3.2. |
| **C26** | `scheduling/models.py:83-97` | `AbstractItem.save()` and `.delete()` each run `ScheduleCreationSettings.objects.get(pk=1).save(...)` in `try/except: pass` — one extra SELECT+UPDATE **per item row**, and a scheduling run writes thousands. Prompt 15 §6, 18 §2.7. |
| **C27** | `runsheets/utils.py:72-82,127` | One `try/except: pass` wraps the whole sample-amount loop, so a single bad row silently zeroes `amount` for every remaining row of a cost/utilisation report. And `to_csv()` uses `os.linesep`, so the CSV byte stream differs between Windows and Linux (this host is now Linux: `os.linesep` is `\n`). Prompt 14 §1-2. |
| **C28** | `runsheets/utils.py:151-200` vs `scheduling/utils.py:802-1046` | **Two divergent implementations of group selection.** `GroupsWorker` returns `[]` for `selection_method == 0` while the scheduler treats 0 as "all groups"; and both share a `range(first, last)` off-by-one for method 4 that drops the last selected group. Prompt 14 §5, 16 §6.9. |
| **C29** | `runsheets/utils.py:138-149` | `timezone.split('/')[1]` then `globe_area + '/' + zone` — for `America/Argentina/Buenos_Aires` this rebuilds `America/Argentina`, which is not a valid zone → `ZoneInfo` raises. Out-of-range `globe_area` / `timezone` indices raise an uncaught `IndexError`. Prompt 14 §3. |
| **C30** | `runsheets/models.py:17-24, 61-62` | Seven `DateTimeField(blank=True)` with the `auto_now*` args commented out and **no `null=True`, no default** — `blank` only relaxes validation. Determine what is actually written when the client omits them, and whether sentinel `0001-01-01` dates leak into `earliest_date` (scheduler) and utilisation ranges. Prompt 11 §4. |
| **C31** | `resources/models.py:55-57` | `ToolQualification` has **no uniqueness constraint** on `(category_id, object_id)`, so duplicates are creatable and `get_qualified_resources` then returns a resource twice. Prompt 10 §2. |
| **C32** | `resources/views.py:10-24` | `get_prefix_list` indexes `alphabet[i]` (A–Z, 26 entries) with bit position; `PositiveIntegerField` allows bits up to 30, so bit 26+ raises **`IndexError`** → 500. Prompt 09 §6. |
| **C33** | `scheduling/views.py:28-35` | Module-level `Globals` query, `cache.set('feed_password', …)` and construction of `WorkerProcess()` / `UpdateProcess()` **at import**. Consequences: DB hit before startup is ready, feed password frozen at process start, and one worker object per uwsgi worker. Prompt 15 §2-3. |
| **C34** | `shared/services.py:84-104` etc. | `File(file=f, ...)` wrapping a raw file object inside a `with open(...)` block — works today only because the save happens inside the block. Fragile; convert to `ContentFile`/named temp files with prompt 06's `TemporaryDirectory` work. |

### 6.4 Quality

| ID | Note |
|---|---|
| Q1 | `runsheets/views.py` is 1,288 lines. `scheduling/utils.py` is 1,640 with **~497 lines (32%) of dead code inside `"""..."""` string literals** at 1048–1240, 1262–1305, 1307–1411, 1413–1502, 1504–1573 — commented-out pre-Cython duplicates of the mixin methods. |
| Q2 | Broad `except:` / `except Exception: pass` throughout; no error taxonomy. |
| Q3 | No `LOGGING` configuration at all. |
| Q4 | `mypy.cfg` and `mypy.build.cfg` exist but mypy is not installed and the code does not pass it. |
| Q5 | No linter, no formatter, no pre-commit config. |
| Q6 | No CI. |
| Q7 | `default_auto_field` set inconsistently (`scheduling/apps.py` sets it; others rely on it). |
| Q8 | `shared/html/` templates are loaded by path — verify `TEMPLATES` dirs still resolve after the settings split. |

## 7. Cython — treat as optional

`scheduling/utils_mixin.py` uses pure-Python Cython (`cython.cclass`, `ct.ccall`, `ct.cfunc`)
with numpy imports guarded by `if ct.compiled:`.

**Decision for this rebuild: plain Python is the supported path.** The Cython build is a
deployment optimisation only. Therefore:
- Every fix must be correct and tested **as plain Python** (`cython.compiled == False`).
- `ct.ccall` / `ct.cfunc` / `ct.bint` / `ct.int` annotations must stay syntactically valid
  Python and must not change behaviour when uncompiled.
- Do **not** make annotations "more Cython-correct" if that breaks plain Python.
- `cython/setup.py` stays in the repo but is not part of the default verification loop.
## 8. Open questions — resolve and record here

- [ ] **Production PostgreSQL version.** Django 6.1 needs 15+. If prod is 13/14, upgrade prod
      or pin Django lower. **Answer before Phase 2.** *Dev side is no longer an open question:
      the dev database server (192.168.2.25) is PostgreSQL 18.6 (≥15), verified 2026-12-06.*
- [x] **Do production migrations exist somewhere (a server, a backup, an old branch)?**
      Check `git log --all --oneline -- '*migrations*'`. Recovering them beats regenerating.
      *The fresh Linux clone has no migrations anywhere; the only candidates are the old
      Windows host or the prod server. `prompts/developmentdb_backup.sql` may also be worth
      inspecting.*

      **Answered 2026-12-07:** no `.py` migration files exist in git history — the
      only hit for that pathspec is `prompts/03-phase-2-migrations.md`. But
      `prompts/developmentdb_backup.sql` (pg_dump of the old dev DB, "Dumped from database
      version 14.18") contains a populated `django_migrations` COPY block: **28 applied
      migrations, 2023-07-27 → 2024-12-01**, of which 13 belong to the four apps —

      | app | migrations named in the dump |
      |---|---|
      | `shared` | `0001_initial`, `0002_backupeventlog`, `0003_user_openid`, `0004_user_openid_2fa`, `0005_globals_ical_password` |
      | `runsheets` | `0001_initial`, `0002_alter_header_activation_date_and_more`, `0003_backupeventlog`, `0004_header_filenames` |
      | `resources` | `0001_initial`, `0002_backupeventlog` |
      | `scheduling` | `0001_initial`, `0002_schedulingeventlog_message` |

      *Phase 2 still has to generate the files, but it now has the exact migration names and
      the order to reconcile against, plus 15 Django/sessions/auth/contenttypes rows. See §9.*
- [ ] Is the API contract truly frozen, or can verb/payload cleanups be scheduled with the
      frontend team?
- [ ] Is the uwsgi mule the production scheduler entry point, or the in-process
      `multiprocessing.Process`? Only one should survive.
- [ ] Where is `backend/files/` on the prod host, and is it behind the web server?
- [ ] Which of the 5 `shared/html/` templates map to which email flow?
- [x] **Local dev database.** Resolved 2026-12-06: the dev database server is
      **`192.168.2.25`**, not this machine. `localhostdb` already exists there — empty,
      **no migrations applied** — and the legacy credentials (`postgres` / `123`) are
      accepted. Phase 1 points the dev flavour at it via `backend/settings_local.py`
      (`HOST = '192.168.2.25'`); Phase 2 works exclusively in `azura_scratch` on that server
      and applies migrations to `localhostdb` only as a separate, asked-for step.

## 9. Session log

Append here as phases complete so the next session inherits the truth.

### 2026-12-06 — Environment migration (Windows → Linux)

- Repo re-cloned fresh on a Linux host at `~/git/Azura-ELN/backend` — open-source release
  **v1.34** (`master` @ `6d94286`), `prompts/` carried over as the only untracked content.
  This is the first Linux entry in this log.
- New `.venv` on Python 3.14.4 with **only** Django 6.1.4 / asgiref / sqlparse / pip
  installed; the rest of the third-party dependencies (now listed in §2) are not installed
  yet, so the app cannot be imported until they are.
- PostgreSQL 18.6 installed and running locally (satisfies the ≥15 requirement); the dev
  database `localhostdb` does not exist yet.
- Verified that **every** defect in the §6 ledger is present in this clone: no `tests/`,
  `docs/`, or `shared/backup.py`; `tar.extractall()` without `filter=` and `pickle.load()`
  are intact; all §6.1 blockers (B1–B9, incl. `postgresql_psycopg2` engine, `USE_L10N`,
  `multiprocessing` in `INSTALLED_APPS`) are present.
- Corrected §3 (`.venv` is not in the repo `.gitignore`) and noted the ±1 line-count drift
  in §5.
- Next steps for a fresh baseline: reinstall dependencies (or create a manifest — closes B8),
  create the dev database, then resume Phase 0/1 as the prompts prescribe.

### 2026-12-06 — Prompt library migrated to Linux conventions

- Rewrote prompts **03–19** from Windows/PowerShell to Linux/bash, using 01/02 as the template:
  canonical ground-rules block (bash, `/home/ronald/git/Azura-ELN/backend`, `.venv/bin/python`,
  `.tmp/` log redirection), the `; echo "exit=$?"` exit-code convention, and every PowerShell
  cmdlet converted (`Get-ChildItem`→`find`, `Select-String`→`grep -rnE`, `Measure-Object`→
  `wc -l`, `Format-Hex`→`hexdump -C`, `Out-File`→`> file 2>&1`, `$env:X`→inline `X=...`).
- Each file's scope line now carries a prerequisite warning: the Linux checkout is a fresh
  v1.34 clone, so earlier prompts' outputs do not exist here yet — verify before starting.
- Content corrections made while porting: **03** — the old Windows host's Phase 2 run proved
  `migrate` exits 0 while silently skipping apps with no `migrations/` package, and
  `makemigrations --check --dry-run` exits 0 on that vacuous state; acceptance criteria
  strengthened (assert `[X]` in `showmigrations` and that app tables exist). **05** — the
  `EMAIL_*`→`MAILERS` migration was deliberately deferred from Phase 1 to this prompt.
  **06** — host is Python 3.14.4, so tarball extraction already defaults to the safe `'data'`
  filter (production may still be older). **11** — the stray `name` column on `Step`
  prediction (C22) was proven FALSE on the old host; keep the guard test. **14** — `os.linesep`
  is now `\n` (C27), so golden CSVs generated here differ byte-wise from Windows-produced
  ones; pin `lineterminator`.
- `README.md` and prompts 01/02 were already Linux-clean; verified no PowerShell remnants
  remain in 03–19 (only intentional historical references to the old Windows host). The
  converted commands were live-tested on this host (GNU grep `\s`, `hexdump`, `find`, `wc -l`
  all present and working).

### 2026-12-06 — Dev database server: 192.168.2.25

- The PostgreSQL server to use is **`192.168.2.25:5432`** — a different machine on the LAN
  (this host is 192.168.2.5). Verified: accepting connections; **PostgreSQL 18.6**
  (Ubuntu 18.6-0ubuntu0.26.04.1, armhf); databases `localhostdb` and `postgres`; the legacy
  credentials hard-coded in `settings.py` (`postgres` / `123`) are accepted.
- **`localhostdb` exists there but has no migrations**: 0 tables in `public`, no
  `django_migrations`. Encoding UTF8, collation `en_US.UTF-8` — unlike the old Windows
  server's CP1252, so no collation surprises for ordering-sensitive or golden-file tests.
- This supersedes the migration entry above ("PostgreSQL 18.6 ... locally; `localhostdb`
  does not exist yet"): a local 18.6 still runs on this machine, but it is **not** the
  target.
- Prompts updated accordingly: **02**'s database description and its `settings_local.py`
  step now point the dev flavour at `192.168.2.25`; **03**'s scratch-database step creates
  `azura_scratch` on that server (`createdb -h 192.168.2.25 -U postgres azura_scratch`)
  and forbids touching `localhostdb` / `postgres`; §8's "Local dev database" question is
  marked resolved.
- `psql`, `createdb`, `pg_dump`, `pg_isready` are on PATH on this host.

### 2026-12-06 — Phase 0 complete (prompt 01): baseline, dependency inventory, test harness

**Deliverables created:** `requirements.in`, `requirements.txt` (pip-compile, fully pinned),
`requirements-dev.txt`, `pyproject.toml` (pytest + ruff E9/F/B only, `target-version = "py314"`,
`line-length = 120`), `tests/conftest.py`, `tests/test_dependencies.py`, `tests/test_structure.py`.
`pytest -q`: **6 passed**. `pip install -r requirements.txt --dry-run`: resolves.

**Third-party runtime inventory (AST scan of every `.py`, evidence-based):** Django 6.1.4,
djangorestframework 3.18.3, pandas 3.1.2, numpy 2.5.5, cryptography 51.0.1, PyJWT 2.15.1,
pyotp 2.12.4, django-ical 1.10.0, APScheduler 3.11.3, six 1.17.0, **Cython 3.3.2**
(unconditional `import cython as ct` at `scheduling/utils_mixin.py:17` → runtime dep even
uncompiled). Transitive pins: asgiref, sqlparse, django-recurrence, icalendar, python-dateutil,
tzdata, tzlocal, cffi, pycparser.

**Deliberately NOT declared:** `django-filter` (settings-only, never imported — B4), 
`backports.zoneinfo` (only in an `except ImportError:` zoneinfo fallback at
`runsheets/utils.py:10` / `scheduling/utils.py:43`; unreachable on Python ≥ 3.9, host is 3.14 —
user decision to drop entirely), `line_profiler` / `typeguard` (**zero imports found** — the
§2 mention of `line_profiler` is stale; `typeguard` occurs only inside a comment in
`utils_mixin.py`), `setuptools`/build-`Cython` for `cython/setup.py` (optional-build only, §7).

**Venv state changes (documented):** `pip-tools 7.7.0` installed to compile the manifest and
`pytest` installed for the Phase 0 harness. Side effect: **pip self-upgraded 25.1.1 → 26.3**.
`pytest-django`, `ruff`, `mypy` are in `requirements-dev.txt` but **NOT installed** —
pytest-django validates `DJANGO_SETTINGS_MODULE` at startup and `backend/settings.py` cannot
load until Phase 1. Runtime deps from `requirements.txt` are also **not installed yet**;
install is an explicit follow-up step.

**Corrections to earlier claims:** Q7 is stale — **all four `apps.py` files consistently
declare `default_auto_field = 'django.db.models.BigAutoField'`** (verified by AST test).
All app `__init__.py` files are empty (0 bytes). Code line style: max 165 chars, 623 lines
> 88 chars across app files.

**Broken baseline captured 2026-12-06** (exit=1 for all four; full logs were in `.tmp/`,
deleted after this entry — excerpts verbatim):

1. `.venv/bin/python manage.py check` → dies in `AppConfig.create` →
   `ModuleNotFoundError: No module named 'rest_framework'` (first missing dependency hit
   while populating `INSTALLED_APPS`; the B1–B5 settings defects sit behind it).
2. `.venv/bin/python -c "import django; django.setup()"` →
   `ImproperlyConfigured: Requested setting LOGGING_CONFIG, but settings are not configured...`
   (no `DJANGO_SETTINGS_MODULE` when invoked bare).
3. `.venv/bin/python -c "import scheduling.utils"` → B6 reproduced: `scheduling/utils.py` line 4
   calls `django.setup()` **at module import time** → same `ImproperlyConfigured` as (2).
4. `.venv/bin/python -c "import scheduling.views"` → `ModuleNotFoundError: No module named
   'rest_framework'` at `scheduling/views.py:1`.

**Follow-ups spotted, not fixed (Phase 0 discipline):** `shared/views.py:87` emits a
`SyntaxWarning` (invalid escape sequence in the email regex — will become a SyntaxError in a
future Python); `scheduling/utils_mixin.py:1-2` import-time `django.setup()` (B6) confirmed
live in baseline (3); runtime deps still not installed in `.venv` <sup>(stale — see the
2026-12-07 audit entry below)</sup>; `mypy.cfg`/`mypy.build.cfg` unexercised (Q4).

### 2026-12-07 — Phase 0 audited (prompt 01 re-checked) and manifest fixed — closes B10

Prompt 01's deliverables were re-verified independently, then the gaps were closed.

**What held up.** An AST re-scan reproduced the declared third-party set exactly — 11 roots:
`django`, `rest_framework`, `pandas`, `numpy`, `cryptography`, `jwt`, `pyotp`, `django_ical`,
`apscheduler`, `six`, `cython`. Treating `Cython` as a runtime dep is right
(`scheduling/utils_mixin.py:17` imports it unconditionally). Every deliberate exclusion is
correct: `django-filter` (`settings.py:65` only, zero imports), `backports.zoneinfo` (fallback
at `runsheets/utils.py:10` / `scheduling/utils.py:43`, unreachable on 3.14), `line_profiler`
(zero imports — it lives inside a `"""…"""` block at `scheduling/utils.py:9`) and `typeguard`
(a comment at `scheduling/utils.py:6`). `requirements.txt` is genuine pip-compile output, the
harness is Django-free, and the guard genuinely bites (adding `import requests` to any scanned
file turns it red). The per-app `tests.py` stubs were kept, all four `apps.py` declare
`BigAutoField`, every app `__init__.py` is 0 bytes. `pytest -q` and the pip dry-run both exit 0
today, and `git diff v1.34..a0746db` over the app packages is **empty** — nothing was fixed in
Phase 0, and `a0746db` was never pushed.

**What was wrong.** The §3.1 method — `import` statements only — cannot see dependencies that
Django resolves from strings or loads itself, so **B8 was not actually closed**: a clean
`pip install -r requirements.txt` still cannot start the app. Recorded as **B10** and fixed:

| missing dependency | why the import scan could not see it | measured proof |
|---|---|---|
| `django-cors-headers` | named only by string: `settings.py:60` `INSTALLED_APPS` and `settings.py:73` `MIDDLEWARE` | throwaway venv + `pip install -r requirements.txt` → `manage.py check` → `ModuleNotFoundError: No module named 'corsheaders'` |
| PostgreSQL DB-API driver | demanded by `settings.py:107` `ENGINE`; app code never imports a driver | `ImproperlyConfigured: Error loading psycopg2 or psycopg module` |
| `Pillow` | `shared/models.py:18` `models.ImageField`; DRF's `ImageField.to_internal_value` defers to Django's `forms.ImageField`, which does `from PIL import Image` | `fields.E210` at `check`; the upload endpoint 500s without it |

**Manifest after the fix** (re-compiled with
`pip-compile --annotation-style=line --output-file=requirements.txt requirements.in`):
`django-cors-headers==4.9.0`, `psycopg[binary]==3.3.9` (+ `psycopg-binary==3.3.9`),
`pillow==12.3.0`. `.in` bounds: `django-cors-headers>=4.7,<5`, `psycopg[binary]>=3.1.12,<4`,
`Pillow>=11,<13` — the Pillow bound matches what prompt 02 §1 prescribes, and 12.3.0 is the
same pin it predicts. `pip check` → *No broken requirements found.*

**Runtime licences**, harvested from each distribution's installed metadata (PEP 639
`License-Expression` where present) rather than from memory — this closes the licence part of
prompt 01 §3.2, which the original entry skipped:

| distribution | pin | licence |
|---|---|---|
| `Django` | 6.1.4 | BSD-3-Clause |
| `djangorestframework` | 3.18.3 | BSD-3-Clause |
| `pandas` | 3.1.2 | BSD-3-Clause |
| `numpy` | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| `cryptography` | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| `PyJWT` | 2.15.1 | MIT |
| `pyotp` | 2.12.4 | MIT |
| `django-ical` | 1.10.0 | MIT |
| `APScheduler` | 3.11.3 | MIT |
| `six` | 1.17.0 | MIT |
| `Cython` | 3.3.2 | Apache-2.0 |
| `django-cors-headers` | 4.9.0 | MIT |
| `psycopg` / `psycopg-binary` | 3.3.9 | **LGPL-3.0-only** |
| `Pillow` | 12.3.0 | MIT-CMU |
| `asgiref` | 3.13.0 | BSD-3-Clause |
| `sqlparse` | 0.6.1 | BSD-3-Clause (licence file text; no SPDX field in metadata) |
| `django-recurrence` | 1.15.1 | BSD-3-Clause |
| `icalendar` | 7.3.2 | BSD-2-Clause |
| `python-dateutil` | 4.0.0 | BSD-3-Clause |
| `tzdata` | 2026.6 | Apache-2.0 |
| `tzlocal` | 5.4.5 | MIT |
| `cffi` | 2.1.1 | MIT-0 |
| `pycparser` | 3.12 | BSD-3-Clause |

`psycopg` is the only copyleft component in the matrix (LGPL ⇒ keep it dynamically importable,
ship the licence, do not fork it into the tree); everything else is permissive.

**Venv state — corrects the earlier entry.** Every pinned runtime dependency is now installed.
The venv had also picked up `django-cors-headers 4.9.0` and `pillow 13.0.0` at 2026-12-06 12:44,
i.e. outside the manifest (the undeclared Pillow was also *above* the bound prompt 02 will add);
`pillow` has been downgraded to the pinned 12.3.0 so venv and manifest agree again.
**Venv state — corrects the earlier entry.** Every pinned runtime dependency is now installed.
The venv had also picked up `django-cors-headers 4.9.0` and `pillow 13.0.0` at 2026-12-06 12:44,
i.e. outside the manifest (the undeclared Pillow was also *above* the bound prompt 02 will add);
`pillow` has been downgraded to the pinned 12.3.0 so venv and manifest agree again.
`pytest-django`, `ruff` and `mypy` remain uninstalled on purpose (Phase 1 / Q4).

**Driver verified against the real dev server (read-only).** With the newly declared
`psycopg 3.3.9`, a SELECT-only probe connected to **`192.168.2.25:5432` / `localhostdb`** as
`postgres`: the server reports **PostgreSQL 18.6 (Ubuntu 18.6-0ubuntu0.26.04.1) on
arm-unknown-linux-gnueabihf**, schema `public` has **0 tables** and no `django_migrations` —
exactly as §2 and §8 claim. Django's own `django.db.backends.postgresql` wrapper opens the same
connection (`is_usable: True`, `SELECT 1` → 1), so once B1 renames the engine alias there is a
working database path end to end. Nothing was created, migrated or written; **Phase 2 still works
in `azura_scratch`, never against `localhostdb`.**

**Numbers corrected.** The earlier "max 165 chars" is wrong: the longest line in the app
packages is **220 chars** (`resources/services.py:5`), and 12 lines exceed 165. "623 lines
longer than 88" is right only when `backend/` is included (622 in the four apps). `pyproject.toml`
now records the true figures; `line-length = 120` is unchanged because `E501` is not selected.

**Baseline re-captured with the dependencies installed** (all four exit=1):

```
.venv/bin/python manage.py check
  → ModuleNotFoundError: No module named 'django_filters'          (B4, the first real blocker now)
.venv/bin/python -c "import django; django.setup()"
  → ImproperlyConfigured: Requested setting LOGGING_CONFIG, but settings are not configured…
.venv/bin/python -c "import scheduling.utils"
  → ImproperlyConfigured: Requested setting LOGGING_CONFIG…        (B6 live: utils.py:3-4)
.venv/bin/python -c "import scheduling.views"
  → ImproperlyConfigured: Requested setting REST_FRAMEWORK, but settings are not configured…
```

This is the baseline later phases should measure against. The 2026-12-06 capture could not show
any of it: with no third-party packages installed, (1) and (4) died on
`ModuleNotFoundError: No module named 'rest_framework'`, so **B1–B5 were never isolated** — the
entry itself said they "sit behind it". After Phase 1 deletes the `django_filters` entry, `check`
should surface B1 (removed engine alias) and the psycopg/Pillow paths.

**New regression guards** in `tests/test_dependencies.py` (3 added, repo-wide now **9 passed**):
`test_every_installed_app_and_middleware_is_declared` (parses `INSTALLED_APPS` / `MIDDLEWARE`
list literals out of the settings module — `backend/settings.py` today, the `backend/settings/`
package after Phase 1 — and requires every non-Django, non-first-party root to be declared, with
`django_filters` allow-listed and justified per B4); `test_database_engine_driver_is_declared`
(`DATABASES[...]['ENGINE']` → `psycopg`/`psycopg2` must be declared);
`test_imagefield_use_declares_pillow` (any `ImageField` use in a first-party app → Pillow must be
declared). Verified by deletion: stripping `pillow`, `psycopg*` and `django-cors-headers` from
`requirements.txt` turns exactly those three tests red.

**Working-tree debris found while auditing** (not Phase 0's, all untracked/ignored):

- `backend/settings/` exists and contains **only** a stale `__pycache__/` —
  `base/prod/dev/test/__init__.cpython-314.pyc`, dated 2026-12-06 18:09, i.e. leftovers of a
  Phase 1 run whose `.py` sources are gone. `import backend.settings` still resolves to the flat
  `backend/settings.py` (verified: `__file__` points at the `.py`), so nothing is broken, but the
  directory is misleading — delete `backend/settings/` before Phase 1 re-runs, or Phase 1 will be
  writing a package into a directory that already holds alien bytecode.
- `backend/settings_local.py` (1.4 KB, 2026-12-06 13:16, gitignored) exists, but the flat
  `settings.py` **does not import it** — it is inert until Phase 1 adds the loader.
- `.tmp/` is **not** in `.gitignore`, so Phase logs reappear as untracked noise and contradict
  prompt 01 §4's "git status shows only new files". Prompt 02 follow-up 8 fixes this in Phase 1.
- The git root is **`/home/ronald/git/Azura-ELN`**, one level *above* the workspace directory
  `…/Azura-ELN/backend`. That is why commit `a0746db` lists files as `backend/requirements.in`
  and why `.gitignore:9` reads `backend/backend/settings_local.py` (correct, relative to the real
  root) while §2 calls the workspace "repo path". Worth remembering for every `git add` in later
  phases.

**`prompts/developmentdb_backup.sql` is now tracked (S16).** `a0746db` added the 86 KB dump. It
carries `COPY public.shared_user` with one row — superuser `root` / `info@azura-eln.com`,
`pbkdf2_sha256$870000$…` (`otp_base32` is `NULL`) — plus `shared_globals` (`ical_password` empty,
consistent with S13) and small dev datasets. `origin` is `https://github.com/slierp/Azura-ELN.git`
and the commit is local (`master` ahead 1), so **nothing is published yet**; the next push will.
Upside: the dump's `django_migrations` block answers §8's migration question (§8 now records the
13 app migrations it names).

**Follow-ups from this audit, deliberately not done here:** install `pytest-django`, `ruff` and
`mypy` (Phase 1 / Q4) — `ruff` has still never been run, so "E9/F/B, nothing fails today" in
`pyproject.toml` is unverified; add `backend/.tmp/` and `backend/logs/` to `.gitignore` (Phase 1
follow-up 8); fix `shared/views.py:87` `SyntaxWarning` (still emitted on every pytest run);
pandas 3.1.2 / numpy 2.5.5 were chosen as newest-compatible in Phase 0 and only their *import* is
proved — `pd.read_json` (`runsheets/utils.py:77`) and the `.str`/`&` accesses behind C7/C8 are the
places that will actually exercise them, in Phase 5/6; delete `backend/settings/__pycache__/`.

### 2026-12-07 — Phase 1 complete (prompt 02): settings split, §6.1 blockers cleared, scheduling import landmines fixed

`backend/settings.py` (168 flat lines) is deleted. `DJANGO_SETTINGS_MODULE = "backend.settings"`
still resolves — it now names the package `backend/settings/`, whose `__init__.py` is the entry
point. **No edit was needed** in `manage.py:9`, `backend/wsgi.py:14`, `backend/asgi.py:14` or
`pyproject.toml` (`test_settings.py` pins all four strings so they cannot drift silently).

**Flavour and precedence.** `AZURA_SETTINGS_FLAVOUR` selects `dev` (default) / `prod` / `test`;
anything else gets dev, and `settings.FLAVOUR` reports the flavour **in effect**, not the typo — a
deployment that mistypes `prodd` must not be told it got "prodd". Precedence is
*flavour default < `AZURA_*` environment variable < `backend/settings_local.py`*; the local file is
imported **last by every module** (base and each flavour), guarded by `try/except ImportError`, so
it wins over `from .base import *` too. `base.py` sits one level deeper than the old flat file, so
`BASE_DIR` needs the extra `.parent` — `MEDIA_ROOT` (`backend/files`), `LOGS_DIR` and the new
`STATIC_ROOT` all hang off it, and dropping it silently relocates live data.

**Blockers as measured, not as described.** Prompt 02 §2 inherited the §6.1 wording; four of the six
claims about *why* something was broken are wrong. What each actually does on the pinned Django 6.1.4:

| ID | ledger claim | measured here | action |
|---|---|---|---|
| B1 | engine alias "removed in Django 6.0" | **still works**: `load_backend()` rewrites `postgresql_psycopg2` → `postgresql` at `django/db/utils.py:112` ("renamed in Django 1.9") | renamed to the documented name; never a blocker |
| B2 | `USE_L10N` "raises in Django 6.x" | **inert**: absent from `global_settings.py`; a settings module setting `USE_L10N = True` boots and reads it back — nothing consumes it | deleted; guard asserts the name is assigned nowhere |
| B3 | `'multiprocessing'` — "`AppConfig.create` fails on it" | **inert**: it is a package with `__path__`, so Django accepts it as a no-op app — `.tmp/03-after-B4.log` is `check` passing with it still listed | removed |
| B4 | `'django_filters'` listed, not installed | **the only real one**: `check` → `ModuleNotFoundError: No module named 'django_filters'` (`.tmp/00-baseline-check.log`) | removed |
| B5 | `'django.contrib.postgres'` unused | real app, so inert; zero contrib.postgres fields/indexes in code | removed |
| B6 | — | `CORS_ORIGIN_WHITELIST` is still merged into `allowed_origins` at `corsheaders/conf.py:50` (alias at `checks.py:77`): silently honoured, not ignored | renamed to `CORS_ALLOWED_ORIGINS`; `CORS_ALLOW_CREDENTIALS` stays `True` (cookie auth) |

The practical consequence: **B4 alone** stopped `manage.py check`, and because it sits twelfth in
`INSTALLED_APPS` it masked B3/B5 behind it — which is why the Phase 0 baseline could not isolate
them. `manage.py check` now exits 0 with 0 issues.

**Frozen deliberately (prompt 02 §3).** `AUTH_USER_MODEL = "shared.User"` and `DEFAULT_AUTO_FIELD`
are load-bearing — omitting either broke the model registry during the split. Cookie **names** stay
literal in `base.py` (the Angular client hard-codes them); only their **values** moved. `MEDIA_URL`
keeps its relative source form `"files/"`, and measurement explains why old and new behave
identically: Django rewrites it on *read* (`django/conf/__init__.py:140-141` →
`Settings._add_script_prefix`), so `settings.MEDIA_URL` is `/files/` for both. No `REST_FRAMEWORK`
dict was introduced — DRF defaults (`AllowAny`) apply today and the views gate themselves, so a
global `DEFAULT_PERMISSION_CLASSES` would silently change every endpoint's contract.
`CSRF_COOKIE_HTTPONLY` / `SESSION_COOKIE_HTTPONLY` untouched; templates keep `DIRS = []` /
`APP_DIRS = True` (Q8). `BACKUP_ENCRYPTION_KEY` stays an **int** because `shared/assistant.py:24`
does `key.to_bytes(32, "big")`.

**Secrets (S1/S3/S11).** `SECRET_KEY`, the three cookie values, `BACKUP_ENCRYPTION_KEY`,
`EMAIL_HOST_PASSWORD` and the DB password are now `env("AZURA_*", "")` — never a tracked literal.
`test_settings.py` scans every tracked file (enumerated with `git ls-files`, `prompts/` excluded
because it *is* the record of the move) for the five disclosed v1.34 values, and asserts each secret
is read through `env()` with an empty tracked default. `backend/settings_local.py` was already
covered by the root `.gitignore:9` (`backend/backend/settings_local.py`, relative to the real git
root one level above this workspace) and `git check-ignore -v` confirms it;
`backend/settings_local.example.py` is the committed template, placeholders only. `logs/`,
`staticfiles/` and `.tmp/` are now ignored (`backend/.gitignore:19-21`), closing Phase 0's
follow-up 8.

**prod refuses to start rather than booting insecure** — a missing `AZURA_ALLOWED_HOSTS`,
`AZURA_SECRET_KEY` or `AZURA_BACKUP_ENCRYPTION_KEY` each raise `ImproperlyConfigured`, and
`test_settings.py` proves all three guards fire by pre-seeding an empty
`sys.modules["backend.settings_local"]` so a developer's local file cannot satisfy them. Behind the
guards prod sets `SECURE_SSL_REDIRECT`, secure session/CSRF cookies, HSTS (31 536 000 s with
include-subdomains, **preload off** — W021 is left to warn on purpose) and `X_FRAME_OPTIONS=DENY`;
`SECURE_PROXY_SSL_HEADER` stays `None` until `AZURA_SECURE_PROXY_SSL_HEADER` is set, because enabling
it without a proxy that actually injects the header lets any client spoof https. dev carries none of
it. Email settings did not exist before at all; they are added per flavour (console / SMTP / locmem)
with `DEFAULT_FROM_EMAIL` derived from `ADMIN_EMAIL`, and deliberately **not** migrated to the
Django 6.1 `MAILERS` shape — prompts 05/06 own email behaviour.

**Scheduling landmines (prompt 02 §6).** `import django; django.setup()` deleted from
`scheduling/utils.py`, `scheduling/services.py` and `scheduling/utils_mixin.py`; the bootstrap moved
*inside* `WorkerProcess.run()` and `UpdateProcess.run()` behind `if not apps.ready:`, which stays
correct under `spawn` and `forkserver` where a fork-inheriting registry would not. The import-time
`Globals.objects.get(pk=1)` at `scheduling/views.py:44` became `get_feed_password()`, called where
`EventFeed` uses it. Module-level `.objects` access is now **0 repo-wide**, and module-level
`django.setup()` survives in exactly four justified places: the three `*/assistant.py` scripts run
standalone (prompts 05/06/07) and `scheduling/mule.py` is loaded directly by `uwsgi/uwsgi.ini:19`
(`mule = scheduling.mule:run`), bypassing `backend/wsgi.py`, so nothing else populates that
process's registry. The guard asserts that set **by equality**, so it can only shrink.

**One pre-existing guard had to follow the code.**
`test_dependencies.py::test_database_engine_driver_is_declared` recognised only a literal
`ENGINE: "…"` and went red once the engine became `env("AZURA_DB_ENGINE",
"django.db.backends.postgresql")`. It now resolves the default out of the call (`_engine_literal`);
an env-var name is never dotted, which is what distinguishes the two arguments.

**Gates.** `manage.py check` → 0 issues. `check --deploy` on dev → 6 warnings
(W004/W008/W009/W012/W016/W018 — all dev-flavour by design); on prod → 2: W021 (intentional) and
W009, which comes from **this machine's untracked `settings_local.py` still holding the disclosed
`django-insecure-…` key** — rotate it there, not in code. `pytest -q` → **45 passed** (Phase 0's 9 +
36 new in `tests/test_settings.py`); `pytest-django` is still deliberately not installed, so every
settings test either parses source with `ast` or loads the settings object in a subprocess with
`AZURA_*` scrubbed from the environment. The DB-blind probe confirms `scheduling.services / utils /
utils_mixin / views` import with the socket layer poisoned (`connect`, `connect_ex`,
`create_connection`, `getaddrinfo` all patched to raise) while `get_feed_password()` still reaches
the DB on demand — patching only Django's abstract wrapper was not enough, the concrete PostgreSQL
backend and driver bypass it.

**Still open, deliberately:** W009 on this machine (rotate the local `SECRET_KEY`);
`settings_local.py` still carries the legacy `BACKUP_ENCRYPTION_KEY` — carry it verbatim, never
regenerate (every archive under `backend/files/backups/` is Fernet-decryptable only with the
original integer); a new `AZURA_*` knob must be added to `ENV_VAR_DOC` *and*
`settings_local.example.py` together or the drift guard bites; `shared/views.py:87` `SyntaxWarning`
still fires on every pytest run (not Phase 1's); `mypy` / `ruff` remain unrun.

**Two staging notes.** The `test_settings.py` tripwire keeps the five legacy values base64-encoded
(`_LEGACY_SECRETS_B64`, decoded at runtime). That is not decoration: once the test file is itself
tracked it falls inside its own scan, and a plaintext copy of what it hunts for would land in the
same commit that removes the originals. Verified after `git add` — 64 tracked files scanned
(`prompts/` excluded), **0** plaintext hits; the staged diff has **0 added** lines carrying one. But
**5 removed** lines do, because deleting `backend/settings.py` prints them as `-`. That is
pre-existing disclosure — the values are in `v1.34` and every ancestor — so **deleting the file does
not delete them from history**; `git filter-repo`/`BFG` plus rotation remains the owner's call
(prompts/02 §8.1), and it has to happen before the next `git push`, which would publish `a0746db`
(the `developmentdb_backup.sql` of S16) together with this work.

