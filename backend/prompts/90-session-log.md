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

### 2026-12-10 — Phase 3d, task 1 only (prompt 07 §1): the profile-picture read is contained

**Scope of this entry: `prompts/07-sub-shared-files.md` §1 (Task 1).** §2-§5 of that prompt
(upload hardening, serializer field exposure, `Globals`, `MessageView`) are **not** done here.
`tests/test_shared_files.py` was created for §1 and is where §2-§5 will extend it.

- **The route does authenticate**, and the report's first line is that fact, not the traversal:
  `GetProfilePictureView.get` opens with `check_authentication(request)` in a `try:` whose handler
  returns `authentication_failed(request)` (401 + the frozen body + cookie wipe). What it lacked
  was containment, not authentication.
- **The ledger's S15 claim needed measuring, and the measurement changed the fix.** With
  `files/profile_pictures/<str:path>` the supplied value is one segment, so: `%2e%2e` **does**
  arrive decoded as `..` and reaches `os.path.join` (v1.34 answered **500 HTML**, an uncaught
  `IsADirectoryError`), while every `%2f` spelling decodes **before the URL match** and was refused
  by the matcher (`404`), never by the view. The escape that actually disclosed data was
  **one segment naming a symlink**: `profile_pictures/link.png -> ../backups/int_bu_users.json`
  answered **200 with the internal user backup in the body**. The containment check is written to
  be independent of which of those facts is true on a given host: `realpath` +
  `os.path.commonpath`, NUL/absolute/drive/UNC/separator rejected outright, plus a type sniff and a
  byte cap.
- **One refusal shape.** Every rejection — traversal, NUL, missing, non-image, oversized — is the
  same `404 {"detail":"Not found."}`; the reason goes to the `azura` logger and never to the body,
  which is what makes "must not disclose whether a file exists outside the base" testable
  (`test_no_refusal_shape_reveals_what_exists_outside_the_base`). Consequence recorded in
  `docs/api/shared.md` §3/§8/§9: the route's authenticated **500 HTML on a missing file**, which §8
  had pinned as frozen behaviour, is now 404 — the 350 anonymous cells of §5 are unaffected
  (all 10 `files/profile_pictures/x.png` rows still pass: 401 for GET, 405 for the other verbs).
- **Content type from the bytes.** `FileResponse(open(...))` had taken the type from the filename
  and answered `image/png` for an SVG; Pillow's header read now gates the response to
  BMP/GIF/JPEG/PNG/WEBP, and the response carries `Content-Disposition: inline` with a sanitised
  name, `X-Content-Type-Options: nosniff` and `Cache-Control: private, max-age=…`. A polyglot
  PNG-with-HTML is served as `image/png` (measured, pinned) rather than refused: the header *is*
  PNG and no browser will execute it under that type with `nosniff` set.
- **Two new settings, documented like every other knob**: `PROFILE_PICTURE_MAX_SERVE_BYTES`
  (1 MiB default; the upload path only ever accepts 64 kb) and `PROFILE_PICTURE_CACHE_MAX_AGE`
  (3600), each with an `AZURA_*` environment name added to `ENV_VAR_DOC` in `tests/test_settings.py`
  and to `backend/settings_local.example.py` — the drift guard in `test_env_var_documentation_does_not_drift`
  fails otherwise. `shared/utils.py` now imports Pillow at module scope (it previously entered only
  through `models.ImageField`, invisible to an import sweep), so `tests/test_dependencies.py` gained one
  mapping entry, `"PIL": "Pillow"` in `IMPORT_TO_DISTRIBUTION` — the table's documented extension point
  for import-name ≠ distribution-name; without it both dependency guards reported PIL as undeclared.
- **§1.5 is recorded as a proposal.** The route stays mounted and GET-only; per-user ownership
  enforcement is *impossible* without a contract change because `get-active-profiles` hands
  every active user's `profile_picture` URL to any authenticated user, so the enforcement made
  real is containment + type + size. Static `MEDIA_URL` serving and signed URLs are written up in
  `docs/api/shared.md` §9 for the frontend/deploy owner to decide.
- **Gate numbers.** `manage.py check` 0 issues; `makemigrations --check --dry-run` clean (no model
  touched); `ruff check shared/tools.py shared/utils.py tests/` → **8 findings before, 8 after**
  (the bare-except `B904`s in `shared/tools.py` and `shared/utils.py` are untouched prompt-03 frozen
  shapes), and `ruff check tests/test_shared_files.py` is clean; `pytest tests/test_shared_files.py` →
  **19 passed**; against v1.34 the same file gives **10 failed, 9 passed** (`git stash -u` of the fix,
  run, `git stash pop`) — the failures include the symlink 200, the SVG 200, `image/jpeg` for a PNG,
  the missing `Cache-Control`, the oversized file, and the `os.path.join` grep guard. Whole suite →
  **521 passed, 1 failed** (baseline at v1.34 was 502 + 1): that one failure is **pre-existing at
  HEAD**, not from this work — `test_settings.py::test_legacy_secret_literals_are_not_in_tracked_source`
  trips on the literal `670019062215440` used as a fixture inside `tests/test_backup.py` (prompt 06's
  own key-rotation test). One-line remedy for whoever owns it: reuse `test_settings.LEGACY_BACKUP_ENCRYPTION_KEY`
  instead of the literal, or scope the scan to exclude that fixture — **not done here**, it is
  prompt 06's file and rule 2 of `prompts/README.md` forbids borrowing another prompt's scope.
  **(Superseded: repaired in the entry below, on the user's request, and by a different remedy than
  the two proposed here — read that entry, not this sentence.)**
- **Dev-server trap, twice in this session.** The suite owns one scratch database
  (`azura_scratch_test`, pinned by `tests/conftest.py`), so **two pytest sessions must never run
  concurrently** — the second one's `CREATE DATABASE` loses the race and every test in it errors at
  setup with `psycopg.errors.UniqueViolation … Key (datname)=(azura_scratch_test) already exists`,
  which looks like a code regression and is not. Run the whole suite alone. (`tests/conftest.py` is
  what keeps the blast radius small: its `pytest_configure` pins `azura_scratch_test` and refuses an
  `AZURA_TEST_DB_NAME` that names a database holding real data — `localhostdb`, `azura_scratch`,
  `azura_prodcopy`.)

### 2026-12-10 — prompt 02's secret-literal guard repaired, so the suite is now fully green

Asked for directly by the user, after the Phase 3d entry above recorded the failure as pre-existing.
Rule 2 of `prompts/README.md` forbids borrowing another prompt's scope *unasked*; a guard the owner
reports as failing is a repair, not a detour — and it is one file, `tests/test_backup.py`.

**Suite state after this entry: 522 passed, 0 failed** (it was 521 + 1, and 502 + 1 at v1.34).

- **Measured first.** The retired backup key is a **50-bit** integer, and
  `base64.b64encode(k.to_bytes(32, "big"))` coincides with `urlsafe_b64encode` for it — that is
  exactly the claim `tests/test_backup.py::test_a_full_32_byte_key_still_produces_a_usable_fernet_key`
  pins (§1.3 trap 1: a *full* 32-byte rotated key is where the two alphabets can diverge and where
  `Fernet()` used to raise).
- **The remedy is deletion of the dependency, not an exemption and not a second copy.** Both sites
  (`historical` in the encoding test, `v1` in
  `test_an_archive_written_with_a_previous_key_version_still_decrypts`) needed the **shape** of a
  retired key, never its digits: the rotation test only needs "a key other than the current one",
  and the encoding test only needs a value whose base64 carries no 62/63 group. Both now use
  `int.from_bytes(b"\x2a" * 6, "big")` — 46 bits, measured free of `+` and `/` because its 6-bit
  groups can only be 10 and 42 — next to the existing full 32-byte `b"\x11" * 32` value.
- **Why not the `from test_settings import LEGACY_BACKUP_ENCRYPTION_KEY` remedy proposed above**: no
  test module in this repo imports another (`tests/` has no `__init__.py`), so it would either
  instantiate `test_settings.py` a second time under a second module name or lean on pytest's own
  `sys.path` insertion; and it would leave a *second* copy of the retired secret in tracked source,
  which is the thing the guard exists to keep out. Exempting the file was rejected for the same
  reason in the opposite direction: the guard's docstring in `tests/test_settings.py` says the base64
  table is there because "a guard that carries the plaintext of what it hunts for would add a fresh
  tracked copy of all five secrets to the very commit whose job is to remove them".
- **Net effect on the tree: the digits appear in zero tracked `.py` files** (`git grep 670019062215440
  -- '*.py'` is empty). They stay where they are supposed to be: `backend/settings_local.py`
  (git-ignored, the live value), `prompts/` (excluded by `SECRET_SCAN_SKIP_DIRS` — it is the record of
  what was carried across) and `docs/backup-rotation.md` (not a scanned suffix).
- **Nothing about the real key got weaker.** `tests/test_settings.py::test_backup_encryption_key_is_never_rotated_by_accident`
  still reads it out of `backend/settings_local.py` and returns early on a fresh clone (the convention
  that file's own docstring states), and the §1.3 test now re-runs the coincidence claim against
  `settings.BACKUP_ENCRYPTION_KEY` when a v1-shaped key is configured: `if 0 < retired < 2 ** 64`.
  `backend/settings/base.py` defaults that setting to `0`, so a fresh clone skips it exactly like the
  settings guard does — and on this machine (settings_local present) it runs and passes, measured.
- **Gates for this repair:** the two §1.3 tests + all of `tests/test_settings.py` → **38 passed**;
  `ruff check tests/test_backup.py` → clean; `git grep` for the literal over tracked `.py` → empty;
  whole suite → **522 passed, 0 failed**. Still not committed.



### 2026-12-10 — Phase 3d §2 (prompts/07-sub-shared-files.md §2): the profile-picture **upload**

Same file as §1, same route family, opposite direction: `PUT edit-profile-picture`
decides what lands in `MEDIA_ROOT`. Nothing about the frozen contract moved — path,
verb, `{}` body, `401`, `405`, and the `500 str(str(serializer.errors))` error family
(`docs/api/shared.md` §3 row 15, §6 row 207 now upgraded from *not measured* to
*measured*; the write side is written up in `docs/api/shared.md` §10).

**Suite state after this entry: 545 passed, 0 failed** (522 before it; §1's file went
from 19 to 42 cells).

- **Measured first, on a correctly encoded multipart body** (see the trap below, which is
  why this route had never been exercised): `x.ps` (PostScript), `x.eps` (EPS carrying
  `(/evil-run { (exec) 12 eval } def)`) and `x.tif` were **accepted and written** into
  `profile_pictures/` — DRF's `ImageField` extension list is Pillow's *registered format*
  list, so `tif tiff ps eps avif blp bufr cur pcx dds fits …` are all admitted, and the
  serializer then used the client's own extension verbatim (`value.name.rsplit('.', 1)[1]`).
  A PNG with an appended `<html>` tail was stored **verbatim** (113 bytes, `<html` still
  inside); a JPEG with EXIF was stored **byte for byte** (699 in, 699 out) with tag
  `0x0131 = 'Azura-ELN camera'` readable back — i.e. the file §1's route serves to any
  authenticated user. `evil.svg`, `page.html` and `noext` *were* refused, by DRF.
  `FILE_UPLOAD_MAX_MEMORY_SIZE` / `DATA_UPLOAD_MAX_MEMORY_SIZE` appear in **zero**
  settings modules, so Django's 2 621 440 default governed every body.
- **The name source was the email, and `EmailField` allows a quoted local part with
  slashes in it**: the email `"../backups/x"@example.com` made the serializer build a
  name starting with a path into `backups`, and Django's storage collapsed it to
  `profile_pictures/x-at-example.com.png` — contained by accident, unguessable by design.
  4 of the 5 hostile emails in the new test happened to collapse to safe names at HEAD;
  only `..@evil".example.com` failed. The new name helper is provably safe instead.
- **The write side now does, in this order**: byte cap from
  `settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES` (64 kb, frozen wording kept) → Pillow magic-byte
  sniff against `PROFILE_PICTURE_UPLOAD_EXTENSIONS` (the same five formats §1 serves) →
  pixel budget `PROFILE_PICTURE_MAX_IMAGE_PIXELS` (a solid 4000×4000 PNG is 24 354 bytes
  on disk and 16 Mb of pixels; Pillow only *warns* below 22 369 621) → full `load()` +
  re-`save()` with `image.info.clear()`, which is what drops the polyglot tail and the
  EXIF/GPS → the stored name from `profile_picture_upload_name()`, scrubbed to
  `[A-Za-z0-9._-]` → and `finalize_profile_picture_write()` retiring the replaced file
  **after** the new one is on disk. `EditProfilePictureView` deleted the old picture
  *before* `serializer.save()` — the delete-before-save class prompts/06 §3.1 fixed for
  backups; reversing it forced the promotion helper, because with the old file still
  in place Django's `get_available_name` invents `boss-at-example_jUY28BD.com.png`
  (measured), which would churn the frontend's picture URL on every upload.
- **One extra hardening the prompt's ordering bullet implies**: an `OSError` from the
  storage layer used to escape DRF's dispatch (`Internal Server Error`, HTML body,
  traceback in a DEBUG deployment). It is now caught in the view, answered with the
  route's own envelope `500 {"detail":"The picture could not be saved!"}` and logged;
  the previous file, its bytes and the column pointing at it are measured intact, and
  §1's read route still serves them afterwards.
- **`DATA_UPLOAD_MAX_MEMORY_SIZE` was lowered to 2 Mb** (Django default 2 621 440). Every
  test still passes; the number is documented in `backend/settings_local.example.py` with
  its `AZURA_*` name, alongside `AZURA_PROFILE_PICTURE_MAX_UPLOAD_BYTES` /
  `AZURA_PROFILE_PICTURE_MAX_IMAGE_PIXELS` / `AZURA_FILE_UPLOAD_MAX_MEMORY_SIZE` /
  `AZURA_DATA_UPLOAD_MAX_MEMORY_SIZE` in `tests/test_settings.py::ENV_VAR_DOC` — the drift
  guard `test_env_var_documentation_does_not_drift` fails if either list is short.

- **The test trap that kept this route untested**: for a **PUT**,
  `Client.put(route, data={"profile_picture": <file>}, content_type=MULTIPART_CONTENT)`
  parses the body and delivers **no file** — Django only builds `POST`/`FILES` for
  `POST` (`HttpRequest._load_post_and_files` returns empty dicts for other verbs), and
  Django's `encode()` identity-checks the `_encode` sentinel, so the dict is
  *stringified* into the body. Measured: 67-byte body, `request.data == {}`, HTTP
  **200**, nothing written — a test written that way passes vacuously. `tests/` had this
  exact bug in its own throwaway probe and it took three runs to see it. Every §10 upload
  is `encode_multipart(BOUNDARY, {...})` handed over as bytes (219 bytes for the same
  picture, and the file then arrives as an `InMemoryUploadedFile`). The same reason
  `content_type="application/json"` + a JSON body is a *valid* way to test the non-file
  refusal path.
- **`@pytest.mark.django_db(transaction=True)` for the failing-write test**, because its
  subject is a rolled-back write: the plain `django_db` block keeps an aborted test-level
  transaction open and Django then refuses the follow-up query with
  `TransactionManagementError` — the harness, not the app. Worth remembering for any
  future test that provokes a storage or database failure.
- **Pillow gotcha in the tests**: `Image.open(bytes_like)` treats a `bytes` value as a
  *filename* (`is_path()`), which raised `ValueError: embedded null byte` on picture
  bytes; everything opened from memory is wrapped in `io.BytesIO`.
- **Gates.** `manage.py check` 0 issues; `makemigrations --check --dry-run` → *No changes
  detected* (no model touched: `profile_picture` stays
  `ImageField(blank=True, null=True, upload_to='profile_pictures')`);
  `ruff check` over `shared/tools.py shared/serializers.py shared/utils.py
  tests/test_shared_files.py tests/test_settings.py backend/settings/base.py` → **2 findings,
  both pre-existing** in `shared/serializers.py` (F401 unused `Lower`, F811 duplicate
  `urlsafe_base64_encode`; measured 2 at HEAD too, none introduced);
  `pytest tests/test_shared_files.py` → **42 passed**; whole suite → **545 passed**.
- **Before/after evidence** (`git stash push` of the production files only, so the new
  test file stayed put, run, `git stash pop`): `tests/test_shared_files.py` at the pre-§2
  state → **24 failed, 18 passed**, and the failures are exactly the findings above —
  all four `x.ps / x.eps / x.tif / x.TIF` cells, the size-cap/settings cell, EXIF +
  polyglot, the re-upload churn cell, the hostile-email cell that was not saved by luck,
  the client-filename cell, the failing-write cell, both grep guards, the helper allow-list
  and the settings-invariant cell. (§1's own 10 cells fail in the same run because that
  stash also reverted §1's read hardening; the whole §1 file is green after the pop.)
- **Not done, and recorded as proposals** (`docs/api/shared.md` §10): `413`/`415` for
  oversized/non-picture uploads (this route's frozen error family is the 500 envelope
  whose text the frontend parses); refusing a polyglot outright rather than sanitising it
  (JPEGs legitimately carry trailing bytes, so the check would reject real pictures);
  turning the silent `PUT {}` no-op 200 into a 400; and an opaque stored name
  (`profile_pictures/<user-id>.png`) that would decouple the URL from the email. Rule 2
  of `prompts/README.md`: proposals here, implementation belongs to the owner of the
  contract.


### 2026-12-10 — Prompt 07 §3–§5: field exposure (verify-only), the `Globals` row, `MessageView`

Closes prompts/07 §3, §4, §5 on top of §1–§2. `tests/test_shared_files.py` is one file for all
of prompt 07 and now holds **71 cells** (19 §1 + 23 §2 + 29 new); the §1 and §2 cells stayed green
throughout.

- **§3 was a verify task, and the prompt's premise did not survive it.** `fields = "__all__"` on
  five `User` serializers is real, and `UserBackupSerializer` really does carry `otp_base32` and
  `password` with no `extra_kwargs` — so the claim is **literally true and diagnostically wrong**:
  an AST scan of all four apps finds that class instantiated only in `shared/backup.py` and
  `shared/services.py`, never behind a route, so no client ever receives those fields; making them
  `write_only` would break the 2FA restore path, because the backup payload is the *only* channel
  for the seeds. The danger there is prompt 06's (where the key and the dump sit), not this one.
  Per-route serializer field table + verdict in `docs/api/shared.md` §13; pinned by the 9 §3 cells
  (`test_the_route_that_returns_every_user_returns_no_secret`,
  `test_the_two_public_profile_routes_expose_the_frozen_five_and_nine`,
  `test_edit_profile_success_body_is_the_same_14_keys`,
  `test_no_put_body_can_write_a_secret_through_edit_profile`,
  `test_the_message_list_carries_the_recipient_uuid_and_nothing_more`, two `Meta`-literal backup cells
  read out of the source with `ast`, and the route sweep
  `test_no_message_or_profile_route_returns_a_user_secret`). Consequence for §7's gate: **"the
  field-exposure tests must fail against the original code" does not apply to §3** — 8 of the 9 §3
  cells pass at HEAD, because there was nothing to fix there.
- **§4 — created the row instead of relaxing the read.** New file
  `shared/migrations/0002_globals_singleton.py` (46 lines, `RunPython` only, no `AlterField`:
  `makemigrations --check --dry-run` still says *No changes detected*) inserts `Globals(pk=1)`;
  its reverse deletes nothing, so rolling `shared` back to `0001` cannot eat a live configuration row
  — `test_the_seed_is_a_data_migration_whose_reverse_deletes_nothing` pins both halves by reading the
  migration module.
  - **Refused** the prompt's "call `ensure_globals_row()` at every read site". Every existing read
    site is a *measured contract answer* — the `Europe/Amsterdam` fallback, the fail-closed 2FA
    behaviour and the empty-body 200 on `get-globals` are what the frontend sees today, and silently
    creating a row would change all three at once. `get_globals()` keeps raising; `ensure_globals_row()`
    exists for explicit repair callers only, and
    `test_no_handler_on_the_read_path_silently_creates_the_row` (AST over the four apps) fails the
    moment a handler starts calling it.
  - **Trap for the next session:** that `RunPython` means `Globals.objects.create()` now raises
    `UniqueViolation` everywhere. Every fixture and management command must use `get_or_create` /
    `get(pk=1)`; this is why `tests/test_migrations_baseline.py`'s `baseline` fixture changed from
    `Globals.objects.create()` to `Globals.objects.get(pk=1)` — it was creating a second row *because*
    it had to work before the seed existed.
  - **`fileserver_path` premise disproven**: there is no attribute *read* of it anywhere in the four
    apps — the value is a display string the API round-trips verbatim
    (`test_fileserver_path_travels_verbatim_from_the_body_to_every_authenticated_user`), and
    `test_nothing_in_the_tree_consumes_fileserver_path_yet` fails if future code wires it into a path
    operation before a decision has been written down. The 6 parametrised cells pin `?spr=1` as the only
    gate on each writable field, and
    `test_write_only_means_response_side_the_feed_credential_is_still_writable` pins that `write_only`
    here means *response-side only*: `ical_password` stays writable over the same PUT, which is why
    `docs/api/shared.md` §13's verdict is about the response, not the field.

- **§5 — `MessageView` is one class on three routes** (`shared/urls.py:28-30`: `send-message`,
  `get-messages`, `delete-message`) that implements `post` (send), `get` (list) and `put` (delete).
  Measured authenticated: **all nine route×verb cells are live** — only `DELETE` and `PATCH` are 405 —
  so **6 of the 9 run the wrong job** (`POST delete-message` *sends*, `GET send-message` *lists*, …):
  the verb, not the path, decides. "Restrict the verb" from the prompt is therefore not available; the
  matrix is pinned by `test_the_three_message_routes_are_the_same_class_and_only_two_verbs_are_405`
  and recorded as a proposal in `docs/api/shared.md` §11, not implemented — that is a contract change.
  The three real findings, each pinned: **read** is scoped
  (`to_user_id__exact=payload['id']`, and the read-marking reuses that same queryset rather than the
  whole table), **delete** compares the recipient *after* fetching by the bare id in the body (hence
  500 `Not recipient of message to be deleted!` and a surviving row — folding the check into the lookup is
  proposed, not done), and **sender** is a `CharField(max_length=4)` overwritten with `payload['tag']`,
  so unspoofable over the API but not bound to a row either (FK conversion proposed, not done).
- **The only §5 production change was untested, and this audit caught that.** The superuser broadcast
  in `shared/tools.py` (`to_user` empty → one row per active user) read `form_copy = form` — one dict
  aliased into every iteration — and ran outside any transaction, so a recipient rejected part-way left
  the earlier ones holding a copy while the response said 500. It is now `dict(form)` inside
  `transaction.atomic()`; both response shapes are unchanged. New cell
  `test_a_broadcast_rejected_halfway_writes_no_rows` injects the rejection into
  `MessageSerializer.save` on the **second** recipient — the same failure-injection style §2 used for
  `FileSystemStorage._save` — and asserts the row count afterwards. Against the original code it fails
  with `AssertionError: [('boss', 'broadcast')]`; after, it passes.
- **The migration changed a document that had already been signed off.** `docs/migration-runbook.md`
  §0/§5 re-measured 2026-12-10 against the Phase-2 rehearsal database `azura_scratch` (read-only only):
  `migrate shared --plan` → exactly one planned operation; `migrate --check` → **exit 1** (it was 0);
  `showmigrations shared` → `[X] 0001_initial` + `[ ] 0002_globals_singleton`;
  `scripts/schema_diff.py --a azura_scratch --b azura_prodcopy` → **exit 0, 0 structural differences**
  (the migration is data-only, so the drift figure is untouched). So on the deployed database `migrate`
  is no longer a total no-op: it applies exactly this one data-only migration, `--check` exits 1 until it
  is applied, and `--fake-initial` is still neither needed nor allowed. New trap recorded: a *stale*
  recorded `shared 0002_backupeventlog` and a *live* `shared 0002_globals_singleton` share the number
  `0002` — Django matches by **name**, so they do not collide, but the §4 cleanup must keep deleting
  explicit `(app, name)` pairs; `like '0002%'` would delete a live migration's row.
- **Housekeeping.** Deleted `tests/test_zz_probe.py` — a throwaway measurement probe from §1–§2, never
  committed, mutates no settings, and every number it produced is already in a docstring. Removed the
  unused `User` import and three unused bindings ruff found in the test file. Added `raise ... from None`
  at `shared/tools.py:475` to restore B904 parity in that module (4→5→4).
- **Gates (all re-run 2026-12-10).** `manage.py check` → no issues, 0 silenced;
  `makemigrations --check --dry-run` → *No changes detected*; `ruff check shared/tools.py
  shared/utils.py shared/serializers.py shared/models.py` → **9 findings, identical at HEAD** (F401
  unused `Lower` + F811 duplicate `urlsafe_base64_encode` in `serializers.py`, 7× B904) — none introduced;
  the §2 entry's "2 findings" came from a narrower file set, so read that number as scoped;
  `ruff check tests/test_shared_files.py` → clean, `ruff format` applied to **that file only** (the four
  shared modules are unformatted at HEAD and stay that way, so the diff stays reviewable);
  `pytest tests/test_shared_files.py` → **71 passed**; whole suite → **574 passed**; `Pillow 12.3.0`.
- **Before/after, as §7 asks** (`git stash push -u` of the seven production paths *including* the
  untracked migration, test file left in place, run, `git stash pop`): the pre-§3 state → **36 failed,
  34 passed**; after → **71 passed**. The 36 are §1's read cells, §2's write cells, and the §4/§5 cells
  that need a singleton row. The one §3-named failure is `test_the_globals_response_never_carries_the_feed_password`:
  at HEAD the response is the frozen empty 200 (`sorted(json_of(response)) == []`), so the feed password
  is not leaked — but nothing is served either. Two AST guards
  (`test_no_handler_on_the_read_path_silently_creates_the_row`,
  `test_nothing_in_the_tree_consumes_fileserver_path_yet`) **pass vacuously at HEAD**: they are decision
  guards against future edits, not before/after evidence — do not count them as proof.
- **Scratch-database rules still hold** (prompts/07 §1–§2 entry): one pytest session at a time on
  `azura_scratch_test`; never run the suite and a targeted file in parallel.


### 2026-12-11 — Prompt 09 (Phase 4b): category access control — the grandchild leak (C1) closed

`prompts/09-sub-resources-access.md`, the other half of Phase 4 (`resources/views.py`).

- **Reproduced before touching anything** (`tests/test_resources_access.py` written first, run
  against the untouched mixin): **19 failed, 11 passed**, and the failures are the evidence
  prompt 09 §9 asks for —
  `AssertionError: the grandchild of an excluded root stayed visible: ['Grandchild', 'Other', 'OtherChild']`;
  `{'categories': 3, 'recipes': 1, 'qualifications': 2, 'tools': 2, ...}` (the hidden category still
  shipping its recipe and its qualification); `assert {'KidOfInactive'} == set()` (a filtered queryset
  hiding an inactive-but-restricting parent from the walk); the cycle test's
  `getRestrictedCategories did not return within 5s - the pre-fix walk spins forever on a parent cycle`
  (a `SIGALRM` watchdog, not a hang); and
  `{173: '        print(excluded_categories | excluded_children)'}` for the `print()` guard.
  The `runsheets` door was measured the same way, after the mixin was already fixed:
  `POST /api/add-step` from `rec-Root` answered **200** with `"process_category":"Root"` in the body.
- **The fix** (`resources/views.py`, `RestrictedCategoriesMixin`): visibility iff the row **and every
  ancestor** grant the session's mask; the mark is the row asked about, not the ancestor the loop
  happened to test (that was C1); the tree shape comes from **one**
  `.values('id','parent_id_id','restrict_access','runsheet_access')` query, with each unresolved ancestor
  level costing one more; the result is **pk text** (`category_id_text`) so the guards holding a `str`,
  a `uuid` or a `ProcessCategory` instance compare like for like; masks compare as bit arithmetic
  (`(category_mask & ~user_mask) == 0`) inside a declared `ACCESS_MASK_BITS = 32` domain, out-of-domain
  masks never granted and logged (`access_mask_out_of_domain`,
  `logging.getLogger("azura.resources")`); the self-FK walk is cycle-guarded; `get_prefix_list` validates
  the mask against type, sign, domain and `PREFIX_ALPHABET` before mapping it (C32's `alphabet[26]`
  `IndexError` → diagnosed `ValueError`); the `print()` is gone; the response querysets carry
  `select_related('parent_id')`.
- **The eight §5 write guards went live**, all refused with the envelope the routes already use for a
  prevented condition — HTTP 500, `{"detail": "<the view's own message>"}` — with **nothing written**;
  the same calls still succeed for the unrestricted `controller` session, so the fix narrows access
- **Decisions, as §4 requires them stated.** (1) A filtered queryset: ancestors are **resolved from the
  DB** first, so an inactive-but-restricting parent is honoured, and an ancestor that cannot be resolved
  at all is **excluded** — fail closed. (2) Mask width: the domain is declared and guarded. Today
  `PositiveIntegerField` maxes at 2³¹−1, so no *column* can exceed 32 bits — but `payload['acc']` is a
  **claim**, and a 33-bit claim does reach the comparison: pre-fix it shifted every bit position and
  **granted** a category requiring bit 30 to a session holding bits 32 and 31. Post-fix the whole scope
  is hidden for an unusable claim mask (`test_an_oversized_session_mask_cannot_shift_a_bit_position`),
  the stricter of the two fail-closed readings; widening the fields means widening `ACCESS_MASK_BITS`
  deliberately, together with the tests.
- **Refused, and why (§9 item 4).** `POST get-processrecipes` for a hidden category still answers the JSON
  **list** `[]`. Its guard now resolves, which makes the `return Response({}, 200)` branch reachable —
  but that branch answers a JSON **object**, a response-shape change the frozen frontend was never asked
  for, so it was left unreachable with a comment in place (`resources/views.py:486-493`) and written up
  in `docs/api/resources.md` §6.1 as decision D2.
- **The one line outside `resources/`.** `runsheets/views.py:782` is the §5 "same leak through a different
  door": it already called the mixin and already raised `'No access to category that the recipe belongs to!'`,
  and only its comparison was dead, so the fix is the same `category_id_text(...)` normalisation the
  other guards use (`runsheets/views.py:20` already imported from `resources.views`, no new dependency).
  Flagged for the operator because **prompt 13 owns the rest of that app**. No other `runsheets` path
  changed; `get-runsheet-data`'s scan (`:1237`, `:1245`) needed no edit and became transitive on its own.
- **`payload['acc']` staleness — reported, not implemented (§6's second ask).** The claims are minted at
  login in `shared/views.py:252-260` (`'res': user.restrict_access`, `'acc': user.runsheet_access`) and read
  back out of the cookie on every request by `check_authentication` (`shared/views.py:30-48`): the JWT
  carries the value **as of token issue**, so revoking a user's prefix access has no effect until the token
  expires — 8 hours by default (`AUTH_LOGIN_COOKIE_MAX_AGE`). The intended design is still visible in the
  file: `check_authentication_staff` / `check_authentication_superuser` carry the comment
  "check database every time; do not allow wait for jwt to expire" with the database re-read **commented
  out** (`shared/views.py:55-61`, `:67-…`), i.e. `stf`/`spr` are claim-trusted too. Proposal for whichever
  prompt owns auth: re-read `restrict_access`/`runsheet_access` from the row inside `check_authentication`
  (or in the mixin, which already has the `id` claim); if a per-request SELECT is unacceptable, bind a
  session epoch/version claim and invalidate it on any access change, or shorten token lifetime for
  restricted users. Same defect class as **S14** (`00-CONTEXT.md` §6.2) — fix it once, in `shared`, not per
  app.

  instead of blocking the endpoints. Two prompt-08 pins that froze the leak were re-pinned
  (`test_category_visibility_of_the_three_users`, `test_hiding_a_category_hides_its_recipes_and_qualifications`),
  one renamed and inverted (`test_a_restricted_controller_writes_through_…` →
  `…_cannot_write_through_…`), and two cost pins re-measured (scan 6 → 2, `user_b`'s
  `get-active-resources` 12 → 7).

- **Query budget, before/after (§9 item 5).** Measured with `django.test.utils.CaptureQueriesContext`: a
  10-category tree cost **11** queries and a 100-category tree **200** — the `2 + #rows_with_a_parent`
  shape prompt 08 §8 predicted — and after, **both cost the same 2** (1 scan + 1 response), with an
  unrestricted session still paying **1**.
  `test_the_query_budget_of_a_100_category_tree_does_not_grow_with_the_rows` pins the flatness. The
  qualification-per-row cost (`ToolQualification.object_type`, a property over a FK) is untouched: prompt
  10's.
- **Gates.** `manage.py check` → *no issues, 0 silenced*; `pytest tests/test_resources_access.py -q` →
  **32 passed**; `pytest -q` → **738 passed**; `grep -rnE '^\s*print\(' --include='*.py' resources` →
  **no matches** (exit 1). Pitfall re-confirmed the hard way: launching `pytest -q` and
  `pytest tests/test_resources_access.py -q` in the same tool batch collided on the scratch database and
  produced a run of collection `E`s; re-run sequentially.
- **Contract surface documented.** `docs/api/resources.md` §6 re-titled "Phase 4a: measured, then fixed
  by prompt 09" with the leak row marked, new **§6.1 "The corrected contract"** carrying the fixed truth
  table (`user_b` → `Other, OtherChild`; `get-active-resources` 2/0/1), the eight refusals, the fail-closed
  decisions, the mask-domain guard, the runsheets door and the refused D2 shape change; §7's `print()` bullet
  and §8's counts now carry Phase-4a and post-09 numbers side by side; §10 maps the re-pinned and renamed
  tests. `00-CONTEXT.md` §6.3: **C1 closed**, **C2 partly closed** (the `alphabet[i]` overflow; duplicate-prefix
  races stay prompt 10's), **C20** annotated for the one `print()` removed.


### 2026-12-15 — Phase 5b (prompt 12): the header/group area is split, and the lifecycle is named

- **`runsheets/views.py` (1287 lines) is gone**, replaced by the `runsheets/views/` package:
  `__init__.py` (re-exports, so `urls.py` is never edited), `_base.py` (the mixin, the guard
  chain, the code allocator), `headers.py` (7 classes), `groups.py` (3 classes) and
  `_legacy.py` (the 10 classes prompts 13/14 own). The split was committed **before** any
  behaviour changed, after an AST comparison proved every moved class identical — two commits,
  so a reviewer can separate "moved" from "changed".
- **A package and a module cannot share a name.** `runsheets.views` (package) and
  `runsheets/views.py` cannot coexist, which forced the decision the plan had left open: the
  ten not-yet-split classes travel to `_legacy.py` instead of staying behind. `_legacy.py`
  must be empty after prompt 14; `docs/runsheets-split-plan.md` §5 is amended to say that
  prompt 12 took `groups.py` as well (prompt 12 §4 owns the group findings) and that the
  prefix helper went to `shared/utils.py` rather than the planned `runsheets/prefixes.py`.
- **`get_prefix_list` is one copy now** (`shared/utils.py`, with `ACCESS_MASK_BITS` and
  `PREFIX_ALPHABET`), imported by `resources/views.py` and by both runsheets modules — **F10**
  closed, and the two apps can no longer drift apart on the bit-position rule.
- **`Header.state` has names.** `runsheets/enums.py::HeaderState` (DRAFT/ACTIVE/CLOSED) with
  `STATE_DOMAIN`, `LEGAL_TRANSITIONS` (reflexive on purpose — `edit-header` re-sends the whole
  sheet, so a same-state edit must stay 200), `state_is_known` and `transition_is_legal`.
  Read by `runsheets` (create, list filter, seven guards) **and** by `scheduling`
  (`views.py:91`, `utils.py:848`), which is the point: the scheduler's `state=1` and the
  list's `state__lte=1` are one contract read twice, and now they say so. Two new 400s
  (`Unknown experiment sheet state!`, `Experiment sheet state transition is not allowed!`);
  `docs/runsheet-states.md` is the table. **F8** closed.
- **`Header.code` allocation is transactional.** `next_header_code()` reads `Max('code')`
  inside the caller's transaction; `create_header_atomically()` retries a **code** collision
  per `atomic()` up to 5 times and lets any other `IntegrityError` through, classified by the
  psycopg constraint name. Retry-on-`IntegrityError` was chosen over `select_for_update` or a
  sequence: a `MAX` read locks nothing, table-wide locking serialises every create, and the
  codes stay contiguous — the frontend types `code`. Cost, documented not designed around: a
  code whose loser rolled back is reused, and nothing reclaims a code above the maximum.
- **The copy path no longer leaks.** `create-header`'s `code_copy` checked only the
  *destination* prefix, so knowing someone else's code was enough to read their title, budget
  code, description and filenames into a sheet you own; the source now clears the same list.
  The copy's groups and steps are stamped with the **destination** prefix, which also fixes
  C12's sheet/prefix inconsistency. Both are new refusals for calls that previously leaked,
  never for legal ones — which is why the contract suite did not move.
- **Four write paths are atomic now**: `create-header` (both paths), `create-random-headers`,
  `edit-groups`, `delete-group`. **F3** partly closed; the step routes stay with prompt 13.
- **`Group._meta.ordering = ("id",)`** (migration `runsheets/0002_alter_group_options.py`,
  `AlterModelOptions`, no new column). `Group.id` is the bit position of
  `Step.selected_groups`, so the ordering was a contract held up by a comment and three
  `order_by('id')` call sites; the explicit calls stay.
- **Two verdicts asked for in writing:** `delete-group` does **not** leave a dangling bitmask
  (the unfinished steps' `selection_method`/`selected_groups` are cleared before the delete,
  finished steps keep their record) and `delete-header`'s cascade is Postgres `CASCADE`, not a
  Python loop — **10 queries at both 26 rows and 8 rows**, constant cost.
- **New defect found, reported not fixed:** `create-random-headers` HTML-500s on an empty
  `Step` table (`random.randint(0, len(steps)-1)` → `randint(0, -1)`), so a superuser on a
  fresh database cannot seed sheets at all. Pinned, not guarded: "copy nothing" is a product
  decision.
- **Tests.** `tests/test_runsheets_contract.py` **not edited**: 140 green before and after the
  behaviour changes, which is the evidence that nothing pinned moved by accident.
  `tests/test_runsheets_headers.py` added: **27 tests**. Suite **907 → 934 passed**.
- **Tooling note, twice costly:** the terminal in this IDE returned stale or empty output for
  several commands and one turn ended without a tool call being seen. What worked was writing
  scripts and commit messages with the editor, running them with output redirected to a file
  under `.tmp/`, and reading the file back.

### 2026-12-12 — Phase 5a (prompt 11): `runsheets` contract frozen, 140 pins, `Step.name` verdict

- **`tests/test_runsheets_contract.py` added: 140 tests.** Suite **767 → 906 passed**;
  `manage.py check` clean; `ruff check` clean on the new file. No application file touched.
  Surface pinned: **28 paths / 30 route-verb rows**, 49 bare `except:` in `views.py` (+1 commented
  at `:796`) and 2 in `utils.py`, **zero `print()`**, **zero `transaction` usage in the whole app**.
- **Prompt 11 §6's N+1 prediction is false.** `get-runsheet-data` costs **6 queries at 5 steps and
  at 200 steps**: `StepSerializer.header_id` resolves to the `header_id_id` attname, so the FK is
  never dereferenced. The linear ones are elsewhere: `delete-step` = 1 DELETE + **one UPDATE per
  later row** (12 steps → 11 UPDATEs), `move-step` = **one UPDATE per row of the sheet**
  (`views.py:1118-1119, 1193-1195`). Both costs are pinned so prompt 13 batches them knowingly.
- **"Finished" is `operator_stop != ""`, never `stop != sentinel`.** A step with a real `stop` date
  and an empty `operator_stop` stays editable, movable and deletable (`views.py:866, 1089, 1144`).
  Any prompt that keys on the date instead changes what users may delete.
- **`create-runsheets-internal-backup` is broken on any non-trivial database (new defect, F14).**
  `shared/backup.py::write_payload` `json.dump`s `serializer.data`; with `fields = "__all__"` the
  `header_id` of `GroupBackupSerializer` / `StepBackupSerializer` is a **raw `UUID`**, so the route
  answers Django's HTML 500 the moment a `Group` or `Step` row exists. Prompt 06's pickle codec
  never noticed, and `tests/test_backup.py` only ever round-tripped domains without a UUID FK.
  Pinned by `test_internal_backup_crashes_as_soon_as_a_group_or_step_row_exists`; the fix belongs
  to whichever prompt owns `shared/backup.py` (a `UUID`-aware encoder, or `str(...)` in the two
  serializers).
- **`get-utilization-data` is a CSV in a JSON costume.** `Response.data` is set to
  `to_csv(index=False)`, so the renderer quotes it: `json.loads` must run before parsing. An empty
  month is **200 with an empty body and no `Content-Type` header at all** — the only signal that
  distinguishes "no rows" from "one empty row". `Sample amount` is **always 0** (`utils.py:80`
  assigns through `.iat[...]` into a copy, `:81` swallows the reason), and the ten report flags are
  validated only when rows exist (same body: 200 empty / HTML 500 with rows).
- **`update-header` writes microseconds, `create-header` writes whole minutes** — same `last_update`
  column, two precisions, so a pinged sheet no longer compares equal to its own `created`.
- **C22 re-confirmed false on this checkout** (`docs/step-name-column.md`): `runsheets_step` has
  **34 columns and no `name`** (`Field.set_attributes_from_name` keeps the first binding of the
  `process_category = name = …` chain at `models.py:52`). Phase 2 already closed it from the
  migration and a schema dump (`tests/test_migrations_baseline.py::
  test_step_has_no_stray_name_column_c22_is_false`, `00-CONTEXT.md` §6.3); what is new here is the
  live-schema half prompt 11 §3 asks to keep —
  `tests/test_runsheets_contract.py::test_step_has_no_stray_name_column_defect_c22_is_false`
  introspects `runsheets_step` and asserts `FieldDoesNotExist`. Nothing reads `Step.name`; the
  `header['name']` hits in `scheduling/utils.py` are the header's owner tag. No migration is needed —
  only the chained assignment should ever be cleaned up.
- **`models.CharField.register_lookup(Length, 'length')` (`models.py:6`) cannot be deleted:** its
  only user is **another app**, `scheduling/views.py:91` (`operator_stop__length__lt=1`). Same
  warning applies to `get_prefix_list`, a verbatim copy of `resources/views.py:84` with 17 call
  sites, whose `alphabet[i]` overflow (C2) is reachable from `runsheets` too
  (`test_prefix_mask_overflow_answers_html_500`).
- **No app imports `runsheets.views`** (verified repo-wide), so the split layout of prompt 11 §5 is
  unconstrained; the coupling is to `runsheets.models` / `runsheets.serializers`
  (`scheduling/models.py:2`, `views.py:6-7`, `services.py:20`, `utils.py:40`). The hidden cost of
  the split is **`cython/setup.py`**, which lists every compiled module explicitly — each new
  `views/*.py` needs an `Extension(...)` in the same commit, and no test catches it.
- **Prompt 11 §4.3's schema proposal is written but deliberately not applied**
  (`docs/api/runsheets.md` §6.1): the seven date columns stay `NOT NULL` except
  `Header.activation_date`, which is the only honest `null=True` candidate; the 1990 sentinel on
  `Step.start`/`stop` is load-bearing in **two** apps (`runsheets/utils.py:72-82` filters the
  report window on it, `scheduling/utils.py:639-640` re-creates it with `fillna(pd.Timestamp
  ("19900101"))`), so a normalise-to-NULL migration must ship together with the prompt-13
  serializer change, the prompt-14 window rewrite and the prompt-16 fallback removal. **Waiting for
  approval** — it changes what the API returns for every unstarted step.
- **`docs/api/runsheets.md`, `docs/runsheets-split-plan.md`, `docs/step-name-column.md` written.**
  The plan keeps prompt 11 §5's prescribed target layout (a `runsheets/views/` package with
  `__init__.py` re-exports, so `urls.py` is never edited), adds `_base.py` for the shared mixin and
  `runsheets/prefixes.py` for the duplicated prefix helper, and lists the ten contract invariants a
  split must not move plus the per-prompt test mapping (12 → headers, 13 → steps/groups/notes/data,
  14 → utilization).
- **Django 6.1 introspection pitfall (re-confirmed, cost two failed runs):** `Options.db` and
  `DatabaseIntrospection.get_columns` are **gone**; read a live schema with
  `connection.introspection.get_table_description(cursor, Model._meta.db_table)`.
- `00-CONTEXT.md` §6.3: **C22 already closed (Phase 2)** — re-verified here, no ledger change.
  §6.2 **S14 re-confirmed for a third app** — the `runsheets` guards trust `stf`/`spr`/`res`/`acc`
  claims, and `reassign-header` is the only route that reads the caller's `User` row instead.

### 2026-12-15 — Phase 5c complete (prompt 13): the step/note area is split, the write race is locked, and §3's validations are enforced

Prompt 13 (Phase 5c) owned `AddStepView`, `EditStepView`, `StartStopStepView`,
`CancelStartView`, `DeleteStep`, `MoveStepView`, `AddNoteView`, `DeleteNoteView` and
`GetRunsheetData`, in commits A–G (plan A–H; `docs/api/runsheets.md` §14 is the running
record). The contract suite was the safety net throughout: it stayed green through every
commit, and the **only** pin edited was the one the user's ruling un-froze (§14.3). Suite
**951 passed**; prompt 13's new `tests/test_runsheets_steps.py` carries 14 tests, and the
contract suite stayed at **140** (one pin rewritten by the ruling, none added or removed).

- **The split (§6), verbatim first.** `_legacy.py` became `views/steps.py` (the six step
  classes + `groups_worker`, which belongs to `StartStopStepView`), `views/notes.py`
  (`AddNoteView`/`DeleteNoteView`) and `views/data.py` (`GetRunsheetData`);
  `views/__init__.py` re-exports every name `urls.py` imports, so `urls.py` was never
  edited. The contract suite ran immediately after the move and before any behaviour
  change, so a broken re-export could not hide behind a later edit. The bare `except:`
  families were then narrowed to the `_base` vocabulary (`AUTH_ERRORS`, `LOOKUP_ERRORS`,
  `row_or_not_found`, `locked_row_or_not_found`) with **no input-driven status code
  moved**; `print()` is gone from the whole `views/` package (F4 stays false).
- **§1's `json.loads` verdict, with evidence.** The note paths are **live and
  functional** — not dead, not 500ing: `Step.notes` and `Step.stop_groups` hold a JSON
  *string* (the writer does `json.dumps(list)` into the JSONField, so
  `jsonb_typeof = 'string'`), and the reader's `json.loads` is the correct decoder, not a
  re-parse of an ORM value. `Header.filenames` and `Step.custom_settings` are real JSON.
  Normalising notes/stop_groups to true JSON would change the wire response (the client
  decodes twice today), so it is a **frozen-contract change, deferred**
  (`docs/api/runsheets.md` §5); the `pd.read_json(stop_groups)` half stays with prompt 14.
  **C21** carries this verdict in `00-CONTEXT.md` §6.3.
- **§2's ordinal invariant.** `Step.previous_id` is now `NOT NULL` (`default=0`) with
  `UniqueConstraint(header_id, previous_id)` named `unique_step_ordinal_per_sheet`; a
  sheet holds exactly `0..n-1`, once each. `renumber_broken_sheets` (migration `0003`)
  repairs existing sheets *before* the constraint is built (`0004`), NULL rows placed last
  by id. `renumber_sheet` writes **only the rows whose ordinal changed**, in two batched
  UPDATEs (park-then-place — PostgreSQL checks the unique index row by row *inside* one
  statement, so a permutation written in one statement can violate it mid-statement; the
  move/delete contract tests caught this), which keeps the delete/move query-cost pins
  constant however big the sheet. Every renumbering writer holds the **header-row lock**
  (`lock_header`) for the whole read-compute-write. The dev dump holds **no** NULL or
  duplicate ordinals, so the repair is a standing instrument there, not a cleanup.
- **§4/§5's write race — the fix chosen and why.** There was **no locking** between the
  step routes and the scheduling worker, and the note routes did a bare read-modify-write
  of `notes`, so two annotators could lose one of their notes and a note written mid-stop
  could land a stale full-object `save()` over a committed stop (`operator_stop` back to
  `''` is exactly what makes the scheduler re-run a finished step). The fix is a **global
  lock order — Header first, then Step** — stated once in `_base.locked_row_or_not_found`
  and mirrored in `integrity.py`: the renumbering writers plus `edit-step`/`startstop-step`
  take the header lock, while `cancelstart-step` and the note routes take step-row locks
  only, so no two writers can close a cycle. A lock failure is **not** remapped to a
  400/404 (it stays a 500, commit B's precedent), so no pinned refusal body moved. Both
  interleavings are forced **deterministically** via `wait_for_blocked_step_writer` (polls
  `pg_locks` until the other session is visibly blocked on the step row, then commits);
  measured against the pre-E code, both tests fail with the defect they name. **Reported,
  not fixed (C16 precedent):** the guard reads that happen *before* the locks still read
  pre-lock rows, and the scheduler's own stale snapshot (the worker half of §4) stays open
  — the worker never writes `Step` rows, and retracting items it computed is prompt 16's
  gated territory.
- **§5's `GetRunsheetData` query cost — the `select_related` question, answered.** The
  response is pinned cell-by-cell against a multi-header/group/step fixture (nested keys,
  list orderings, the `1990-01-01T00:00` sentinel, the null representation of the nullable
  columns, the §1 double-encoded wire cells). The endpoint is **6 SQL queries at 5 steps
  and at 200 steps** (`test_get_runsheet_data_query_cost_is_constant`): no FK is
  dereferenced per row (`header_id` resolves to the attname), so there is **no per-row
  fetch to prefetch** and no `select_related`/`prefetch_related` was added — before and
  after are the same 6.
- **§3's write validations — commit F, then the ruling (commit G).** Enforced at the write
  path: `add-step` refuses a missing recipe (**404** `Recipe not found!`, was an HTML 500
  on `recipe.name` of `None`) and a recipe whose category is inactive (**400** `Category is
  not active!`); `edit-step` refuses a `selection_method` outside 0..5 (**400**
  `Selection method is out of range!` — above 5 the scheduler falls through to "all
  groups", F9); `Step.batch_size` carries `MinValueValidator(1)` (the mirror of resources'
  C9 fix) with migration `0006` repairing existing 0s and reporting NULLs. Commit F
  **reported** the two rules it could not enforce; the **user then ruled** (commit G
  `f944ca7`): **enforce the `*_needed` capability rule, and refuse `chain_needed=True` when
  the step's chain capability is off.** `edit-step` now refuses a `*_needed` flag whose
  capability twin is off — all four pairs (`NEEDED_CAPABILITY_PAIRS`:
  tool/operator/dependency/**chain**) — with **400** `{"detail":"<Capability> function is
  not available for this step!"}`. The check sits inside the header→step transaction after
  the locked fetch, so the capability compared is the committed one and the guard adds no
  query. The two pins the ruling un-froze are **rewritten, not deleted**: the twelve-key
  pin's step now carries `tool=True` (its subject — which keys are dropped — unchanged),
  and the commit-F tripwire became
  `test_edit_step_refuses_a_needed_flag_without_its_capability` (all four pairs refuse;
  acceptance when the capability is on). Pre-existing inconsistent rows are **not**
  rewritten — `report_step_values` still counts them (zero in the dev dump).
- **The `chain_needed` / `strict_prioritization` mismatch, stated plainly.**
  `scheduling/utils_mixin.py:121` disables chaining entirely unless the scheduling *run*
  has `strict_prioritization` on, so a step with `chain_needed=True` gets nothing from a
  non-strict run and no error. The ruling enforced the *capability* half at the write path
  (chain_needed on a chain=False step is now refused); the *runtime* mismatch is per-run
  scheduler config no migration can see, so it stays **reported** — prompt 16's territory.
  `report_step_values` counts the affected population (`chain_needed`).
- **Migration half.** `runsheets/integrity.py` gained `normalise_step_batch_size` (repairs
  `batch_size < 1` → 1, idempotent) and `report_step_values` (eight counts, rewrites
  nothing), called by migration `0006_step_integrity_repairs`. Every count is **zero** in
  the deployed dev dump (9 step rows over 2 sheets), so on the deployed data the migration
  is a standing instrument, not a cleanup. `makemigrations --check` is clean — no schema
  change in commit G (the eight capability/needed columns are already `NOT NULL`
  `default=False`).
- **Defect ledger.** **C3** is closed for the runsheets writers (every header/group/step/
  note write is atomic, under the §14.1 lock order); the scheduling item-write half
  remains. **C21** carries §1's verdict (above). No other ledger row moved.
- **Docs.** `docs/api/runsheets.md` §14 records the whole phase — §14 the commit list,
  §14.1 the lock-order table, §14.2 commit F's validations, §14.3 commit G's capability
  rule; the §12 pin table and the `integrity.py`/migration docstrings were updated so no
  "commit G's ruling" marker reads as pending any more.
- **For the next session:** prompt 14 owns `GetUtilizationData` (the last class in
  `_legacy.py`, which still has no `transaction` and carries C27/C28/C29); the scheduler's
  stale-snapshot half of §4 and the `chain_needed`/`strict_prioritization` runtime
  behaviour are prompt 16's; the date-sentinel schema proposal (§6.1) is still awaiting
  approval and must ship with prompts 13/14/16 together.

### 2026-12-15 — Phase 5d complete (prompt 14): the utilisation report stops losing data, and group selection has one implementation

- **What landed.** `runsheets/utilization.py` (the worker) and
  `runsheets/views/utilization.py` (the view) replace `runsheets/utils.py` and
  `views/_legacy.py`, **both deleted** — `_legacy.py`'s last class was
  `GetUtilizationData`, so the module is gone rather than emptied.
  `runsheets/group_selection.py` holds the one group-selection implementation,
  `shared/data.py` takes the timezone tables out of `scheduling` (which is now a re-export
  shim, so `scheduling/utils.py:47` and the Cython build keep resolving), and
  `UtilizationRequestSerializer` validates the report body. `cython/setup.py` compiles the
  four new modules and no longer the two deleted ones. `AZURA_DEFAULT_TIMEZONE` is a new
  setting, documented in `settings_local.example.py` and in
  `tests/test_settings.py::ENV_VAR_DOC` (the drift guard caught it, as designed).
- **The suite: 951 → 1023 passed.** 73 new tests in
  `tests/test_runsheets_utilization.py`; one contract test folded into another. Four pins
  were **rewritten, not deleted**, because the prompt un-froze them: the three
  `get-utilization-data` cells of `docs/api/runsheets.md` §8 and
  `test_stop_groups_written_by_startstop_step_is_a_json_string` (the parity flip, §5 below).
- **§1 the golden CSV — the definition of done could not be met literally, and here is why
  (§8: "if it cannot be, stop and explain").** `tests/golden/utilization.csv` is the
  fixture's bytes; `tests/golden/utilization.pre-prompt14.csv` is the same fixture through
  the code *before* the prompt. **The §6 merge rewrite changed no bytes at all.** The only
  other difference is a consequence of the §4 fix the prompt asked for: the half-open
  window admits the step that stops at `23:59:59.500000`, that row is the fixture's only
  fractional-second `Duration`, and **pandas renders a whole `timedelta64` column at the
  resolution its widest value needs** — so every `Duration` in the report widens from
  `0 days 01:00:00` to `0 days 01:00:00.000000`. Measured directly on pandas 3.1.2: an
  all-whole column writes `0 days 01:00:00`; the same column with one `.000005` value
  writes `.000000` on **every** row. In production `Step.stop` comes from `datetime.now()`,
  so any month with a sub-second stop has always rendered this way.
  `test_the_snapshot_difference_is_exactly_the_two_fixes` pins the argument: exactly one
  row added, exactly one cell changed (`0` → `12`), `.000000` the only other difference.
- **Line endings.** `to_csv` with no path uses `os.linesep`, so the old Windows host wrote
  CRLF and this host writes LF — the same report was two byte streams. `lineterminator`
  is now explicit (`CSV_LINE_TERMINATOR = "\n"`) and pinned **directly** rather than
  through the golden file, so a golden committed on one host cannot hide a regression on
  the other.
- **The `:61` dtype claim is false.** "without `to_dict` 'name' is converted to int for
  some godawful reason" does not reproduce on pandas 3.1.2: the numeric owner `1234`
  renders `1234`. The rewrite dropped the `.squeeze().to_dict()` round-trip entirely; the
  claim is **pinned rather than carried** (`test_a_numeric_owner_code_is_not_converted_to_an_integer`).
- **§2 the silent zero — it was hiding the whole column, not one number.**
  `pd.read_json(stop_groups)` treats its argument as a **path**, so it raised
  `FileNotFoundError` on the *first* row that had a frozen group list; the bare
  `except: pass` wrapped the whole loop, so every row after it — in every sheet — kept
  `amount = 0`. The `Sample amount` column of the report was therefore **always 0** on any
  month with a group-selected step. `Step.stop_groups` holds a JSON *string* (defect
  **C21**, prompt 13 §1 — same bug class, same verdict), so the decoder is `json.loads`.
  Now: one `try` **per row**, typed `except (TypeError, ValueError, KeyError)`, a
  `logger.warning` naming the step id, and a once-per-run count of failed rows. A row that
  cannot be decoded is zeroed **and named in the log**; the rows after it are still right.
  pandas' missing marker is handled explicitly — `_is_absent` catches `None`, `""` **and**
  `float('nan')`, which is *truthy* and is exactly how the old code reached
  `pd.read_json(nan)`. `SettingWithCopyWarning` **does not exist in pandas 3.1.2**, so
  §2's "escalate it to an error" became `warnings.simplefilter("error")` for the whole
  module: no warning escapes the report.
- **§3 timezone resolution — the two-slash bug was latent, not live.** Measured: all
  **458** entries of the zone table are two-segment, so `split('/')[1]` never truncated
  anything and no shipped configuration could reach the broken `America/Argentina`
  reconstruction. The fix keeps the whole remainder after the area prefix anyway, and
  `test_a_two_slash_zone_survives_the_round_trip` catches the day somebody appends
  `America/Argentina/Buenos_Aires`; `test_every_shipped_entry_is_a_real_zone` checks the
  table against the installed tzdata. Out-of-range `globe_area`/`timezone` indices now
  raise `TimezoneResolutionError`, which the worker catches — the old bare `IndexError`
  was uncaught → 500. Every fallback (missing `Globals` row, bad index, a resolved name
  that is not a zone on this host) goes to `settings.AZURA_DEFAULT_TIMEZONE`
  (default `Europe/Amsterdam`, which is what `globe_area=6, timezone=0` resolves to
  anyway) **and is logged with its reason**. The old bare `except:` also caught a database
  outage and answered as if the row simply did not exist; only `DoesNotExist` is caught
  now. **The tables were deliberately not regenerated from `zoneinfo`:** the frontend
  sends these values as *indices*, so the list ordering is wire contract (§3.4 asked for a
  proposal — it is recorded in `docs/api/runsheets.md` §15.3 and not taken).
- **§4 request validation.** All twelve keys go through
  `UtilizationRequestSerializer`. An absent `month`/`year` keeps its pinned **404**
  `Insufficient input information!` (checked first in the view, and in `MISSING_KEY_TABLE`);
  a missing or non-boolean flag, `month=13`, `month=0`, `year=0` or `year=10000` are now
  **400** `{"detail":"Invalid report input!"}` instead of Django's HTML 500. Both inputs
  had no working behaviour to preserve, so nothing a client could rely on moves. The
  refusal is a `ParseError`, **not** a DRF `ValidationError`: DRF wraps a bare string in a
  list, which would render `["Invalid report input!"]` and break the app's
  `{"detail": …}` envelope — the same reason `_base.py::require_draft` uses `ParseError`.
  The window is half-open (`[month start, next month start)`), a strict superset of the old
  `stop__lte=<23:59:59.000000>`, so no row that was reported before can disappear. Both
  operator columns are `NOT NULL` CharFields, so `__exact=''` cannot miss a NULL row (§4
  verified). The bare `except:` around `check_authentication` is `AUTH_ERRORS`, the same
  tuple the rest of the package uses.
- **§4 access control — disclosed, not fixed.** `get-utilization-data` is controller-only
  and returns `Owner`, `Budget code` and `Title` for **every** finished step in the month;
  a session whose `res`/`acc` claims admit only prefix `B` still reads prefix `A`'s budget
  codes and owners. That is the reporting side door §4 asks about. Restricting the rows
  changes the CSV for restricted users, so per §0 it is a **contract decision, deferred to
  the owner**; `test_the_report_ignores_the_callers_prefix_restriction` pins the current
  behaviour and fails the day it is enforced.
- **§5 group selection — one implementation, and two of the prompt's three claims were
  false.** `runsheets/group_selection.py::select_group_flags(method, mask, group_count)`
  is called by `GroupsWorker` **and** by `scheduling/utils.py`, whose `:904-965` block is
  now a call; the parity test carries a **line-for-line transcription of the scheduler's
  block as it was before this prompt** and compares for every method 0-7 against five
  masks, so "the two agree" is measured rather than asserted.
  1. *"`selection_method == 0` is 'all groups' in the scheduler"* — **false.** That line
     is `groups.iloc[method_none].index, :] = 0`: it **zeroes the whole row**, so the step
     gets amount 0 and is **unschedulable**. The `# all groups` comment next to it is
     wrong. The user ruled **the scheduler is authoritative**, so method 0 means "no
     samples" in both copies and `GroupsWorker` is unchanged there; the unschedulable step
     is **reported for prompt 16**, not fixed here.
  2. *"Method 4 shares an off-by-one that drops the last selected group"* — **false as
     stated.** Method 4 is the **union** of the bitmask and `range(first, last)`, and both
     copies already agreed. Reported, not changed.
  The one real behavioural difference is the **2/3 parity flip**: the deleted
  `runsheets/utils.py` copy read 2 = even / 3 = odd positions, the scheduler reads
  **2 = odd / 3 = even** (`iloc[::2]` / `iloc[1::2]` zeroing). The shared function adopts
  the scheduler's reading. Note `create-random-headers` comments its `random.randint(1, 3)`
  as "all, even or odd" (`views/headers.py:307`) — that comment carries the *old* reading
  and is now wrong against the code that decides what gets scheduled. **That comment is now
  corrected in place** (post-commit review, same day): it reads "all (1), odd positions (2)
  or even positions (3)" and names the flip. No behaviour change.
  Bits at or beyond the group count used to raise `IndexError` (a 500 on a legitimate
  `startstop-step`, a dead scheduling run); they are ignored now, and a partly-out-of-range
  mask keeps the bits that do name a group. There is no lazy reload to confirm (§5.4):
  `Group._meta.ordering = ("id",)` already orders the queryset, and `GroupsWorker` now
  costs **one query** whatever the group count.
- **§6 cost, measured at 5,000 finished steps over 50 sheets:** wall clock **0.479 s →
  0.231 s** median (0.443 s → 0.230 s min), **2.1×**; SQL queries **3 → 3**. The old
  code's cost was pandas, not SQL — it re-filtered both frames once per sheet and
  `pd.concat`-ed the result. The merge does it once and `_ordered_by_sheet` restores the
  old row order explicitly (sheet order by first appearance, start order inside a sheet),
  which is what makes the golden CSV comparable at all. A step whose sheet vanished between
  the two queries is now logged instead of silently dropped. The no-op
  `headers_query.rename(columns={'name': 'name'})` is gone with the module, and there is
  no `print()` in `runsheets` to remove.
- **Defect ledger.** **C27 closed** (per-row typed exception + logged, counted failures;
  explicit `lineterminator`; 2.1× faster). **C28 consolidated** — one implementation, with
  the two corrected claims above. **C29 closed** (`shared/data.py::resolve_timezone`,
  bounds-checked, logged fallback, two-slash-safe; latent rather than live). **F9 closed**
  (the `selection_method` numbers have one interpreter). **F5's `stop_groups` half
  resolved** (the `notes` read paths stay deferred with the double-encoding ruling).
  **F2** — `grep -rnE "^\s*except\s*:" runsheets/` now returns **nothing**: the app has no
  live bare `except:` statement left.
- **Docs.** `docs/api/runsheets.md` §8 rewritten for the current report, §7's group-ordering
  bullet re-pointed at `group_selection.py`, §11's ledger annotated with the prompt-14
  closures, §12's pin map updated, and a new **§15** carrying the golden-CSV verdict, the
  sample-amount fix, the timezone verdicts, the **parity table**, the cost table and the
  three deferred decisions. `00-CONTEXT.md` §6.3 rows C27/C28/C29 carry their verdicts.
- **For the next session:** prompt 15/16 own the scheduler side — the unschedulable
  `selection_method == 0` step (§5.1 above), the `chain_needed`/`strict_prioritization`
  runtime mismatch, and the scheduler's stale-snapshot half of prompt 13 §4. The
  utilisation **prefix restriction** and the **month-boundary apportionment** are contract
  decisions still awaiting the owner. The date-sentinel schema proposal (§6.1 of the API
  doc) is still awaiting approval and must ship with prompts 13/14/16 together.
- **pytest.** `manage.py check` clean; `pytest tests/test_runsheets_contract.py
  tests/test_runsheets_utilization.py -q` → **212 passed**; full suite → **1023 passed in
  68.58s** (baseline 951). `ruff check` is clean on every file this prompt created or
  edited; the repo-wide count is unchanged by this work (the remaining findings are all in
  files prompt 14 does not touch).
- **Post-commit review (same day, no behaviour change).** Three stale references and one
  import placement fixed in the modules prompt 14 landed: `runsheets/group_selection.py`
  moved its `import json` / `from .models import Group` from the end of the file (after
  `GroupsWorker`) to the top after the docstring — the file had no trailing newline and the
  bottom import was a latent `E402` inversion ruff had not flagged; `views/groups.py:9`,
  `models.py:53` and the F9-"half" ledger bullet in `docs/api/runsheets.md` §11 all still
  pointed at the **deleted** `runsheets/utils.py:156-174` for the `selected_groups`
  bit-position fact — all re-pointed at `runsheets/group_selection.py`; and
  `views/headers.py:307`'s `random.randint(1, 3)` comment corrected as above. `manage.py
  check` clean; `pytest tests/test_runsheets_contract.py tests/test_runsheets_utilization.py
  -q` → **212 passed**; full suite → **1023 passed**; `ruff check` on the three edited
  Python files shows no new findings. No migration needed.
- **Repo-wide F401 sweep (same day, no behaviour change).** `ruff check . --select F401`
  reported **16** unused imports; all 16 are cleared, and each was checked for a side
  effect before removal rather than fixed blind:
  * 4 app test stubs (`runsheets/`, `shared/`, `resources/`, `scheduling/tests.py`) dropped
    the Django-scaffold `from django.test import TestCase`; each stub keeps a comment naming
    where the real suites live and noting it must stay importable (all four are listed in
    `cython/setup.py`).
  * 7 genuinely dead module-level imports removed: `Max` (`resources/models.py`, only
    `UniqueConstraint` is used), `settings` (`scheduling/urls.py`, the name never appears —
    `get-schedule-creation-settings` is a path *string*), `Lower`
    (`shared/serializers.py`), `os` (`cython/setup.py`), and `json`
    (`scheduling/views.py:23`, which shared a line with the used `uuid`; in
    `shared/views.py:20` the name `json` is rebound to a plain dict at line 109, so the
    module import was never reading JSON — both removals commented).
  * 4 in tests: `uuid` in `test_migrations_baseline.py` (the name appears only inside string
    literals — `"uuid"` as the expected `db_type()` for a `UUIDField`); `connections` in
    `test_resources_crud.py` (mentioned only in comments; `connection` stays, it is used);
    `settings` in `test_shared_tokens.py` (comments only — but note the file also imports
    `override_settings`, which is used and was **already** on line 32: the first edit
    produced a duplicate, corrected in the same pass); `Tool` in
    `test_resources_contract.py:592` (imported alongside the used `ToolQualification` in a
    function that never touches it; the same function's siblings re-import it where needed).
  * **2 in Cython-compiled code — checked, not assumed.** `scheduling/utils_mixin.py`'s
    `import pandas as pd`: its two references (`#pd.set_option` and line ~537's
    `#dependent_steps: pd.DataFrame`) are **both commented out**; pandas is imported live by
    `scheduling/services.py` and `scheduling/utils.py` (the mixin's owner), so removing it
    changes nothing — the removal is commented in place.
    `scheduling/utils.py`'s `from typing import Hashable` (`cast` stays): the only textual
    uses are `Hashable | None` in **two local-variable annotations** (`:1445`, `:1478`).
    Removed after two decisive checks rather than grep: PEP 526 means a local-variable
    annotation is never evaluated, and the file was transpiled with the real compiler
    (Cython 3.3.2, `language_level=3`, matching `cython/setup.py`) **both with and without**
    the import — both succeed with no stderr, so `typing.Hashable` is not a Cython type
    declaration there. (Ruff counts neither annotation as a use in this file's context —
    replacing both with `object | None` leaves the identical F401 — but the Cython compile
    was the check that mattered, since this file is a compiled extension.)
  * **Verified**: repo-wide `ruff check . --select F401` → **exit 0**; every edited file
    `py_compile`s and imports under `backend.settings.test`; `cython -3` transpiles
    `scheduling/utils.py` clean; `manage.py check` clean; full suite → **1023 passed**.
    Three other F-family findings surfaced by widening the check (`F402` loop-var shadowing
    in `scheduling/utils.py:173`, `F842` unused annotation `header_id` in
    `utils_mixin.py:69`, `F811` duplicate `urlsafe_base64_encode` in
    `shared/serializers.py`) were **confirmed present at HEAD before this pass** and are
    left untouched — they are not F401s, and `F842` in particular is a *Cython cfunc-local*
    annotation that a compiled build may act on, so it is not a safe drive-by.

### 2026-12-15 — Phase 6a complete (prompt 15): the scheduler is fenced to one, the
contract is pinned, and 538 lines of dead scheduler code are gone

- **What landed.** Five commits. **A** (`scheduling/locks.py` + lifecycle): a Postgres
  advisory-lock fence (id **741001**) on a dedicated psycopg connection, `run_scheduling()`
  wrapping `_run_scheduling()` with a `SKIPPED_RUN_MESSAGE`, lazy `get_worker()`/`get_updater()`
  singletons + `scheduler_run_in_progress()` view probes, and SIGTERM/SIGINT handlers in
  `mule.py` — closing **C16/C17/C33**. **B** (`tests/test_scheduling_contract.py`, 14 tests + the
  deterministic `scheduling_fixture` at `tests/conftest.py:249`). **C**
  (`docs/scheduling-map.md`, 200 lines: the MRO proof, the dead→live table, the per-block
  behavioural differences). **D** (`scheduling/utils.py` dead-string-literal removal,
  **1694 → 1156**, 538 deletions / 0 insertions). **E** (this report, plus the ledger/§9/map
  annotations).

- **§8.1 the scheduler entry-point verdict.** Two entry points exist and both are real: the
  **in-process** worker (a `multiprocessing.Process` subclass, now a lazy `get_worker()`
  singleton) and the **uwsgi mule** (`mule.py`, a `BackgroundScheduler` running
  `UpdateProcess`). Before prompt 15 each uwsgi worker built its own `WorkerProcess`/
  `UpdateProcess` **at import** (C33), and the mule + the in-process singleton could run
  **concurrently** (C17), double-scheduling. Now `run_scheduling()` must hold advisory lock
  **741001** before it runs; a second contender gets `SKIPPED_RUN_MESSAGE` and writes nothing
  (fail-closed for the run). The view probes are fail-open — a probe must never block a request
  on a lock it does not hold. **Only one scheduler can run at a time**, whichever entry point
  fires. Whether the mule or the in-process worker *should* be the production entry point is
  still §8's open question; the lock makes either safe, but one should still be chosen
  (prompt 16/17).

- **§8.2 zero-query import proof.** `CaptureQueriesContext` around a fresh `importlib.reload`
  of `scheduling.utils`/`services`/`views` → **`QUERIES_DURING_RELOAD=0`**; and a truly cold
  import (the four modules popped from `sys.modules`, then `import scheduling.views` pulling
  utils/services/locks transitively) → **`QUERIES_DURING_COLD_IMPORT=0`**. Importing the
  scheduling app touches the database **zero** times.
- **§8.3 the map.** `docs/scheduling-map.md` (200 lines): the MRO proof that the live
  `utils_mixin.py` methods override the dead `utils.py` string-literal copies; the dead→live
  mapping table; **§2.1–2.5 the behavioural difference between each dead block and its mixin
  replacement** (the prompt's "most valuable part"); the non-method dead blocks; the live-method
  inventory; and §5's dependency verdicts.

- **§8.4 query counts.** **C26** (`models.py:83-97`): measured, `AbstractItem.save()` is **3
  queries** (new *and* existing — the INSERT/UPDATE plus a `ScheduleCreationSettings` SELECT +
  UPDATE) and `.delete()` is **3** (DELETE + the same SELECT + UPDATE). The settings SELECT+UPDATE
  is the **2-query-per-item-row overhead** the ledger describes; a scheduling run writing N rows
  issues **2N extra queries** on top of the N writes. **C4** (`get-schedule-data`,
  `views.py:616-655`): the view serialises every ToolItem/WaitItem with **no
  `select_related`/`prefetch_related`** while the serializers expose `@property` FK traversals
  (`step_id.header_id`, `step_id.previous_id`, `object_id.*`). Measured on the fixture: **1 item
  = 8 queries, 6 items = 23** → a slope of **3 queries per ToolItem** over a **base of 5** (each
  item re-fetches Step, Header, Tool). WaitItems cost 2/item (their `object_type` is a stored
  column, so no Tool fetch).

- **§8.5 the `schedule_start` / `week_days` verdicts.** **`schedule_start`** (`models.py:16`) is
  `auto_now_add=True` — it is pinned to the settings row's creation time and **cannot be set from
  the API at creation**; `ScheduleCreationSerializer` lists it as writable but `auto_now_add`
  discards the value, and the test fixture had to pin it with `.update()` (`conftest.py:307`,
  "bypasses pre_save"). The worker uses it as `start_date` when `schedule_start_now=False`
  (`utils.py:211-212`, rounded up to the next 15 min; when True it is now rounded,
  `utils.py:209-210`). **Verdict: a user cannot choose a start date** — the "schedule start date
  set by user" comment (`utils.py:187`) is aspirational. **`week_days`** is **31** in
  `ScheduleCreationSettings` (`models.py:12`, all five weekdays) but **0** in
  `RecurringAutomaticUpdate` (`models.py:24`, no days). The recurring update is therefore **off by
  default twice over** — `enable=False` (`models.py:28`) *and* `week_days=0` — and the mule's
  `if not enable: return` (`mule.py:85-86`) schedules nothing. **But `week_days=0` is a live
  trap:** set `enable=True` and leave `week_days=0`, and `convert` builds an **empty**
  `day_of_week` string (`mule.py:89-102`: `bin(0)='0b0'` has no `'1'` bits) and
  `add_job(day_of_week='')` raises `ValueError` (`mule.py:110-111`), **killing the mule loop**. So
  yes — it is disabled by default in a way that looks enabled, and enabling it naively crashes the
  scheduler host.
- **§8.6 typeguard.** **Not a real dependency.** It is in neither `requirements.txt` nor
  `requirements-dev.txt`, and nothing imports it (only a commented-out import and `#@typechecked`
  comments), so every `@typechecked` is dead. `line_profiler` is dead the same way. **`cython` is
  the opposite** — pinned (`cython==3.3.2`, `requirements.txt:11`) and live (`utils_mixin.py:17`,
  `@ct.cclass`/`@ct.ccall`/`@ct.cfunc`, with the `if ct.compiled:` fallback). Map §5.

- **§8.7 the §6 findings list (file:line).**
  - **C26** `models.py:83-97` — the per-row settings SELECT+UPDATE inside `try/except: pass`
    (measured above: 3 queries per row write/delete, 2 of them overhead).
  - **N+1 item serialisation** — the five `@property` on `AbstractItem` plus `object_type`/
    `tool_name`/`area` on `ToolItem` traverse `step_id.header_id`/`object_id`;
    `GetScheduleDataView` (`views.py:616-655`) adds no `select_related`. Measured base 5 + 3 per
    ToolItem.
  - **`schedule_start`** `models.py:16` — `auto_now_add`, unsettable from the API at creation
    (verdict §8.5).
  - **`SchedulingPriorityItem.order`** `models.py:51` — **no unique constraint**; consumed via
    `order_by('order')` (`services.py:215`, `views.py:124`/`262`). Two headers *can* share an
    order value, and then the tied headers come back in **non-deterministic, DB-dependent order
    with no tiebreaker** — scheduling priority is ambiguous for tied rows.
  - **`object_type`** — `WaitItem.object_type` is a **stored field defaulting to 2**
    (`models.py:116`); `ToolItem.object_type` is a **property** over `object_id.object_type`
    (`models.py:103-105`). The only cross-type comparison is the threshold `item.object_type < 2`
    (`views.py:742` `item_title`, `views.py:763` `item_location` — both ical-feed helpers), which
    correctly separates tool/operator (0/1) from wait (2) under the convention. **Nothing compares
    them naively.** Caveat: the threshold *trusts* WaitItem's stored value — a WaitItem written
    with `object_type != 2` would take the tool branch and raise `AttributeError` on `tool_name`.
  - **`week_days`** `models.py:12` (31) vs `models.py:24` (0) — verdict §8.5.
  - **bare `except:`** — `views.py` **33**, `mule.py` **6**, `utils.py` **3**, `services.py`
    **0** → **42** in scheduling (Q2: no error taxonomy).
  - **`print(`** — `utils.py` **15**, `services.py` **4** → **19** in scheduling (`views.py`/
    `mule.py` none); the bulk of C20's remaining 27 repo-wide.
  - **non-atomic multi-write views** — **zero** `transaction`/`atomic` references in
    `scheduling/views.py`, `utils.py`, `services.py`. The clearest case: the priority-list
    endpoint **deletes all** `SchedulingPriorityItem` rows then recreates them in a loop
    (`views.py:189-203`) with no transaction — an `APIException` mid-loop (`views.py:203`) leaves
    the priority list **partially populated**. This is C3's "scheduling item-write half remains."
- **Report-only defects for prompt 16 (found, not fixed).**
  - **`groups_query['header_id']` KeyError** — `utils.py:877` (was `908` before commit D's
    removals; the `conftest.py:324` comment still cites the old number): `process_runsheets`
    reads `groups_query['header_id']` *before* its "allow groups empty" guard, so a header with
    **no Group rows** yields a column-less empty frame and the access raises `KeyError`.
  - **pandas 3.x Copy-on-Write** — the scheduler has **never run against the pinned pandas
    3.1.2**. Three live writes break under CoW: `utils.py:902-907` (`.values[:] =` on a
    read-only array), `utils.py:974-975` (`.replace({...}, inplace = True)` is a silent no-op),
    `utils_mixin.py:620` (`tool_load_np[...] = True` read-only). A run dies before a single item
    exists — which is why §4's "assert the resulting schedule as data" is **deferred to prompt
    16**, and the fixture-validation test (`test_scheduling_contract.py:336-340`) keeps the
    fixture honest without running the scheduler.
  - **ical-feed** — a bare `EventFeed()` callable, **not behind the cookie wall**, authenticating
    with a single global **plaintext** password compared with `==` (S13). Matrix (contract
    tests): missing password → **HTML 500**, wrong → **HTML 500**, correct → **calendar (200)**,
    empty stored password → **500 "feed not enabled"** (fail-closed).

- **§8.8 pytest + line counts.** Contract suite **14 passed** (4.15s); full suite **1037 passed,
  11 warnings in 87.26s**. `scheduling/utils.py` **1694 → 1156** (commit D: 538 dead
  string-literal lines removed, 0 insertions; MRO re-verified after). `scheduling/*.py` total
  **3418** (utils 1156, views 772, utils_mixin 656, services 251, mule 188, locks 150, models
  116, serializers 84, urls 22, data 12, apps 7, tests 4).

- **DoD commands (§7) — run, with one pre-existing trap.** `manage.py check` → **exit 0**, "no
  issues". `pytest tests/test_scheduling_contract.py -q` → **14 passed**. Full `pytest -q` →
  **1037 passed**. `wc -l scheduling/*.py` → **3418** (utils 1156). The zero-query proof →
  **0 / 0** (§8.2). **The trap:** the DoD's bare `python -c "import scheduling.views, …"` (line
  156) **fails on a clean HEAD with `ImproperlyConfigured`** — a bare shell has no
  `DJANGO_SETTINGS_MODULE` and never calls `django.setup()`, so DRF's `api_settings.UNICODE_JSON`
  blows up on the first settings access. This is **pre-existing environment friction, not a
  prompt-15 regression** (the modules import cleanly under the pytest harness, which sets
  `backend.settings.test` + `pythonpath`, and via `import_proof.py`'s own `django.setup()`). The
  DoD line should either set `DJANGO_SETTINGS_MODULE` + `django.setup()` or be run through pytest.

- **For the next session:** prompt 16 owns the scheduler core — the three pandas-3 CoW writes,
  the `groups_query['header_id']` KeyError, the `schedule_start`/`week_days` UX traps, the
  non-atomic priority-list write, and §4's deferred "assert the schedule as data." Prompt 17 owns
  the 42 bare `except:` + 19 `print(` and the error taxonomy (Q2/Q3). The mule-vs-in-process
  entry point (§8 open question) should be settled so exactly one survives.

### 2026-12-16 — Phase 6b complete (prompt 16): the scheduler core stops crashing,
drifting and silently mis-selecting

- **What landed.** Commit `4886ae8` (9 files, **+1510/−272**). The worker's three pandas-3
  Copy-on-Write crashes are fixed (it runs again); the block/unblock off-by-one (**C13**),
  exact-timedelta completion (**C14**), float interval rounding (**C12**), bare `[0]` on an empty
  `np.where` (**C10**), the hard-coded 15-minute rounding (**C24**), the
  `get_category_tree`/`get_qualified_resources` rewrite (**C5/C8/C31**), the `availability_set`
  restructure (**C6**), null-safe `operator_stop` (**C7**), gated deterministic resource selection
  (**C23**), the atomic write-back (**C3**) with `bulk_create` (**C26**), the vectorised group flags
  (**§6.8**) and the §8 exception taxonomy (`scheduling/exceptions.py`) all land. New
  `tests/test_scheduling_worker.py` (**29 tests**); suite **1066 passed**. **C11 and C15 are not
  addressed** (the resource-array if/else init and the per-step load copy remain as they were).

#### §11 findings report — 10 measurement-backed items

"Before" = `fc5638d` + the three mechanical pandas-3 CoW patches only (no algorithm change), so the diff
isolates prompt 16's algorithmic edits from the crash fixes; "after" = the new tree. Every figure below is
transcribed from a harness run (the `.tmp/` JSONs, deleted after); none is estimated. The deterministic
fixture is pinned step-by-step (`test_fixture_schedule_is_pinned_step_by_step`) and two consecutive runs are
byte-identical (`test_two_consecutive_runs_are_identical`) — the DoD (§10) determinism requirement.

**1. Every change that alters a produced schedule — the schedule diff.**
On the deterministic `scheduling_fixture` the **patched-old and new dumps are byte-identical** (5 rows, same
times/events; wall-clock 0.55 s both). The **pristine** old tree (`fc5638d` unpatched) **crashes** at
`utils.py:903` — `ValueError: assignment destination is read-only`, a pandas-3 CoW write — with **0 items**,
which is exactly why prompt 15 deferred "assert the schedule as data" to here. So the CoW fixes *enable* the
run; they do not move the fixture's schedule. The purpose-built 4-step-sheet harness (item 3) is likewise
**byte-identical** old vs new. Changes that *can* move a schedule outside the fixture, disclosed for the user
briefing:

  - **§6.1 — NULL/0 `batch_size` reads as 1.** `steps['batch_size'].where(steps['batch_size'] >= 1, other=1)`:
    a NULL "no batching" marker (and a `0` that used to yield `inf`) now reads as **1 batch**. Every fixture
    row carries an explicit `batch_size`, so no diff here; a NULL-`batch_size` row would change `no_batches`
    and therefore the duration.
  - **§3 / C24 — rounding to the configured interval.** Old hard-coded `ceil('15 min')`; new rounds to the
    settings `time_interval`. Identical at 15 minutes (the fixture); a non-15-minute interval tiles the grid
    differently.
  - **§2.3 / C14 — completion at `<= 0`.** Old `== timedelta(0)`; new `<=` plus a clamp. Identical unless
    `time_remaining` lands exactly on zero, which now counts as complete.
  - **§2.4 / C12 — integer-minute interval arithmetic.** Old `np.ceil(float division)` could add one spurious
    interval; new integer minutes. Identical for whole-minute durations.
  - **§5 / C23 — resource ordering.** Gated behind `SCHEDULER_RESOURCE_ORDER`; the default `uuid_sorted`
    **reproduces today's** `intersect1d`-smallest-UUID choice, so the fixture is unchanged. The deterministic
    `previous_id` order is **not** enabled pending approval (item 9).

**2. Wall-clock and memory — `step_columns` dict, `flags_list` vectorisation, `isin` replacement.**
Microbenchmarks against the **real** functions, old patterns reproduced verbatim (`.tmp/micro.json`, new tree,
pandas 3.1.2):

| change | old | new | verdict |
|---|---|---|---|
| **§1 `step_columns` dict** — 150 k hot-loop lookups, 35-column frame | 0.0264 s (175.7 ns/lookup) | 0.0100 s (66.6 ns/lookup) | **2.64×** faster |
| **§6.8 `flags_list` vectorisation** — 500 steps × 64 groups | 0.0362 s, 1005.7 KB peak | 0.0021 s, 635.3 KB peak | **17×** faster, **−37 %** memory, parity ✓ |
| **§7.4 `isin` → boolean mask** — 200 resources × 672 intervals | 0.0391 s | 0.0719 s | **0.54× — slower**, parity ✓ |

- **§1 `step_columns`:** the hot loop's ~15 `self.step_columns.index('…')` O(columns) scans per step per
  interval become one dict built per frame swap (`_load_steps_frame`, `utils.py:1325-1337`) plus O(1)
  `self.col['…']` reads — **2.64×** on the lookup itself.
- **§6.8 `flags_list`:** the per-row `iterrows()` + scalar `select_group_flags` + `pd.DataFrame(flags_list)`
  becomes one `select_group_flags_batch` ndarray call (`utils.py:1129`) — **17×** faster and **−37 %** peak
  allocation, with `test_group_selection_batch_matches_scalar` proving batch == scalar over every method ×
  bitmask pattern. The first vectorised version **failed that test twice over** (measured;
  `test_scheduling_worker.py:407`).
- **§7.4 `isin` — the prompt's O(n·m) premise does not hold.** pandas `index.isin` is hash-based **O(n)** and
  `between_time` is a single optimised C call, so the boolean-mask `_business_hours_mask` is measured **slower
  (0.54×)** at realistic sizes. Its value is **correctness, not speed**: it makes the midnight-wrap behaviour
  explicit and probed instead of relying on `between_time`'s implicit semantics, and the masks are
  parity-confirmed identical. Reported honestly as a non-improvement.

Aggregate **500-step scale-up** (10 headers; `.tmp/scale_old.json` vs `scale_new.json`): **10.874 s → 4.507 s
(2.41×, −58 %)**, RSS **+7.3 MB → +7.6 MB** (comparable), output identical (**500 tool items**, 0 wait items,
old run clean on the CoW-patched baseline). The §1 + §6.8 wins dominate; the §7.4 regression is small and absorbed.

**3. The block/unblock off-by-one verdict (C13) — real, fixed, behaviourally neutral.**
The old mixin sliced `all_steps_np[step_index + 1 : last_step_in_sheet, …]` — the slice stops **at** the final
step's index, so the sheet's last step is excluded from both the block and the unblock and can stay blocked
forever. Prompt 16 makes the end **inclusive** (`utils_mixin.py:242,276`). But a purpose-built **4-step-sheet
harness** (header 107, a dep-free Beta tool step A booked 08:00–09:00 UTC, three Alpha wait steps behind) shows
old (exclusive) and new (inclusive) produce **byte-identical schedules** (`.tmp/4step_old.json` ==
`4step_new.json`): step D lands at **10:30–11:00 in both**. The off-by-one is therefore **behaviourally neutral
on this sheet** — `check_dependencies` gates each step independently, so the blocked-span bookkeeping never
decides this schedule. This **confirms the mixin comment** and resolves the tension with the worker-test
docstring: the fix is correct and pinned (`test_block_unblock_off_by_one`), but it does not move the fixture.

**4. The `operator_stop.str.len()` dtype verdict (C7) — the prompt is half-right.**
`Step.operator_stop` is a **NOT NULL `CharField(blank=True, max_length=4)`**, so the DB always yields strings and
`.str.len()` never saw a NaN **today** — the hazard cannot trigger on the current schema. But the old form is
genuinely fragile, measured on pandas 3.1.2 (`.tmp/p16_probe_operator_stop.py`):

| column | dtype | old `.str.len() == 0` | new `.isna() \| == ''` |
|---|---|---|---|
| all empty `''` | str | `[true, true]` ✓ | `[true, true]` ✓ |
| mixed None + `''` | str | **`[false, true]`** ← None misread as *stopped* | `[true, true]` ✓ |
| all None | object | `[false, false]` ← both misread | `[true, true]` ✓ |
| numeric | int64 | **raises `AttributeError`** | `[false, false]` (no crash) |

A NULL that ever reached the column would be read by `.str.len() == 0` as `False` (= *stopped*), so a stopped step
could be scheduled or a running one zeroed — exactly the prompt's failure mode; and a numeric dtype raises outright.
The new null-safe `.isna() | (== '')` (`utils.py:486,1208`) fixes both and is the durable form regardless of future
schema. Verdict: **the claim is half-true** — latent on today's schema, real if the dtype ever changes.

**5. The resource-selection change and its setting gate (C23).**
`np.intersect1d` returns **sorted** values, so `available_and_qualified[0]` picked the lexicographically smallest
**UUID** — which tool a lab gets was decided by random bytes, not by `Tool.previous_id` or name. Prompt 16 adds a
**gated deterministic ordering** behind the `SCHEDULER_RESOURCE_ORDER` setting (`utils.py:79-80,235-240`, choices
`uuid_sorted`/`previous_id`): the default **`uuid_sorted` reproduces today's behaviour exactly** (the fixture is
unchanged, item 1), and the deterministic `previous_id` order is **implemented but not enabled** — a
contract-affecting change awaiting approval (item 9). Pinned by `test_resource_selection_gate` (both orders). The
§4.6 `get_qualified_resources` de-duplication (**C31**) matters here: a resource qualified on both a category and
its parent used to appear once per qualification — harmless under `uuid_sorted` (`intersect1d` de-duplicates) but
the `previous_id` order would have repeated the same tool.

**6. The weekday bit-order proof.**
Bit 0 is **Monday** everywhere, and the three sites agree: `index.day_of_week` is `datetime.isoweekday() - 1`
(`utils.py:797,922`, §7.5), `convert_weekdays` reverses `bin()`, and `week_day_flags` is indexed by that same
order. Pinned by `test_weekday_bit_order_matches_convert_weekdays` (`tests/test_scheduling_worker.py:478`). No
change was needed — this is a proof, not a fix.

**7. Worst-case stop latency per phase.**
Stop is cooperative: `self.exit` is a `multiprocessing.Event` (`utils.py:150`) set by `shutdown()`
(`utils.py:298→314`), and every loop checks `self.exit.is_set()` at its unit boundary — `create_intervals` per
interval (`:665`), `process_resource_availability` per resource pass (`:930,957`), `process_runsheets` per runsheet
(`:1032`), the write-back per item batch (`:526,537,548`), and the main interval loop per interval (`:429`).
**`process_step` is the one unit with no internal check** (`utils_mixin.py:47→53` runs to completion), so a stop
signal that arrives mid-step is not observed until the next `while not self.exit.is_set()` — the **worst-case stop
latency is one full `process_step` call**, the dominant ceiling. Every other phase observes the flag within one of
its (shorter) units, so its worst-case latency is that unit's processing time; the interval loop's
per-`process_step` granularity is the worst.

**8. The write-back verdict — row count, query count, transaction duration.**
Measured on the fixture with a query-log harness (`.tmp/dumpq_old.json` vs `dumpq_new.json`):

| | old | new | Δ |
|---|---|---|---|
| total queries | **40** | **29** | −27.5 % |
| write queries | **14** | **8** | −43 % |
| write seconds | **0.0683** | **0.0370** | **−46 %** |
| read seconds | 0.0900 | 0.0805 | −11 % |
| items written | 3 tool / 2 wait / 2 events | 3 tool / 2 wait / 2 events | identical |

The mechanism: the old `AbstractItem.save()` ran **per row** — an INSERT, a SELECT of `ScheduleCreationSettings`,
and an UPDATE of `last_update` — so a run writing N items issued **2N extra queries** (the prompt-15 measurement,
**C26**). The query log shows it: **5** per-row `UPDATE …settings SET last_update` in old vs **1** in new. Prompt
16 replaces the per-row path with `bulk_create` (one `INSERT … SELECT * FROM UNNEST(…)`) plus a **single**
`filter().update()` bump, all inside one `transaction.atomic()` (`utils.py:556-592`, §9 / **C3**) — closing C3's
"scheduling item-write half remains." Row count, query count and transaction duration all improve; the written
items are byte-identical.

**9. Changes deferred as contract-affecting.**
- **§5 / C23 resource ordering** — the deterministic `previous_id` order is **implemented but gated off** (default
  `uuid_sorted` = today's behaviour); enabling it changes which tool a lab gets, so it awaits an explicit decision
  (`test_resource_selection_gate` pins both).
- **Staging / versioning** — proposal only; **not implemented** (no schema or wire change).
- **`batch_size` write-side validator** — the `MinValueValidator(1)` + repair migration is **prompt 10's**
  (`resources/models.py`, `resources/migrations/0002_integrity_repairs.py`); §6.1 only guards the read side
  (NULL/0 → 1, disclosed in item 1).
- **§6.9 selection_method 4** — the prompt's `range(first, last)` off-by-one claim is **false**: the scalar
  function **unions** the bitmask with the range, making the span inclusive at both ends; both old copies agreed,
  so **neither is changed** (`utils.py:1166-1169`). This closes out C28's method-4 sub-claim.
- **§7.4 `isin`** — kept for correctness, **not** for speed (item 2 measures it slower); no contract change.

**10. pytest output and final line counts.**
- `manage.py check` → **exit 0** ("no issues").
- `pytest tests/test_scheduling_worker.py -q` → **29 passed** (18.97 s).
- `pytest -q` → **1066 passed, 35 warnings in 87.94 s** (exit 0).
- `wc -l scheduling/utils*.py` → **`utils.py` 1508, `utils_mixin.py` 762** (the `fc5638d` map baseline is
  1156 / 656 — the +352 / +106 is the §1 column-map, §4 rewrite, §5 gate, §7 restructure and §9 write-back).

- **Defect ledger.** **C3, C5, C6, C7, C8, C10, C12, C13, C14, C24, C26, C31 closed**; **C23 gated** (awaiting
  approval); **C9 read-side guarded** (§6.1; the write-side validator is prompt 10); **C28 vectorised + parity**
  (§6.8), its method-4 claim closed false (§6.9). **C11, C15 remain open.**
- **For the next session:** prompt 17 owns the 42 bare `except:` + 19 `print(` and the error taxonomy (Q2/Q3);
  the §5 resource-order gate needs an explicit approve/reject; prompt 10 owns the `batch_size` write-side
  validator.

### 2026-12-16 — Phase 6c complete (prompt 17): the job lifecycle is fenced end to end, and a recurring update can no longer cancel started work

- Scope per `prompts/17-sub-scheduling-jobs.md`: the `scheduling` job endpoints (`views.py`),
  `UpdateProcess` (`services.py`) and the mule (`mule.py`), plus the settings/priority models,
  serializers and one migration. Deliverables: `docs/schedule-jobs.md` (new — lifecycle map, the
  four questions, atomicity, mutual exclusion, priority list, settings validation, recurring
  update, hygiene, deferred items) and `tests/test_scheduling_jobs.py` (new, **16 tests**);
  migration `scheduling/migrations/0002_jobs_integrity.py`.
- **The recurring update could cancel a technician's started step** — `include_ongoing` was
  collected by both callers and then ignored (the TODO in `run_update`). The guard is
  **sheet-level** (`services.py:238-256`): with the flag False (the model default) a sheet with
  any ongoing step (`operator_start` set, `operator_stop` empty) keeps out of `to_be_deleted`
  entirely. An earlier step-level draft only excluded the in-progress *steps*, so a sheet with
  other unfinished steps was still rescheduled — cancelling the work in progress anyway. Pinned
  both ways by `test_recurring_update_respects_include_ongoing`.
- **New defect found and fixed: the mule could not be imported at all.** `mule.py` imported
  `JobLookupError` from `apscheduler.exceptions` — an APScheduler 4.x module; the pinned
  `apscheduler==3.11.3` (`requirements.txt`) has no such module, so `import scheduling.mule`
  raised `ModuleNotFoundError`, the uwsgi mule died at startup, and the recurring update
  **never fired, silently** — the exact failure class `docs/schedule-jobs.md` §1.2 Q2 warns
  about, caused by code rather than by a misconfigured host. Fixed to
  `apscheduler.jobstores.base.JobLookupError` (defined there in every 3.x release;
  `schedulers.base` re-exports it). Found only because the new trigger test imports the module
  — the defect was invisible to everything else in the suite.
- **Priority-list integrity + disclosure**: unique constraints on `header_id` and `order`
  (`scheduling_priority_unique_header`/`_order`), atomic delete+inserts, CASCADE on header
  delete. A restricted session sees only its prefix in `get-schedule-creation-settings`, and
  `edit-priority-list` refuses an id outside it with prompt 12's refusal vocabulary — DRF
  answers `AuthenticationFailed` with **403**, the shape `tests/test_runsheets_contract.py`
  already pins for the identical message (the new test first assumed 401; the pinned precedent
  won).
- **`schedule_start` was `auto_now_add`** — the create path overwrote any supplied value, so
  "start now = unchecked" never worked. Now `default=timezone.now`; the migration's AlterField
  emits no SQL (state alignment only). **`last_update` vs `last_run`**: `last_run` (nullable)
  is stamped only after a successful child start in both mule paths; the missed-update check
  reads `last_run or last_update`; `last_update` stays the edit stamp it always was.
- **`week_days=0`/`>127`** schedule nothing with a logged no-op — the old code died with a
  CronTrigger `ValueError` / an `IndexError` out of `run()`'s only loop (an unbounded uwsgi
  restart loop). Weekend padding pinned by `test_mule_week_days_guards_and_weekend_padding`.
- **Lock scope**: `UpdateProcess.run()` holds advisory lock 741001 for the whole update
  (deletes + recompute + write-back), not just the write-back; `run_scheduling` reuses the
  holder's connection. A crashed holder's lock releases itself — the lock lives on a dedicated
  psycopg connection outside Django's lifecycle, which is also what makes the crash simulation
  (`connection.close()`) work under both pytest marks.
- **Hygiene (§7)**: 14 live `print(` → 0 (`azura.scheduling` logger); 42 bare `except:` → 0 in
  `scheduling/` via local `AUTH_ERRORS`/`LOOKUP_ERRORS` tuples — a DB error during a lookup now
  answers 500 instead of the route's 404/401 wording (the mislabelling was the defect; flagged;
  every contract-pinned status/body unchanged, no contract test edited). `select_related` kills
  the `get-schedule-data` N+1 (C4 half); the event-log envelope is verified identical to
  runsheets'; `clear-event-log-data` has no interleaving window with a failing run's error row.
- **Test-authorship lessons (the four initial failures, all in the new suite)**: (1) the
  disclosure test assumed 401 where the pinned precedent is 403; (2) the serializer test omitted
  the required `last_update` field the create form sends; (3) the trigger test anchored
  `update_now=True` at `datetime.now()` — run in the evening the late anchor cannot fit every
  step into the interval grid and unscheduled steps are filtered away at itemization
  (`utils.py` "filter away unscheduled and executed steps"), so it passed in the morning and
  failed in the evening; fixed by building the `perform_delayed_update` form with an anchor
  pinned *after* the last frozen stop (12:00 UTC), which also makes the delete branch
  deterministic; (4) the mule test hit the import defect above — a real code bug, not a test
  bug.
- **Verification**: `manage.py check` exit 0; `makemigrations --check --dry-run scheduling`
  clean; `pytest tests/test_scheduling_contract.py tests/test_scheduling_jobs.py -q` →
  **30 passed**; `pytest tests/test_scheduling_jobs.py tests/test_scheduling_contract.py
  tests/test_scheduling_worker.py -q` → **59 passed**; full suite → **1082 passed** (the one
  failure in the first full run was a scratch probe file, deleted before the final run).
- **Deferred to owner** (`docs/schedule-jobs.md` §8): run-in-progress flag on
  `get-schedule-data` (response-shape change); category-level restriction in scheduling views
  (needs the prompt 09 mixin); cross-process stop signal (today's `mp.Event` is per-process by
  design).
- **For the next session:** C11/C15 remain open (`utils_mixin`); the §5 resource-order gate
  still awaits an explicit approve/reject; prompt 18 (Phase 6d) owns the schedule items and the
  iCal feed password (S13); prompt 19 owns the ledger reconciliation and the repo-wide
  print-zero gate — the survivors today are `tests/test_settings.py`'s `@@marker@@` subprocess
  protocol and `scripts/schema_diff.py`'s CLI report, neither app code.

---

## 2026-12-17 — Phase 6d complete (prompt 18): the item endpoints defend themselves, and the feed stops comparing in plain text

Scope: `add-schedule-item`, `edit-schedule-item`, `delete-schedule-item`,
`ical-feed`. Durable record: `docs/schedule-items.md`. New suite:
`tests/test_scheduling_items.py` (**29 tests**). The frozen contract held:
`tests/test_scheduling_contract.py` passes with no test edited; the DoD grep
gate (`== ical_password` / `== settings.` / `password ==`) is clean — the two
tree hits were operand-order/needle rewrites in `shared/utils.py:333` and
`tests/test_shared_auth.py`, semantics unchanged.

**Fixed (behavioural breaks, prompt 18 §2):**

* **Ownership worked for nobody but staff.** `payload['id'] != item.user_id`
  compared the JWT's string claim against a UUID column — Python answers
  "unequal" for every input, so a non-staff user could not edit/delete even
  their own booking (fail-closed, but broken). Both sides normalised to
  strings; the 403 wording and statuses are unchanged, an owner now gets 200,
  an unowned item is nobody's to edit.
* **Staff could not make non-user bookings at all.** The staff branch's
  `form['user_id'] = 0` failed the serializer's UUID validation → the route's
  serializer-errors 500 on *every* attempt. Now `None` — what the column means
  by "no owner" (nullable FK, model comment) — 200 with a NULL owner.
* **The write paths had no prefix restriction.** A restricted session
  (`res` claim) is now refused (403, prompt 17's vocabulary) when the target
  sheet lies outside the prefixes its `acc` mask selects — add, edit and delete
  alike, with the step/item 404 staying first. The category-level half stays
  deferred (`docs/schedule-jobs.md` §8); there is no tool-level restriction in
  this app to enforce (tool visibility is category-based, prompt 09).

**Fixed (crashes, prompt 18 §2.4):** a body omitting `start`/`stop` crashed
with a `KeyError` (HTML 500); it is now the route's `Invalid start/stop
times!` refusal. An explicit null was always the serializer's "may not be
null" rejection (pinned as-is), `start >= stop` was already refused. A
move-only edit (`object_id` alone) — today a crash — validates the effective
interval and succeeds. Measured and pinned: the wire contract is UTC wall time
both ways; a booking straddling the 2026-03-29 Europe/Amsterdam
spring-forward round-trips exactly (00:45 CET → 04:15 CEST).

**Decided (owner, prompt 18 §2.1): overlap stays accepted** — two bookings of
one tool over overlapping times both succeed; the scheduler's load model
already treats bookings as load, the disagreement is with the UI's picture, and
a rejection would change responses the frontend sees today. Pinned so no
future "fix" lands silently; `docs/schedule-items.md` §2.

**`ToolItem.block` (prompt 18 §2.6): vestigial.** Nothing writes it
(the hot-loop `block` is the scheduler's own temporary step-blocking frame);
the client cannot set it — neither view's whitelist carries it. Pinned both
ways. **`last_update` (C26's last share): closed.** The model-method
SELECT+UPDATE per row write is gone; one statement after each endpoint's
write (`bump_schedule_last_update`). Deliberately **not** signals — they fire
per instance and disable fast-delete (`deletion.py:231`), which would bump on
cascades and queryset deletes that do not bump today. Pinned both directions.

**The feed (prompt 18 §1, S13):** `constant_time_compare` replaces `==`; the
credential is read through a 30 s read-through cache invalidated on every
`Globals` write (rotation takes effect immediately — the "restart to rotate"
complaint is gone); **empty password = feed off (fail-closed), never "allow
all"** — the verdict on S13's fourth complaint; `get-schedule-creation-settings`
logs a server-side warning while the feed is disabled (client-visible field
gated by §0). The exposure is measured and pinned: one shared password sees
**every prefix** — titles, the sheet's name as "Owner", tool area, runsheet
link (`docs/schedule-items.md` §5); the query-parameter arrival (logs/history/
`Referer`) is the frozen contract, and the structural fix — per-consumer
tokens with a prefix mask — is proposed there (§6), not implemented (schema +
frontend coordination). django-ical 1.10.0 is Django 6.1 compatible
(declares `Framework :: Django :: 6.1`, requires `django>=5.2`) — no action.

**Suite:** `pytest tests/test_scheduling_contract.py tests/test_scheduling_items.py -q`
→ **43 passed**; `manage.py check` clean; no migrations (no model changes);
full suite → **1111 passed**.

**Deferred to owner** (`docs/schedule-items.md` §7): overlap rejection /
conflict flag; per-consumer feed tokens and a header-based arrival path; a
horizon check on item times (far rows are silently inert today);
category-level restriction in the scheduling views.

**For the next session:** C11/C15 remain open (`utils_mixin`); the §5
resource-order gate still awaits an explicit approve/reject; prompt 19 owns the
ledger reconciliation (S13's arrival-path caveat and S6's proposal are recorded
in the ledger) and the repo-wide print-zero gate.

---

## 2026-12-17 — Phase 6 review: the mule's catch-up could fire on a day nobody chose, and the feed still walked its FKs

Scope: a read-back of prompts 15-18 against the code (no new prompt). The
prompts' own DoD gates were green before this session — `manage.py check`,
`makemigrations --check`, the four scheduling suites (88 tests) and the grep
gates — so this is defect-hunting, not construction. Three findings; two were
live defects in `mule.py`, one an unfinished prompt 17 §7 requirement.

**Fixed (behavioural, mule only — no HTTP surface touched):**

* **The week-day mask on the missed-update catch-up was dead code.**
  `reverse_list` holds one *character* per day, so `if not
  reverse_list[update_today.weekday()]` tested a non-empty string: `'0'` is
  truthy, the guard never returned, and the "was today's update missed?" logic
  ran on days the mask excludes. An update enabled for Mon–Fri (`week_days=31`
  → `'1111100'`) therefore rescheduled on a Saturday or Sunday boot. Comparison
  with `'1'` now; `mule.py:189`.
* **The catch-up fired before the planned moment had arrived.** `check_updates()`
  runs at mule start and every three hours, so this path is hit on every boot
  and deploy. With a boot at 01:00 and the update planned for 03:00, `last_ran`
  (the previous run) is by definition more than the ten-minute grace before
  `update_today` → `perform_delayed_update(update_today)` ran immediately,
  hours early, and anchored in the **future** — which makes `run_update` count
  items that have not finished yet as "should be finished" and reschedule their
  sheets. Added `if update_today > now: return` (`mule.py:200`): only a moment
  that has passed can have been missed. The ten-minute grace is unchanged, so a
  restart minutes after a successful run still does not run it twice.
  Pinned four ways (`test_mule_catch_up_*`); the two refusal tests were verified
  to fail against the pre-fix code and the two accept tests to pass both ways.
* Both new mule tests carry `transaction=True` for the reason the module
  docstring already gives: `check_updates()` calls `connections.close_all()`,
  and inside the plain mark's wrapping atomic block the closed psycopg
  connection is unrecoverable (`OperationalError: the connection is closed`) —
  which is also why the pre-existing mule test carries the mark.

**Completed (prompt 17 §7, the N+1 prompt 15 quantified):** `get-schedule-data`
got its `select_related` in prompt 17; `EventFeed.items()` did not, although the
feed serialises the same `AbstractItem`/`ToolItem` properties — three SELECTs
per event. Both querysets now join (`views.py:1006`), and
`test_feed_cost_is_flat_in_the_number_of_events` pins the flat cost (4 events vs
8, identical statement count, every event still in the body; verified to fail
without the join).

**Checked and deliberately left:**

* `clear-schedule` with `{"clear_switch": 1}` and **both** `clear_upcoming_items`
  and `clear_past_items` false leaves `tool_items`/`wait_items` unbound →
  `UnboundLocalError` → the route's HTML 500. Same response family as the pinned
  `{}`-body 500, so the fix (a `ParseError`) would be a status-code change on an
  invalid body — contract-gated by prompts/17 §0, left to the owner.
* **C11/C15 stay open** (`utils_mixin.py`). C11's premise does not hold as
  written: both branches of the `if not resource_type: … else:` assign all four
  names, and the parameter is a `ct.bint`, so a "third type" cannot reach it.
  C15 (the whole-array copy per chain check) is real, but every fix trades a
  byte-identical schedule for a scratch-buffer dance; prompt 16 §0 makes a
  changed schedule a user-visible change, so it stays out without a parity
  harness.
* `django_assert_num_queries` vs `CaptureQueriesContext`: the repo's scheduling
  tests use the latter, and the feed test follows them.

**Verification:** `manage.py check` exit 0; `makemigrations --check --dry-run`
→ "No changes detected"; `pytest tests/test_scheduling_contract.py
tests/test_scheduling_worker.py tests/test_scheduling_jobs.py
tests/test_scheduling_items.py -q` → **93 passed** (14 + 29 + 20 + 30); full
suite → **1116 passed**. `docs/schedule-jobs.md` §6 gained the three catch-up
rules; `docs/schedule-items.md` §5 gained the feed's query budget.

## 2026-12-17 — Phase 7 reviewed line by line: two deliverables were missing, and the ledger still misrendered and miscounted

Scope: prompts/19 T1-T8 landed in an earlier session (the twelve commits below). This session
changed **no application code and no test logic** — it read those commits and `docs/ledger.md`
back against the tree, closed the two prompts/19 §2 items that had no deliverable, and corrected
the statements that had stopped matching the files. Every number here was re-run, not recalled.

**The twelve Phase 7 commits**, as `git log --oneline 22c4424..HEAD` shows them (`8f89de6`'s own
prose is loose about its neighbours, so these are from git, not from a doc): `ced0255` ruff rule
set widened, 857 findings cleared · `1bcdf68` `ruff format` landed separately · `36696a4` one
`[tool.mypy]` + pip-audit declared · `0b09dc9` **pillow 12.3.0 → 13.0.0, clearing 42
vulnerabilities** · `73913f4` deprecation sweep (the pandas PDEP-8 landmine) · `1f05d8d` additive
`GET /healthz` · `225e6fb` uwsgi review + `deployment.md` + media-exposure guards · `57de751`
GitHub Actions CI · `4e038bb` scheduling contract freeze + `oncall.md` · `8f89de6` the 68-row
ledger reconciliation · `0d9c5e6` **S16** history purge · `18aa713` S16 ledger row.

**The two deliverables that were not there** (prompts/19 §2 asked for both):

* **Q5's pre-commit hook.** `.pre-commit-config.yaml` — created at the **repo root**
  `/home/ronald/git/Azura-ELN/`, not in `backend/`, because `pre-commit` only reads a config from
  the top level of the git repository, and a clone has `backend/` as a subdirectory. Two hooks,
  both `repo: local` + `language: system` running `cd backend && .venv/bin/ruff check .` and
  `cd backend && .venv/bin/ruff format --check .` — i.e. the **same two gates CI runs**, against
  `pyproject.toml`'s existing ruff config, so the rule set and the exemptions are not duplicated
  into a second source of truth. They fail loudly (`No module named 'ruff'`) rather than silently
  passing when the venv is absent, and both were confirmed to bite by planting an unused import,
  which turned the whole run red. `pre-commit` is declared in `requirements-dev.txt` with the
  repo-root location and the one-time `pre-commit install` written next to it. **Q5 is now
  `fixed`**, and its row left the ledger's open-rows table.
* **pip-audit recording.** The tool was declared in `36696a4` and the pillow fix landed in
  `0b09dc9`, but **no document said what the scan found**. Ledger **§6.9** now does: the original
  scan hit **42 known vulnerabilities in pillow 12.3.0**, all fixed in 13.0.0 with no 12.x patch
  that closes any of them — which is why `requirements.in:33` reads `Pillow>=13,<14` and
  `requirements.txt:20` pins `pillow==13.0.0`, a **major** bump raised and approved before
  applying. Re-run today: **both manifests audit clean, exit 0**. Two caveats recorded with it:
  because these are `>=` floors and there is **no lockfile** (the `uv.lock` step prompts/19 §5
  lists as optional was not taken), pip-audit on an unpinned manifest audits what resolves
  *today*, not what production runs; and `pip-audit` cannot see packages outside both manifests —
  in this deployment that means **uwsgi** (§6.4).

**New on-call section** (`docs/oncall.md` §5.6): the diagnosis for ledger **§5.9** — the
`shared/html/*.html` templates are opened by a **CWD-relative** path (`shared/utils.py:182`,
`shared/serializers.py:82,101,138,170`), and `ActivateView.get` (`shared/views.py:572-607`)
saves `is_active = True` and *then* reads the template inside a bare `except:` — so a wrong
working directory yields a "Your account is not active. Activation failed" page for an account
that **is** active, with no log line. It works today only because `uwsgi/uwsgi.ini:10` sets
`chdir`. The section gives the interim mitigation (launch with the repository root as CWD), the
log line that never appears when this is the failure, and the SQL that separates "the mail broke"
from "the user never clicked the link".

**Ledger corrections, each re-measured rather than restated:**

* **Three rows did not render.** `S16`, `C34` and `Q8` each carried a stray leading `| `, so the
  parser saw an empty first column and shifted every field after it — the status, the subject and
  the evidence all landed one column to the right. The rows were right and the table was wrong;
  the three prefixes are gone and all four tables now have uniform column counts.
* **Q5 moved `open` → `fixed`,** which changed the headline. The intro said seven rows were open
  and listed them; it now says **six** — **S14, C2, C11, C15, C30, C34** — and those six remain
  the deploy-decision list. Summary table recomputed: **51 fixed / 5 deferred-contract / 3
  deferred-approved / 3 not-a-defect / 6 open**, 68 total.
* **§6.3's mypy figure was stale-by-default and the scope claim was missing.** Re-run:
  `Found 455 errors in 48 files (checked 107 source files)` — the number is unchanged, but §6.3
  also implied the Phase 7 scope declaration had not been made. It has: `[tool.mypy]` holds
  `disallow_untyped_defs = true` for `shared` / `resources` / `runsheets` / `scheduling` and keeps
  `backend`, tests and scripts permissive. What is missing is the *fixes*, not the scope.
* **S16's "12 source/doc files cite the dump" is 13.** Recounted by grep; the claim is the reason
  the file is kept on disk, so the count matters.
* **§7's verification matrix gained rows 10-12** — `pip-audit` on both manifests and
  `pre-commit run --all-files` — because those two prompts/19 §2 items had outputs and no place
  to show them.

**Two docstrings that contradicted the build — same sentence, two files.**
`backend/settings/test.py` said `pyproject.toml` "deliberately still pins
`DJANGO_SETTINGS_MODULE = "backend.settings"` … opt into this one with
`AZURA_SETTINGS_FLAVOUR=test`", and `tests/conftest.py`'s item 1 repeated the same claim (plus a
pointer to a guard at `tests/test_settings.py:265` that guards something else). `pyproject.toml:11`
pins **`backend.settings.test`**, and a test asserts it: `tests/test_settings.py:366` requires the
literal `DJANGO_SETTINGS_MODULE = "backend.settings.test"` in the pytest ini, while `:361` walks
`manage.py`, `backend/wsgi.py` and `backend/asgi.py` requiring `backend.settings` in each. So the
tree is correct, the tests encode it, and **the prose is what was wrong** — including the reason,
which `pyproject.toml` itself states and prompts/03 §8 records: pytest-django forces the settings
import inside `pytest_load_initial_conftests`, before `tests/conftest.py` is imported, so the
flavour cannot be chosen from a conftest and must be named in the ini. Both docstrings now say
that, and note that `conftest.py:37`'s `setdefault("AZURA_SETTINGS_FLAVOUR", "test")` still earns
its place as the fallback for a command-line `DJANGO_SETTINGS_MODULE=backend.settings pytest`,
while an explicit `AZURA_SETTINGS_FLAVOUR=dev` still overrides. No behaviour changed: this is
comment text in a test helper and a settings module.

**`prompts/00-CONTEXT.md` refreshed where it had drifted:** §2 git state (branch at the Phase 7
tip, **53 ahead** of `origin/master`, all unpushed; S16 closed by `0d9c5e6`, and the reminder
that a rewritten history still needs `git merge-base --is-ancestor origin/master HEAD` before a
push); §3 rewritten — there are **two** `.gitignore` files and the root one's patterns are
written from `/home/ronald/git/Azura-ELN`, which is why the local settings file is
`backend/backend/settings_local.py` and why the `backend/settings_local.py` spelling elsewhere
means the path *inside* this working directory; the bare `migrations` pattern is gone (B9) and
`developmentdb_backup.sql` is now ignored; §4 gained the single deliberate exception to "all URL
paths are contract" — `GET /healthz`, mounted outside `api/` and pinned at the root by
`tests/test_healthz.py::test_healthz_is_registered_at_the_root_not_under_api`; §6.2's S16 row and
S7's bare-except count (**45** in `shared/`, the earlier 48 having counted a commented-out
handler); and §6.4's Q rows now carry the measured Phase 7 status — LOGGING at
`backend/settings/base.py:381` (console + rotating file, 5 MiB × 5, `%(process)d` so a worker, a
mule and a forked run child are separable), ruff **112 → 857 → 0** in `ced0255`, CI on a
`postgres:18` service container with Python **3.14**, and every cited test name checked to exist
(`test_logging_has_console_rotating_file_and_the_azura_logger`,
`test_default_auto_field_declared_consistently`).

**Verification** (all of it re-run in this tree; the only non-doc edits were two docstrings —
`backend/settings/test.py` and `tests/conftest.py` — so the suite count is the ledger's §7 row 3
and stayed where it was): `ruff check .` → `All checks passed!` ·
`ruff format --check .` → **149 files already formatted** · `manage.py check` → `System check
identified no issues (0 silenced).` · `makemigrations --check --dry-run` → `No changes detected` ·
`pip-audit --strict -r requirements.txt` → exit **0**, `No known vulnerabilities found` ·
`pip-audit --strict -r requirements-dev.txt` → exit **0**, same · `pre-commit run --all-files`
from the repo root → both hooks **Passed** · `pytest -q` → **1133 passed, 11 warnings**
(unchanged from §7 row 3).

**The review recorded one thing Phase 7 left out, and it is now implemented.** `GET /healthz`
bounded nothing: the only thing that could ever reap a probe stuck on a wedged — as opposed to down —
database was uwsgi's `harakiri = 1800` (`uwsgi/uwsgi.ini:32`), which is ninety seconds per request and
kills the worker rather than failing the probe. Meanwhile `docs/deployment.md` §8 tells an operator to
point a load balancer or systemd watchdog at it, and its "Failure | `503`" row promises a verdict that
automation can act on. The probe was correct about *down* and silent about *stuck*.

It is now bounded, and the trap the review predicted is the reason the code looks the way it does —
`SET statement_timeout` is session state, and Django holds one connection per thread open for the life
of the process, so a probe that narrows it without putting it back hands the health-check budget to the
next real request that borrows that connection. `backend/health.py` gained `bounded_statement_timeout`
and `HEALTH_CHECK_STATEMENT_TIMEOUT_MS` (`AZURA_HEALTH_CHECK_STATEMENT_TIMEOUT_MS`, default 100 ms,
`0` = off). Four details, each of which is a bug if simplified away:

* It **reads the session's current `statement_timeout` and puts that back** rather than `RESET` /
  `SET ... = DEFAULT`. `DEFAULT` restores the *server's* configured value, so it would quietly
  un-configure a database whose operator set a global timeout, or a session another layer had narrowed.
  The read costs one statement on a probe that costs three.
* It uses `current_setting()` / `set_config()` instead of `SHOW` / `SET` because those are function
  calls, so the cap and the restored value travel as **bind parameters**. PostgreSQL's `SET` grammar
  rejects a placeholder (`SET statement_timeout = $1` is a syntax error) and psycopg3 binds
  server-side, so `SET` would have forced string interpolation into SQL.
* The restore is in a `finally`, so a cancelled probe cannot leave a narrowed timeout behind. A restore
  that itself fails means the connection is unusable regardless; it is logged as
  `health event=statement_timeout_restore_failed` and swallowed, beside the failure that matters.
  Observed in the test run: inside a pytest-django transaction, which a cancellation aborts, the
  restore does fail and the probe still answers 503. Real requests are not inside a transaction —
  `ATOMIC_REQUESTS` is not set anywhere — so that path is a test artifact, not production behaviour.
* It bounds the **statement**, not the connection. `connect_timeout` is a `DATABASES` option and was
  deliberately not set: it would apply to every query in the app, and how the production database is
  dialed is a deployment decision (deployment.md §4.3, §8).

`tests/test_healthz.py` went from 6 tests to **10**. The old `test_healthz_issues_exactly_one_query`
could not survive as written — the bound is three more statements — so it now pins the property that
still matters: exactly one statement touches data, and that statement is `SELECT 1`. New: the exact
read → cap → probe → restore ordering, **with a planted prior value asserted to come back**; the
restore on the failure path; that the cap actually bites (`SELECT pg_sleep(5)` under a 50 ms cap raises
in ~60 ms, and raises it as a `django.db.utils.DatabaseError`, the only class the view catches — so a
wedged database produces the 503 a watchdog acts on, not a 500 it ignores); and
`override_settings(HEALTH_CHECK_STATEMENT_TIMEOUT_MS=0)` proving the documented escape hatch.

Measured after the change: `tests/test_healthz.py` **10 passed** · `tests/test_settings.py` **36
passed** (the `ENV_VAR_DOC` guard had to learn the new variable, and `settings_local.example.py` now
documents it) · full suite **1137 passed, 11 warnings in 111.55s** · `ruff check` → `All checks
passed!` · `ruff format --check` → **149 files already formatted**. `docs/deployment.md` §8 and
`docs/oncall.md` §2 (new §2.2, "The 503 is a timeout, not an outage") carry the operational side,
including that the cap belongs below the watchdog's own probe timeout with a margin. `docs/ledger.md`
§7 notes that rows 3 and 6 of that matrix are the pre-change run.

---

## 2026-12-18 — Phase 8b (prompt 22): the prod cache stops being per-process, H1 fixed

Scope: `prompts/22-sub-settings-shared-cache.md` executed end to end — the `prod` flavour now
resolves `CACHES` to Django's `DatabaseCache` (table `azura_cache`), so the 2FA handoff marker,
the `AUTH_OTP_MAX_ATTEMPTS` counter and the single-use reset marker are ONE budget across the
four uwsgi workers instead of four. Full detail in that prompt's `## Session log`; below are the
cross-cutting facts that outlive the prompt.

- **`BaseCache.incr` is not atomic, and `DatabaseCache` inherits it.**
  `django/core/cache/backends/base.py:275-285` implements `incr` as get → +delta → set;
  `LocMemCache` overrides it under `self._lock`, `DatabaseCache` does not. Measured: 4 threads ×
  25 incr against one key → 75 of 100 lost on DatabaseCache, 0 on LocMemCache. Any future code
  relying on `cache.incr` for a hard cap on a database-backed cache is racy (under-counts only —
  it can never fabricate attempts). The smallest real fix (dedicated counter table +
  `INSERT ... ON CONFLICT ... DO UPDATE ... RETURNING count`, or `SELECT ... FOR UPDATE`) is
  recorded in `docs/ledger.md` §8 as an operator decision; deliberately not built here.
- **Django 6.1 API correction.** `CacheHandler.create_connection(alias)` takes only the alias
  (`django/core/cache/__init__.py:43-53`) and reads `CACHES` from settings; the three-argument
  `create_connection(alias, params, alias)` form sketch used in prompt 22 §4.3 does not exist in
  this version. The test-side equivalent is constructing the backend class directly —
  `DatabaseCache(table, params)` — which is the same call the framework makes internally.
- **`.tmp/` hygiene.** Stale scratch modules in `.tmp/` (`inspect.py`, `probe.py`,
  `inventory.py`) shadow the stdlib and break `django.setup()` for anything run from that
  directory. Scratch scripts must strip their own directory off `sys.path` before importing
  Django (`.tmp/incr_probe.py` does).
- **`LocMemCache` is process-global** — an in-process "second worker" can never demonstrate
  cross-process cache divergence. The honest probe for this class of finding is a real
  subprocess (see `tests/test_shared_auth.py::_h1_run_fresh_worker`).
- **Host state:** the §6 demo created a real `azura_cache` table in the scratch DB `azura_scratch`
  (192.168.2.25). `azura_cache` is not app-prefixed, so
  `tests/test_migrations_baseline.py::test_every_application_table_exists` is unaffected
  (verified empirically).
- **Counts:** `tests/test_settings.py` 36 → 40 · full suite 1142 → **1149** · ruff format
  **158 files**. No test deleted. Nothing committed — awaiting the user's go-ahead.

---

## 2026-12-18 — Phase 8c (prompt 23): the auto-login credential is revoked on logout and password reset, H2 fixed

Scope: `prompts/23-sub-shared-auth-openid-rotation.md` executed end to end — `User.openid` is
now rotated on logout and password reset (with `openid_2fa` reset) and carries a unique
constraint, so a copied auto-login cookie dies at the next logout/reset instead of living its
full four weeks. Full detail in that prompt's `## Session log`; below are the cross-cutting
facts that outlive the prompt.

- **Django 6.1 API correction.** `connection.introspection.get_indexes(...)` no longer exists.
  The replacement is `connection.introspection.get_constraints(cursor, table)` — a dict keyed
  by constraint name with `columns` / `unique` / `index` / `primary_key`. Prompt 23 §4.6
  sketched the removed spelling; the schema test uses `get_constraints` and introspection
  rather than `EXPLAIN` (at fixture scale the planner may pick a sequential scan on a
  handful-row table, so an EXPLAIN assertion can pass by accident).
- **Python 3.14 PEP 758 is in the tree.** `ruff format` (targeting py314) rewrites
  `except (A, B):` to the paren-less `except A, B:` — valid 3.14 syntax, and
  `ruff format --check` enforces it. Do not "fix" it back; the first such occurrence is
  `shared/views.py::_logout_credential_user_pk`.
- **The auto-login credential is now revocable, and revocation is the only mechanism it has.**
  `LogoutView` and both `PasswordResetView` `set_password` sites call
  `rotate_openid(user_pk, reason)` (`shared/views.py`): `openid=uuid.uuid4()` +
  `openid_2fa=False`, `.update()` so concurrent requests cannot resurrect the old value,
  `DatabaseError` caught narrowly and logged (`auth event=openid_rotation_failed`), never
  raised — logout must stay 200-for-everyone. A revoked cookie answers auto-login with 403
  `User not found!` and `auth event=auto_login_unknown_openid`. Registration's third
  `set_password` site needs no rotation (a fresh row carries no credential) — commented, not
  silent. Residual, flagged for prompt 27: logout rotation is unauthenticated, so a third
  party can force another user to log in again — nuisance-level CSRF, not takeover.
- **Migration `shared/0003_user_openid_unique` repairs before it constrains.** Hand-written
  `RunPython(reassign_duplicate_openids, RunPython.noop)` ahead of the `AlterField`: the
  lowest-pk row per duplicated openid keeps the value, the rest get a fresh `uuid4()` +
  `openid_2fa=False`, each logged `auth event=openid_duplicate_reassigned user=<name>
  migration=shared.0003` (those users are logged out of auto-login — the log is the only
  record). Reverse is a deliberate no-op.
- **Backup restore cannot violate openid uniqueness — measured, not assumed.**
  `UserBackupSerializer` (`fields = "__all__"`) exposes `openid` as `read_only=True,
  validators=[], required=False` because the model field is `editable=False`: the archive
  carries openid but never writes it. An overwritten row keeps its own value, a new row takes
  the fresh default; two tests pin both shapes end to end.
- **Counts:** `tests/test_shared_auth.py` 31 → 36 · `tests/test_migrations_baseline.py`
  10 → 12 · `tests/test_backup.py` 60 → 62 · full suite 1149 → **1158** · ruff format
  **159 files**. One weakness-pinning assertion replaced by two stronger ones (justified in
  the diff); no test deleted. Nothing committed — awaiting the user's go-ahead.

---

## 2026-12-18 — Phase 8d (prompt 24): the interpreter floor is declared, tested and fenced at 3.13

Scope: `prompts/24-sub-quality-python-floor.md` executed end to end — the PEP-758
parentheses-free `except` sites are restored to parenthesised (3.13-parseable) form,
`[tool.ruff] target-version` moved py314 → py313 with a do-not-tidy-back comment,
`docs/deployment.md` §2 declares "Python >= 3.13; developed and CI-tested on 3.14.4", a
runtime `ImproperlyConfigured` guard lives in the settings flavour shim, and the syntax is
pinned by an AST test plus a `ruff check --target-version py313 .` CI step. Full detail in
that prompt's `## Session log`; below are the cross-cutting facts that outlive the prompt.

- **The H4 count moved while this prompt waited: 16 sites / 10 files became 17 / 11.**
  Prompt 23's formatter run produced one more site
  (`shared/views.py::_logout_credential_user_pk`) and its session log said "do not fix it
  back"; prompt 24 supersedes that instruction. Lesson for the wave: while the ruff target
  is py314, *any* formatter run re-triggers H4 — the class closes only when the target
  moves, which is why 24 lands before 25's floor step and why the second commit's
  pre-commit run is the proof the hook is green again.
- **`.python-version` refused, with the reason on the record.** Neither pyenv nor mise is
  installed on this host (`command -v` both empty), so nothing would read the file; an
  unread declaration is decoration — the same objection prompt 24 §3 raises against a
  `[project]` table. The floor now lives in three places a person or a tool actually
  reads: `[tool.ruff] target-version`, the settings-shim guard, and `docs/deployment.md` §2.
- **`ast.get_source_segment` carries the parentheses** for a parenthesised except-tuple
  (CPython's position information spans them; measured on 3.14) and omits them for the
  bare form — that is what makes the read-back check in
  `tests/test_structure.py::test_multi_exception_handlers_carry_parentheses` possible at
  all. The parsed node alone cannot distinguish the two forms on 3.14; the docstring says so.
- **Commit 1 carries `--no-verify`, deliberately.** The pre-commit format hook under the
  py314 target refuses the parenthesised state — which is the defect, not a reason to
  weaken the commit. The prompt's "do it with the formatter disabled" is honoured at the
  git level; the hook passes again from the second commit onward (verified on its own run).
- **The floor is a claim about syntax, not about dependencies.** `requirements.txt` was
  pip-compiled on 3.14 with zero `python_version` markers; the CI step proves the syntax
  floor only. Recompiling for 3.13 remains the owner's decision — recorded verbatim in
  substance in `docs/deployment.md` §2 and in the prompt's session log.
- **Counts:** suite 1158 → **1161** (+3: one AST syntax guard, two floor-guard tests) ·
  ruff format **159 files** · no test deleted.

---

## 2026-12-18 — Phase 8e (prompt 25): the quality gates that exist but never run, now running

Scope: `prompts/25-sub-quality-ci-gates.md` executed end to end — `pip-audit` and a mypy
non-regression gate wired into `.github/workflows/backend-ci.yml`, `create-random-headers`
refusing an empty `Step` table before the first write, and `/healthz` exception coverage made
durable by tests. Full detail in that prompt's `## Session log`; below are the cross-cutting
facts that outlive the prompt.

- **The 455 mypy errors were never the current number — and the gate is the fix for that class
  of staleness.** Preflight measured **462 errors / 53 files / 109 sources**; a git worktree at
  the pre-wave commit `93c58be` measures exactly **455 / 48 / 106**, so the whole delta is
  prompts 21–24 landing after the figure was recorded. `docs/ledger.md` Q4 still says "455
  across 48 files" and is now visibly stale; the committed `mypy-baseline.txt` (105 rows, 462
  errors) is the durable replacement — future drift is caught by `scripts/mypy_gate.py`, not by
  prose that has to be re-measured by hand. The gate's contract: fail on any increased
  `(file, error-code)` count or new pair, print decreases, `--update` for a deliberate refresh,
  exit 2 when mypy cannot run at all. Proven to bite on an injected error (§3.4) before commit.
- **`pip-audit` fails loudly, measured.** Pointed at an unreachable vulnerability service it
  exits 1 with a `ConnectionError`; the local baseline is green (`No known vulnerabilities
  found`, exit 0). The step audits `requirements.txt` only — the runtime manifest is what
  executes on the server — and the workflow comment carries the `--ignore-vuln` escape-hatch
  rule: maintainer approval plus a named reason and review date, never on the agent's initiative.
- **A test that passed by accident is still a hole.** `test_a_failed_random_batch_leaves_no_sheets_at_all`
  (prompt 12 §5) asserted the random batch rolls back on failure, but with an empty `Step` table
  the batch crashed earlier — via the very `randint(0, -1)` defect prompt 25 fixes — so the
  `ExplodingSerializer` it plants was never reached. Re-planted with one step, it now exercises
  what it names. Lesson for the wave: when a defect pin and a behaviour pin share a fixture, the
  defect can silently swallow the behaviour test.
- **The `create-random-headers` empty-table decision is 400 `ParseError`**, recorded in
  `docs/api/runsheets.md` §3.1/§13 and `docs/ledger.md` §5.10: the route is superuser- and
  DEBUG-gated, so no production client observes the change and no frozen cell moves; the cell
  that changed (Django's HTML 500 crash) was a defect, not a contract. The one-row success case
  is pinned beside it so the refusal cannot quietly become a disabled feature.
- **`/healthz` exception coverage is now a test, not an argument.** The dead finding ("catches
  `django.db.DatabaseError`, misses psycopg errors") stays dead: the handler imports
  `django.db.utils.Error`, the base of every Django database failure — and `InterfaceError` sits
  *outside* the narrower `DatabaseError` subtree (measured `__mro__`), so only catching `Error`
  covers it. A parametrised test pins 503 for `OperationalError`/`ProgrammingError`/
  `InterfaceError` with the connection usable afterwards, and the negative pins that a non-DB
  exception propagates (it does today — §5.3 found nothing to fix). Handed to prompt 27 for the
  ledger.
- **Proposed, not shipped:** the `[tool.mypy]` override at `pyproject.toml:191` uses
  `module = ["backend.*", "manage", "test_*", "conftest", "schema_diff"]`, and mypy warns the
  bare-name patterns must be fully qualified. Renaming them (`tests.*`, …) changes counts and
  needs a baseline refresh in the same commit — the owner's call; prompt 25 §3 forbids touching
  `[tool.mypy]` to make the gate pass, so it was reported instead.
- **Counts:** suite 1161 → **1166** (+5: three parametrised healthz classes, one healthz
  negative, one one-step success; the prompt-12 crash pin rewritten in place, none deleted) ·
  ruff format **159 → 160 files** · commits `0f37fc9`, `1ada583`, `26796c8` + the docs commit.

## 2026-12-18 — Phase 8f (prompt 26): the scheduler's chain path was crashing on every call, and the C15 copy it was blamed for was inert

Scope: `prompts/26-sub-scheduling-chain-copy.md` executed end to end in two commits —
`8f056b8` (crash repair) and the C15 deletion. Full detail in that prompt's `## Session log`;
below are the cross-cutting facts that outlive the prompt.

- **The prompt's premise was broken, and the breakage was the finding.** C15 said the chain
  path was an O(n²) hot spot; in production shape it was a **crash site**:
  `_check_chain_availability` ran `np.where` against Python-list ids (`utils.py:979`), which
  NumPy >= 2 rejects with `ValueError` — every scheduling run with `strict_prioritization`
  on and a step's `chain & chain_needed` died uncaught. No fixture ever entered the path
  (§5(b) confirmed exactly that), so the crash survived every suite run. The owner chose a
  two-step landing: repair first as its own commit, deletion second.
- **Verdicts are unchanged by the repair.** Under NumPy 1.x the same lines silently selected
  zero columns, so the copy's writes never fired there either; the repair restores the
  intended semantics and makes the prompt's "exactly equivalent" deletion claim meaningful
  rather than lucky.
- **The C15 copy was provably inert — now proven, not argued.** A 642-configuration
  differential sweep against a verbatim copy-and-write transcription passed before and after
  the deletion; measured −10.5% wall time and tracemalloc peak 0.6 → 0.0 MiB, in the
  interpreted-Python regime only (no extrapolation to a Cython-compiled build). §4 addendum:
  the `first_index` selection died with the writes (ruff F841 + §4's own dead-code rationale);
  deleting it was the only ruff-clean completion of the deletion, and it is recorded as such.
- **Counts:** suite 1166 → **1170** (+4: three chain-path guards from the repair, one
  differential sweep) · ruff format **160 files** · ledger C15 → `fixed` (open rows 6 → 5),
  C11's chain-function citation refreshed to `:421-432`; prompt 27 still owes the full
  reconciliation (the C23 row's "line 347" citation for `test_resource_selection_gate` was
  already stale before prompt 26 — the test now sits at line 350).

## 2026-12-18 — Phase 8g (prompt 27): the ledger was reconciled, and the mypy gate was **red** at HEAD

Scope: `prompts/27-sub-docs-ledger-reconciliation.md` — `docs/ledger.md` re-derived row by row
against `060ed25`, plus one code file the prompt nominally forbids. Full detail in that prompt's
`## Session log`; below are the facts that outlive it.

- **The gate was red and no report had said so.** `scripts/mypy_gate.py` failed at HEAD:
  `mypy: 464 errors, baseline 462, 2 regressions`, exit 1, and CI runs that step. Both errors
  came from `060ed25` (prompt 26), which added them without refreshing `mypy-baseline.txt`.
  **Rule for every future prompt: a commit that adds mypy errors refreshes `mypy-baseline.txt`
  in the same commit, or CI is red the moment it lands and the next session inherits a red gate
  as background noise.** The errors here were genuine, so they were fixed at the source and the
  baseline was left alone — the gate now reads `462 errors, baseline 462, 0 regressions`
  (`d35ddee`).
- **The mypy shape that caused it is worth remembering.** In
  `tests/test_scheduling_worker.py::test_chain_availability_matches_the_copy_reference` a
  `configs: list[tuple]` was built from tuples of **two different arities** (8 slots in the grid
  rows, 9 in the edge/seeded rows), and the grid loop used the name `config` for the 8-tuple
  before `for position, config in enumerate(configs)` reused that same name. mypy bound the name
  to the 8-element shape, reported the ninth-element read as out of range and marked the seeded
  branch unreachable. The fix is structural, not a `type: ignore`: **uniform arity in every
  element of a heterogeneous list, an explicit annotation, and no name reuse across loops.**
- **Ledger authority is symmetric.** Applying the ledger's own rule literally moved rows in both
  directions — three that were wrong in the **pessimistic** direction are now `not-a-defect`
  (**C2b** sequence exhaustion, unreachable; **C11** both arms assign; **C34** the `File` is
  consumed inside its own `with`), and **C9 / C31** were upgraded from `fixed (read side)` because
  the write side landed and is pinned. Only **S14** (stateless session JWT, no revocation) and
  **C30** (seven `DateTimeField(blank=True)` columns) stay `open`. `§5.5` and `§5.8` are marked
  **executed**; `§5.9` (CWD-relative template open swallowed by a bare `except:`) is still the
  best cheap fix in `shared/` and nobody has taken it.
- **Citations rot faster than prose.** ~30 line references in the ledger had drifted — most of
  them `shared/views.py` (+7 lines after prompt 23's `rotate_openid`) and `shared/backup.py`. Two
  habits prevent it: **qualify a path with its directory** (`backend/settings/base.py`, never
  `base.py` — a bare `base.py:433` matches three files and hides the drift), and **cite a test by
  name first, line second**.
- **Environment fact, and it will bite again:** two pytest runs must not overlap. The second one
  fails every test at setup with `psycopg.errors.DuplicateDatabase: database "azura_scratch_test"
  already exists` — the suite owns that database name and does not share it. A wall of ERRORs of
  that shape means "another suite is running", not "the code is broken".
- **Counts:** suite **1170 passed** (unchanged) · mypy **464 → 462** in the baseline's own words,
  gate exit 0 · ruff `check` / `check --target-version py313` / `format --check` all clean,
  **160 files** · `docs/ledger.md` **449 → 527 lines**, table rows 156 → 172, markdown column
  counts verified · commits `d35ddee` (test typing), `6569381` (ledger).

