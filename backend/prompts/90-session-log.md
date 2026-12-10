# 90 — Session log

Append-only journal of the Azura ELN backend rebuild. Extracted from `00-CONTEXT.md` §9 on
**2026-12-07** so the operating context stays small.

**New session entries go here, at the end — not into `00-CONTEXT.md`.** Every "see §9"
reference in prompts 01–19 resolves to this file; `00-CONTEXT.md` §9 holds only the index.

This is the **cross-cutting** journal: host and tooling facts, corrections to the context file or
the prompt library, and decisions that outlive a single phase. Work belonging to one prompt is
still recorded in that prompt file's own `## Session log` block (see `README.md`).

---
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

### 2026-12-07 — Documentation maintenance (4 items, merged)

- **Venv activation facts corrected.** §2 no longer instructs anyone to run
  `source .venv/bin/activate`: the venv is already active (`VIRTUAL_ENV` set, `.venv/bin` first on
  `PATH`), so `python` / `pip` / `pytest` / `django-admin` resolve into it directly; the
  `.venv/bin/python` spelling in prompts 01–19 remains valid. The same correction was swept into
  the `## 0. Ground rules` block of all 19 prompts as a scripted replacement (dry run confirmed
  exactly 1 identical variant across 19 occurrences before applying). Traps unchanged:
  `DJANGO_SETTINGS_MODULE` is still not exported, `manage.py` is still not on `PATH`.
- **`prompts/*.md` converted CRLF → LF** — 21 files, 4,393 pairs, verified loss-free rather than
  assumed: pre-flight required every CR byte to be part of a CR LF pair (result: 0 lone LF, 0 stray
  CR — a bare mid-line CR can be real content), and each file was re-checked byte-identical to its
  original with CR removed. CRLF originals backed up at `.tmp/prompts-crlf-backup.tar.gz` (scratch
  storage). No `.gitattributes`, `core.autocrlf` unset, so git neither re-adds CRLF on checkout nor
  normalises on commit; review the resulting whole-file churn with `git diff --ignore-cr-at-eol`.
- **§1 / §2 / §5 re-measured against the live host and repo**, not recalled. Fixed: kernel and
  distro, "venv contains only Django/asgiref/sqlparse on pip 25.1.1" (it is fully provisioned,
  35 packages, pip 26.3), "no dependency manifest exists" (three exist; B8 closed), git state
  (`master` @ `e37c797`, **ahead 3**, `prompts/` now tracked), migrations (still none), and the dev
  DB — re-probed read-only, still empty, and the server turned out to be **ARM** while this box is
  x86-64. §1's app line counts were wrong in both directions and are now measured; `tests/` exists
  (45 collected tests), so "zero real tests" is retired.
- **Dangling reference repaired.** The C22 ledger row cited `§9.23.3` and a test
  `test_step_has_no_stray_name_column_defect_c22_is_false`; **neither exists in this checkout** —
  that measurement came from the old Windows host. C22 is now recorded as unverified, to be
  re-measured in Phase 2 with a real guard test.

### 2026-12-07 — §9 journal extracted out of `00-CONTEXT.md`

- Section 9 had grown to **58% of the context file** (502 of 860 lines). Moved here and replaced by
  a pointer plus an index keyed by phase and defect ID: **`00-CONTEXT.md` is now 362 lines**. The
  `## 9. Session log` heading was deliberately kept so all **19** "see §9" references in prompts
  01–19 still resolve — no other prompt needed editing.
- Integrity proved, not assumed: §§1–8 byte-identical, **0 of 336** retained journal lines lost, no
  entries missing, nothing leaked into the context file. The four documentation-maintenance entries
  above were merged into one (115 → 26 lines).
- Same commit: §2 prose tightened; the C22 citation replaced with an explicit **unverified /
  re-measure in Phase 2** note (deferred by the owner) and raised as a §8 open question; `README.md`
  gained the `90` row plus the rule separating per-prompt `## Session log` blocks from this
  cross-cutting journal.

### 2026-12-08 — Phase 2 (prompt 03): migrations committed, and how pytest runs from here on

Phase measurements live in `03-phase-2-migrations.md` §Session log. These are the facts that
outlive the phase:

- **B9 is closed** — the four apps each carry a committed `0001_initial.py`, and their generated
  schema is **structurally identical** to the deployed schema restored from
  `prompts/developmentdb_backup.sql` (34/34 tables, 0 column differences, 304/304 constraints,
  75/75 indexes, 0 PK type mismatches, both using 28 identity columns and 0 sequences).
  **C22 is closed as FALSE**, measured in a database and pinned by
  `tests/test_migrations_baseline.py::test_step_has_no_stray_name_column_c22_is_false`.
- **The `.gitignore` trap is defused, in two files.** A bare `migrations` pattern sat in the
  repository root `.gitignore` *and* in `backend/.gitignore`; that is what made 13 applied
  migrations unrecoverable. Both are removed, compiled artefacts stay excluded via
  `**/migrations/*.pyc`, and re-verified after the edit: `backend/backend/settings_local.py`
  (root `.gitignore:16`) and `backend/files/backups/*` (`:14`) are **still ignored**. Never
  re-add a bare `migrations` line.
- **pytest runs on `backend.settings.test`**, pinned in `pyproject.toml`, *not* selected from
  `conftest.py`: pytest-django forces the settings import inside `pytest_load_initial_conftests`,
  which runs before any conftest is imported, so a flavour chosen in a conftest arrives too late
  (measured — the suite loaded the *dev* flavour). `backend/settings/test.py` now sets `FLAVOUR`
  itself because importing it directly bypasses the shim that normally sets it. The Phase 1 guard
  `test_django_settings_module_path_needs_no_change` was updated for this; `manage.py`, `wsgi.py`
  and `asgi.py` still pin `backend.settings`.
- **`backend/settings_local.py` replaces the whole `DATABASES` dict**, so it silently discards the
  `TEST` entry that `backend/settings/test.py` derives from `AZURA_TEST_DB_NAME`. Merging instead
  is not possible from that file — it is imported last, into its own namespace, and importing
  `base` to recover the dict is circular. `tests/conftest.py` re-applies the name in
  `pytest_configure` and refuses `localhostdb` / `azura_scratch` / `azura_prodcopy`, because a
  pytest session **drops** its database on exit. Documented in `settings_local.example.py`.
- **The dependency guard now has two scopes.** `tests/` and `scripts/` may import from
  `requirements-dev.txt`; production code may not (`test_dev_only_imports_stay_out_of_production_code`).
  `pytest-django` is installed and stays out of `requirements.txt`.
- **Scratch databases live on `192.168.2.25`**: `azura_scratch` (migrated baseline — the drift
  reference) and `azura_prodcopy` (the dump restore). `azura_scratch_test` is created and dropped
  per pytest session. `localhostdb` and `postgres` were never written.
- **Adopting this on a real database is a no-op, and `--fake-initial` is not needed** — the
  deployed `django_migrations` already records `0001_initial` for all four apps. That is a
  coincidence of names, and it is safe only while the drift check stays clean:
  `docs/migration-runbook.md`.

### 2026-12-08 — Phase 3a (prompt 04): `shared` contract frozen, helper layer consolidated, `six` dropped

- **The unauthenticated contract is data now, not prose.** `tests/fixtures/shared_unauthenticated_matrix.json`
  holds **350 rows** = 35 routes × 5 verbs (GET/POST/PUT/PATCH/DELETE) × 2 body variants, captured
  against `azura_scratch_test`; `tests/test_shared_contract.py` replays all 350 through
  `Client(raise_request_exception=False)` and asserts status, content type and body (`get-time`'s
  timestamp normalised), and two more tests assert that the fixture still covers every route declared
  in `shared/urls.py` and that the cross-product is complete. Codes over the 350 cells:
  **262×405, 68×401, 8×500, 8×200, 2×415, 2×404**; **44 of the 175 route/verb pairs have a handler,
  `PATCH` has none** on any route.
- **The verb set was corrected mid-prompt:** the first pass assumed four verbs; the capture always
  had five (`PATCH` is DRF's `partial_update`, unimplemented everywhere in `shared`). 35 × 5 × 2 is the
  real 350, and `docs/api/shared.md` §0/§5 now say so.
- **Test-client traps, measured:** `Client.get(url, data="<str>")` raises inside Django (`urlencode` over
  the string) — GET `data` is a **query string**, which DRF never parses, so GET rows are variant-independent.
  And DRF **skips its parser when the body is empty**, so the "no-body" variant has to carry one opaque
  byte with `application/octet-stream`; that is what produces the two 415 cells.
- **`SECRET_KEY` is deployment-local** (`env("AZURA_SECRET_KEY", "")` plus the gitignored
  `backend/settings_local.py`), so a captured token *digest* is not re-derivable on another checkout.
  `tests/test_shared_tokens.py` therefore pins the **hash inputs** — the only thing the `six` → `str`
  swap could touch — byte-for-byte, the token shape (`base36(ts) + "-" + hexdigest()[::2]`), `key_salt`,
  `algorithm == "sha256"`, and determinism for an explicitly supplied secret. The captured digests stay
  in the file as provenance only.
- **Django 6.1.4 token facts:** `PasswordResetTokenGenerator.__mro__ == (PasswordResetTokenGenerator, object)`
  (no `BaseTokenGenerator`), `_make_hash_value(self, user, timestamp)` still returns a **`str`**,
  `_make_token_with_timestamp` gained an explicit `secret` argument the overrides never touch,
  `check_token` compares with `constant_time_compare` and walks `SECRET_KEY_FALLBACKS`, and all three
  call sites (`views.py:495/528/621`) go through `check_token` — no `==` on tokens anywhere.
  `PASSWORD_RESET_TIMEOUT` is **never set by the project**; 6.1.4's default is `60 * 60 * 24 * 3`, which is
  why the "valid up to three days" comments happen to be true, for all three token types.
- **`six` is gone** from `requirements.in` and `requirements.txt`; `tests/test_dependencies.py` now asserts
  `"six" not in roots` so it cannot come back silently (`python-dateutil==4.0.0` no longer depends on it).
- **Gate numbers after the change:** `pytest -q` → **419 passed**; `manage.py check` → exit 0;
  `ruff check shared` → **61** findings, down from 65 at HEAD with none introduced;
  `grep -rnE '^\s*print\(' --include='*.py' shared` → **0**.
- **4 handlers narrowed, 74 left bare on purpose** — `docs/api/shared.md` §8.2 lists every one with what it
  can raise and what the response is today. The rule used: narrow only where the handler body and the
  resulting status are provably identical. Every `except:` wrapping a `request.data` read is **refused**,
  because that handler is exactly what turns DRF's 415/400 into **500 `Invalid input!`** — and the same
  reasoning keeps `activate`/`verify` answering **200 + HTML** on failure. Those refusals are contract
  decisions handed to prompts 05-07, not oversights.
- Docs written: `docs/api/shared.md` (security list first, route contract, verb quirks, pinned matrix,
  helper/token findings with the measured Django 6.1 signatures, applied-vs-refused ledger and full handler
  inventory) and `docs/backup-duplication.md` (nine backup tables instead of three, 24 duplicated routes,
  the divergence list prompt 06 needs, and what it may not do mechanically).

### 2026-12-10 — Phase 3c (prompt 06): the backup subsystem becomes one implementation in `shared/backup.py`

- **Consolidation without touching the contract.** `shared/assistant.py` (302 lines),
  `resources/assistant.py` (251) and `runsheets/assistant.py` (214) plus the 24 view classes spread over
  the three `services.py` are replaced by `shared/backup.py` (descriptor, payload, archive and job-slot
  layer, one `BackupAPIView`) and three thin `services.py`. Nine tables and 24 routes with their verbs and
  body shapes are unchanged, so **no migration is needed** - the data never moved, the code did.
  `cython/setup.py` swaps `shared.assistant` for `shared.backup` and drops the two removed modules.
- **The Fernet key derivation was wrong in a way only rotation makes fatal:** the old code
  used `base64.b64encode(key.to_bytes(32, "big"))`, which happens to work for the committed ~50-bit
  key. A full 32-byte key raises `ValueError: Fernet key must be 32 url-safe base64-encoded bytes`
  (measured on this venv). `_fernet_key_bytes` now uses `urlsafe_b64encode`, and the test pins both
  halves: the historical key still decrypts, a rotated large key would not have with standard base64.
- **Rotation is possible without downtime**, via `BACKUP_ENCRYPTION_KEY_VERSIONS`
  (`AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS`): writes use the current key, reads try the list newest-first.
  The cycle is published in `docs/backup-rotation.md` and tested end to end - write with v1, publish v2 with
  v1 listed, restore through v1, re-encrypt, retire v1, then "File decryption failed!".
- **Pickle is out of the write path** (`write_payload` writes labelled JSON). `read_payload` still
  reads archives written before the switch, but only through one explicitly named `legacy_pickle_loads`,
  gated by `BACKUP_ALLOW_LEGACY_PICKLE` (default `true`, the documented end state is `false`) and warning
  on every read with `backup event=legacy_pickle_payload_read source=…`. An AST test pins that exactly one
  `pickle.loads` exists in the tree, that it sits inside that function, and that no `extractall` loses
  `filter="data"` - so the grep prompt 06 asked for is enforced, not trusted.
- **Extraction is three belts, measured not assumed:** the member allow-list comes from the descriptor and
  is checked before anything touches the temporary directory (refusing `../`, absolute names, unexpected
  names, symlinks, directories), then `extractall(filter="data")`, then `BACKUP_MAX_UNCOMPENDED_BYTES`
  (500 Mb default) against expansion inside the directory. On this interpreter (Python 3.14.4) bare
  `extractall()` already refuses `../evil.txt` with `tarfile.OutsideDestinationError`, so the allow-list
  earns its keep on interpreter-independence and on the members `data` would let through.
- **The job slot is a PostgreSQL advisory lock per app.** `job_is_running()` had to be rewritten for
  PostgreSQL 16+: measured against the project server (18.6), `pg_locks` reports the 64-bit key as
  `classid`/`objid`, and the old predicate's `objqry` / `db.name` columns do not exist - every call raised
  `UndefinedColumn`. A test opens a second database session and asserts it sees the held lock.
- **Write first, then discard.** `_replace_archive` stores the new archive and updates the row in one
  `transaction.atomic()`; the previous file is deleted only afterwards and best-effort (`_discard`).
  Failure injection (`FileSystemStorage.save` raising `OSError("disk full")`) leaves the previous archive
  decryptable and the row unchanged; a `PUT` that carries no archive no longer deletes the stored one.
- **Bugs the new tests caught in the in-progress refactor:** the `pg_locks` columns above; `_row()` could
  create the backup row on a pk other than 1 after a rolled-back insert had advanced the sequence;
  `_check_integrity` iterated the *keys* of a dict this DRF version keys by index (`TypeError` - the check
  could never have reported anything but a crash); `destructive_steps()` listed an event-log prune that no
  old worker ever performed.
- **Restore stays atomic.** One `transaction.atomic()` around every destructive step of `perform_restore`;
  a test injects a failure after the first table and asserts all three tables are back as they were. The
  profiles restore still deletes every `Message` row - kept because the old worker did, now published in
  `docs/backup-subsystem.md` §3's step inventory and pinned by an inventory test per app.
- **Gate numbers after the change:** `manage.py check` 0 issues; `makemigrations --check --dry-run` clean;
  `ruff check` on every touched file clean; `pytest tests/test_backup.py` → **56 passed**; whole suite
  → **503 passed** (447 at Phase 3b plus exactly those 56). `PERMITTED_MODULE_LEVEL_SETUP` shrank from
  four modules to one, and `ENV_VAR_DOC` grew the four new backup settings.
- **Docs written:** `docs/backup-subsystem.md` (where each piece lives, the 24 routes, the three
  destructive-step lists, the job slot, file locations and the write-first rule, the error table, and how
  to run each part with the test that guards it) and `docs/backup-rotation.md` (why the committed key is
  weak, how to derive a strong one, publish-then-re-encrypt-then-retire, retiring the legacy reader, and
  what rotation does *not* fix). `docs/backup-duplication.md` keeps its survey numbers as provenance with a
  status note that prompt 06 has been carried out.

