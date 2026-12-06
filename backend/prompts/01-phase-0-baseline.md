# 01 — Phase 0: Baseline, dependency inventory, test harness

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend`.
Do only Phase 0. **Do not fix any application defect in this session.**

## 0. Ground rules

- Shell is **bash** on Linux (POSIX conventions; no PowerShell). Where an exit code matters,
  append `; echo "exit=$?"` to the command and read it back, or check `$?` directly. Non-zero
  means it failed, however tidy the output looks.
- The repo path is `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`). No spaces —
  paths do not need quoting. Activate the venv with `source .venv/bin/activate` if you prefer,
  but calling `.venv/bin/python` directly is equally fine.
- Anything printing more than ~40 lines: redirect with
  `> .tmp/X.log 2>&1` then read that file with the file-reader tool. Never dump whole logs.
  `mkdir -p .tmp` first; `rm -rf .tmp` last.
- **Ask me before:** `git push`/`reset`/`clean`; `migrate` against anything but a scratch DB
  you created; any `rm -rf` outside `.tmp`; adding a runtime dependency; changing any URL path,
  HTTP verb, or response field.
- **The HTTP API contract is frozen.** Preserve paths, verbs (including the legacy `PUT`-as-read
  and `PUT`-as-delete), JSON key names and nesting, cookie names, and status codes. The Angular
  frontend does not change.
- **Cython is optional; plain Python is the supported path.** Keep `ct.*` annotations valid as
  plain Python; never break uncompiled execution.
- Read before you write. State your plan, then implement, then verify with real output.

## 1. Why this phase exists

The repo has **no dependency manifest and no test harness**. Nothing is reproducible, nothing
is verifiable. Until that changes, every later phase is unverifiable guesswork.

Phase 0 also has to **capture the current failure state**. The app does not start, and that
exact output is the baseline later phases measure themselves against.

## 2. Facts you can rely on

- Venv `.venv` exists at the repo root, freshly created on this Linux host: **Python 3.14.4**,
  **Django 6.1.4**, and nothing else beyond `asgiref 3.13.0`, `sqlparse 0.6.1`, `pip 25.1.1`.
- No `requirements.txt`, no `pyproject.toml`, no root `setup.py` (only `cython/setup.py`).
- The four `tests.py` files are 3-line Django stubs.
- `backend/settings.py` **cannot load today**: removed engine alias
  `django.db.backends.postgresql_psycopg2`, removed `USE_L10N`, `'multiprocessing'` listed in
  `INSTALLED_APPS`, plus `django_filters` and `django.contrib.postgres` listed but unusable.
  **Leave all of that broken. Phase 1 fixes it.**

## 3. Deliverables

### 3.1 Build a real dependency inventory

Do not guess. Build it from evidence:

1. Scan every `.py` file in the repo **excluding `.venv`** for top-level and nested imports.
   Classify each as stdlib / third-party / first-party (`backend`, `shared`, `resources`,
   `runsheets`, `scheduling`).
2. Cross-check against what is installed: `.venv/bin/python -m pip list` to
   `.tmp/piplist.log`.
3. Save the result to `.tmp/imports.log` and **report the third-party import list to me before
   writing any manifest.**

Non-obvious runtime import: `scheduling/utils_mixin.py` line 17 is an **unconditional**
`import cython as ct`, and the module uses `ct.compiled`, `ct.cclass`, `ct.ccall`, `ct.bint`.
So **`cython` is a runtime dependency even in plain-Python mode** — it must not go into dev
requirements.

### 3.2 Manifests

- `requirements.in` — direct dependencies, loosely specified.
- `requirements.txt` — fully pinned. Use `pip-compile` if `pip-tools` is available; otherwise
  derive from `pip freeze` filtered to what is reachable from `requirements.in`. If you
  hand-pin anything, **say so in the report** and flag it as follow-up.
- `requirements-dev.txt` — `-r requirements.txt` plus pytest, `pytest-django`, `ruff`, mypy.

Give the version and licence of every runtime dependency you add. Add nothing the app does not
import — in particular **do not add `django-filter`** unless your scan proves it is imported.

### 3.3 `pyproject.toml`

Minimal, containing:

- `[tool.pytest.ini_options]` with `DJANGO_SETTINGS_MODULE = "backend.settings"`,
  `testpaths = ["tests"]`, `pythonpath = ["."]`.
- `[tool.ruff]` with `target-version = "py314"` (the host interpreter is 3.14), a `line-length`
  matching the code's actual style, and `exclude` covering `.venv`, `build`, `dist`,
  `__pycache__`, `mypy_cache`.

Start ruff on `E9`, `F` and bug-oriented `B` rules only. Do not enable rule sets that demand
mass reformatting; list the rest as follow-up.

### 3.4 A harness that runs *today*

Create `tests/` — keep the existing per-app `tests.py` stubs, do not delete them:

- `tests/conftest.py` — empty, with a comment that Phase 1 adds DB fixtures.
- `tests/test_dependencies.py` — must run **without touching Django**. It parses
  `requirements.txt`, rescans third-party imports the same way as 3.1, and asserts every
  third-party import is declared, failing with the list of undeclared ones.
- `tests/test_structure.py` — asserts the four apps are importable as packages, that
  `default_auto_field` is declared consistently across the `apps.py` files, and that
  `manage.py` parses.

**No Phase 0 test may import Django settings** — it cannot load yet.

### 3.5 Capture the broken baseline

Run each of these from the repo root, save to `.tmp/baseline-*.log`, and paste the first ~30
lines of each into your report:

    .venv/bin/python manage.py check
    .venv/bin/python -c "import django; django.setup()"
    .venv/bin/python -c "import scheduling.utils"
    .venv/bin/python -c "import scheduling.views"

Then **copy the interesting excerpts into `prompts/00-CONTEXT.md` under `## 9. Session log`**
so later phases inherit them. Only after that may you delete `.tmp`.

## 4. Definition of done

Paste the real output of all three:

    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pip install -r requirements.txt --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && git status --short; echo "exit=$?"

Expected: pytest green; the dry-run resolves; `git status` shows only new files
(`requirements.*`, `pyproject.toml`, `tests/`, `prompts/`).

## 5. Report format

1. **Third-party runtime imports found** — name, pinned version, one-line justification.
2. **What you deliberately did not add, and why** — especially `django-filter`.
3. **Baseline failure excerpts**, verbatim.
4. **`pytest -q` output.**
5. **Files created.**
6. **Follow-ups you spotted but did not fix.** One line each. Resisting them is the point.
