"""Phase 0 dependency-inventory guard (prompts/01-phase-0-baseline.md §3.4).

Must run WITHOUT touching Django: it only parses source with `ast` and reads
`requirements.txt`. It rescans third-party imports exactly like the Phase 0
inventory scan and asserts every third-party import root is declared in
requirements.txt, failing with the list of undeclared ones.

Extended 2026-12-07 (Phase 0 audit): an `import` statement cannot reveal everything
the app needs at runtime, so three import-blind cases are now guarded separately —
`INSTALLED_APPS` / `MIDDLEWARE` dotted paths (`corsheaders`), the DB-API driver
required by `DATABASES["default"]["ENGINE"]` (`psycopg`/`psycopg2`), and Pillow,
which Django requires for `models.ImageField` but no module ever imports.
"""

import ast
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Directories never scanned (mirrors the Phase 0 inventory scan).
EXCLUDE_DIRS = {".venv", ".git", "build", "dist", "__pycache__", ".tmp", ".mypy_cache"}

# Files excluded from the "must be declared" check, with justification.
# cython/setup.py is the OPTIONAL Cython build script (prompts/00-CONTEXT.md §7):
# its `setuptools` / `Cython.Distutils` imports are build-time only. The lowercase
# `cython` RUNTIME import lives in scheduling/utils_mixin.py and IS covered.
BUILD_ONLY_FILES = {"cython/setup.py"}

# Import roots deliberately NOT declared as dependencies, with justification.
# `backports` appears only in an `except ImportError:` fallback for `zoneinfo`
# (runsheets/utils.py:10, scheduling/utils.py:43). Python >= 3.9 has stdlib
# zoneinfo and the host runs 3.14, so the fallback is unreachable.
# Decision: drop it entirely — user, 2026-12-06, prompt 01 session.
INTENTIONALLY_UNDECLARED = {
    "backports": "unreachable zoneinfo fallback on Python >= 3.9 (host is 3.14); "
    "deliberately not declared, user decision 2026-12-06",
}

FIRST_PARTY = {"backend", "shared", "resources", "runsheets", "scheduling"}

# Import root (or settings dotted-path root) -> PyPI distribution name, for the
# irregular cases. Everything else maps to itself after case/punctuation
# normalisation. `corsheaders` is never imported anywhere — it is only named by
# string in settings.INSTALLED_APPS / settings.MIDDLEWARE.
IMPORT_TO_DISTRIBUTION = {
    "rest_framework": "djangorestframework",
    "jwt": "pyjwt",
    "corsheaders": "django-cors-headers",
    # prompts/07 §1: `shared/utils.py` now imports Pillow directly, to read image
    # magic bytes for `files/profile_pictures/<str:path>`. Until this phase Pillow
    # was invisible to an import sweep (B10: it entered only through
    # `models.ImageField`), while the distribution declared in requirements.txt is
    # `Pillow`, not `PIL`.
    "PIL": "Pillow",
}


def _normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _scan_import_roots() -> dict[str, set[str]]:
    """root -> set of relative file paths importing it (top-level AND nested)."""
    roots: dict[str, set[str]] = {}
    for path in sorted(REPO.rglob("*.py")):
        rel = path.relative_to(REPO)
        if set(rel.parts) & EXCLUDE_DIRS or str(rel) in BUILD_ONLY_FILES:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:  # relative import -> first-party, skip
                    continue
                names = [node.module or ""]
            else:
                continue
            for name in names:
                root = name.split(".")[0]
                if root:
                    roots.setdefault(root, set()).add(str(rel))
    return roots


def _third_party_roots() -> set[str]:
    stdlib = set(sys.stdlib_module_names)
    return {
        root
        for root in _scan_import_roots()
        if root not in stdlib and root not in FIRST_PARTY
    }


def _declared_distributions(requirements: str = "requirements.txt") -> set[str]:
    declared = set()
    for line in (REPO / requirements).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "-")):
            continue
        # distribution name is everything before a specifier / marker / comment
        match = re.match(r"^([A-Za-z0-9._-]+)", line)
        if match:
            declared.add(_normalise(match.group(1)))
    return declared


# Code that never ships to production. Its third-party imports may be declared in
# requirements-dev.txt instead of requirements.txt - Phase 2 (prompts/03 §8) is the
# first time a tracked file imports `pytest`.
DEV_DIRECTORIES = ("tests", "scripts")


def _is_dev_path(rel: str) -> bool:
    return rel.split("/")[0] in DEV_DIRECTORIES


def _declared_dev_distributions() -> set[str]:
    """requirements-dev.txt plus everything requirements.txt declares (it -r-includes it)."""
    return _declared_distributions() | _declared_distributions("requirements-dev.txt")


def test_requirements_txt_exists_and_is_nonempty():
    text = (REPO / "requirements.txt").read_text(encoding="utf-8")
    pins = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    assert pins, "requirements.txt has no package lines"


def test_every_third_party_import_is_declared():
    runtime = _declared_distributions()
    dev = _declared_dev_distributions()
    undeclared = []
    for root in sorted(_third_party_roots()):
        if root in INTENTIONALLY_UNDECLARED:
            continue
        distribution = _normalise(IMPORT_TO_DISTRIBUTION.get(root, root))
        files = sorted(_scan_import_roots()[root])
        app_files = [f for f in files if not _is_dev_path(f)]
        if app_files:
            # Production code must find the package in requirements.txt.
            if distribution not in runtime:
                undeclared.append(f"{root} (imported in {', '.join(app_files)})")
        elif distribution not in dev:
            undeclared.append(
                f"{root} (dev-only, imported in {', '.join(files)}; declared in "
                "neither requirements.txt nor requirements-dev.txt)"
            )
    assert not undeclared, (
        "third-party imports not declared in requirements.txt:\n  "
        + "\n  ".join(undeclared)
    )


def test_dev_only_imports_stay_out_of_production_code():
    """A package declared only in requirements-dev.txt must not be imported by the app."""
    runtime = _declared_distributions()
    offenders = []
    for root, files in sorted(_scan_import_roots().items()):
        if (
            root in sys.stdlib_module_names
            or root in FIRST_PARTY
            or root in INTENTIONALLY_UNDECLARED
        ):
            continue
        distribution = _normalise(IMPORT_TO_DISTRIBUTION.get(root, root))
        if distribution in runtime:
            continue
        app_files = sorted(f for f in files if not _is_dev_path(f))
        if app_files:
            offenders.append(f"{root} -> {', '.join(app_files)}")
    assert not offenders, (
        "production code imports packages that are missing from requirements.txt "
        "(they are only in requirements-dev.txt):\n  " + "\n  ".join(offenders)
    )


def test_test_harness_dependencies_are_declared():
    """Phase 2 (prompts/03 §8): tests/ imports pytest and pytest-django."""
    dev = _declared_dev_distributions()
    for name in ("pytest", "pytest-django"):
        assert name in dev, f"{name} is not declared in requirements-dev.txt"


def test_inventory_covers_known_runtime_imports():
    """Guard against the scanner silently finding nothing (e.g. broken walk)."""
    roots = _third_party_roots()
    # Spot-check a few roots that the 2026-12-06 inventory scan found.
    for expected in {"django", "rest_framework", "pandas", "numpy", "cryptography",
                     "jwt", "pyotp", "django_ical", "apscheduler", "cython"}:
        assert expected in roots, f"scanner missed known import root {expected!r}"
    # Phase 3a (prompts/04-phase-3-shared.md §3.1) dropped `six`: `shared/utils.py`
    # used `six.text_type`, which *is* `str` on Python 3 (the hash-input goldens in
    # tests/test_shared_tokens.py prove the swap changed nothing). No other module
    # imported it and `python-dateutil` 4.0 no longer depends on it, so it is out of
    # requirements.in and requirements.txt. The negative guard keeps a re-introduction
    # from happening silently.
    assert "six" not in roots, "six was dropped in Phase 3a; nothing may import it again"
    # And must NOT pick up first-party or stdlib roots.
    assert not (roots & FIRST_PARTY)
    assert "os" not in roots and "json" not in roots


# --- import-blind dependency guards (added 2026-12-07, Phase 0 audit) -----------
#
# prompt 01 §3.1 built the inventory from `import` statements only. Three runtime
# requirements are invisible to that method, and each one actually broke a clean
# install (`manage.py check` died in AppConfig.create on `corsheaders`; Django
# raised "Error loading psycopg2 or psycopg module"; ImageField needs PIL).
# These tests keep them from silently regressing.

DJANGO_OWNED_ROOTS = {"django"}  # django.contrib.* / django.* ships with Django

# Settings roots intentionally left undeclared, with justification.
# `django_filters` is in settings.INSTALLED_APPS but imported nowhere (B4): per
# prompt 01 §3.2 the entry goes in Phase 1, the dependency does not get added.
INTENTIONALLY_UNDECLARED_APP_ROOTS = {
    "django_filters": "B4 - settings-only entry, imported nowhere; Phase 1 deletes "
                      "the entry rather than declaring the package",
}

# DATABASES[...]['ENGINE'] backend suffix -> distributions that can serve it.
# Django's postgres backend accepts psycopg (>= 3.1.12) or psycopg2 (>= 2.9.9).
DB_ENGINE_DRIVERS = {
    "postgresql": ("psycopg", "psycopg2"),
    "postgresql_psycopg2": ("psycopg", "psycopg2"),  # removed alias, still driver-bound (B1)
    "sqlite3": (),  # stdlib
    "dummy": (),
}


def _settings_files() -> list[Path]:
    """The settings module: a single `backend/settings.py`, or the `backend/settings/`
    package that Phase 1 splits it into (prompts/02-phase-1-settings.md §3).

    A `backend/settings/` directory holding no .py sources is debris (this checkout
    had one containing only a stale `__pycache__/` from an interrupted Phase 1 run),
    so the flat `settings.py` is still the module Django loads."""
    package = REPO / "backend" / "settings"
    if package.is_dir():
        files = sorted(package.glob("*.py"))
        if files:
            return files
    return [REPO / "backend" / "settings.py"]


def _first_party_trees() -> list[tuple[Path, ast.Module]]:
    out = []
    for app in sorted(FIRST_PARTY):
        for path in sorted((REPO / app).rglob("*.py")):
            if set(path.relative_to(REPO).parts) & EXCLUDE_DIRS:
                continue
            out.append((path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))))
    return out


def _settings_string_roots(setting_names: set[str]) -> dict[str, set[str]]:
    """root -> {"file:line"} for every dotted path in the named list-valued settings."""
    found: dict[str, set[str]] = {}

    def collect(elements, where):
        for elt in elements:
            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                root = elt.value.split(".")[0]
                if root:
                    found.setdefault(root, set()).add(where)

    for path in _settings_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Assign, ast.AugAssign)):
                continue
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = {t.id for t in targets if isinstance(t, ast.Name)}
            if not (names & setting_names) or node.value is None:
                continue
            where = f"{path.relative_to(REPO)}:{node.lineno}"
            value = node.value
            if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add):
                for part in (value.left, value.right):
                    if isinstance(part, ast.List):
                        collect(part.elts, where)
            elif isinstance(value, ast.List):
                collect(value.elts, where)
    return found


def test_every_installed_app_and_middleware_is_declared():
    """INSTALLED_APPS / MIDDLEWARE are dotted-path strings, so the §3.1 import scan
    cannot see them. Every non-Django, non-first-party root must be declared."""
    declared = _declared_distributions()
    stdlib = set(sys.stdlib_module_names)
    undeclared = []
    for root, where in sorted(_settings_string_roots({"INSTALLED_APPS", "MIDDLEWARE"}).items()):
        if root in DJANGO_OWNED_ROOTS or root in FIRST_PARTY or root in stdlib:
            continue
        if root in INTENTIONALLY_UNDECLARED_APP_ROOTS:
            continue
        distribution = _normalise(IMPORT_TO_DISTRIBUTION.get(root, root))
        if distribution not in declared:
            undeclared.append(f"{root} -> {distribution} (settings {', '.join(sorted(where))})")
    assert not undeclared, (
        "INSTALLED_APPS/MIDDLEWARE roots not declared in requirements.txt:\n  "
        + "\n  ".join(undeclared)
    )


def _engine_literal(value):
    """The engine string behind `ENGINE: "..."` or `ENGINE: env("AZURA_DB_ENGINE", "...")`.

    Phase 1 moved the engine behind the env helper (backend/settings/base.py:171). What a
    deployment needs is still decided by the tracked *default*, so that is what resolves
    here; an env var name is never dotted, which is what distinguishes the two arguments.
    """
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    if isinstance(value, ast.Call):
        args = [a.value for a in value.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        if len(args) >= 2 and "." in args[-1]:
            return args[-1]
    return None


def test_database_engine_driver_is_declared():
    """The DB-API driver is demanded by settings and never imported by app code."""
    declared = _declared_distributions()
    engines: dict[str, set[str]] = {}
    for path in _settings_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            for key, value in zip(node.keys, node.values, strict=False):
                if isinstance(key, ast.Constant) and key.value == "ENGINE":
                    engine = _engine_literal(value)
                    if engine:
                        engines.setdefault(engine, set()).add(f"{path.relative_to(REPO)}:{value.lineno}")
    assert engines, "no DATABASES ENGINE found in the settings module - did it move?"
    problems = []
    for engine, where in sorted(engines.items()):
        drivers = DB_ENGINE_DRIVERS.get(engine.rsplit(".", 1)[-1])
        if drivers is None:
            problems.append(
                f"unknown ENGINE {engine!r} ({', '.join(sorted(where))}) "
                f"- extend DB_ENGINE_DRIVERS"
            )
        elif drivers and not (set(drivers) & declared):
            problems.append(
                f"ENGINE {engine!r} needs one of {list(drivers)}; none is declared "
                f"({', '.join(sorted(where))})"
            )
    assert not problems, "database driver not declared:\n  " + "\n  ".join(problems)


def test_imagefield_use_declares_pillow():
    """`models.ImageField` needs Pillow at runtime (Django's forms.ImageField
    does `from PIL import Image`, and DRF defers image validation to it) even though
    v1.34 imports PIL nowhere. Guard added after the Phase 0 audit found the omission.
    Since prompts/07 §1 `shared/utils.py` does import it directly, to read image
    magic bytes for `files/profile_pictures/<str:path>` — which is why the mapping
    table above carries `"PIL": "Pillow"`."""
    uses = []
    for path, tree in _first_party_trees():
        for node in ast.walk(tree):
            if (isinstance(node, ast.Attribute) and node.attr == "ImageField") or (
                isinstance(node, ast.Name) and node.id == "ImageField"
            ):
                uses.append(f"{path.relative_to(REPO)}:{node.lineno}")
    if not uses:
        return  # no ImageField anywhere -> nothing to declare
    assert "pillow" in _declared_distributions(), (
        "models.ImageField used at " + ", ".join(sorted(uses))
        + " requires Pillow, which is not declared in requirements.txt"
    )
