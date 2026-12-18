"""Phase 1 guards (prompts/02-phase-1-settings.md).

Two kinds of test live here:

* static AST/text checks over `backend/settings/` and the four app packages - they need
  no Django and no database;
* subprocess probes that load the real settings object (`DJANGO_SETTINGS_MODULE` +
  `django.setup()`). They are database-blind: nothing here opens a connection, and the
  one probe that could (the import-I/O tripwire) patches the driver so that any attempt
  is fatal instead of leaving the machine.

`settings_local.py` is machine-specific and untracked, so anything that depends on it is
skipped when it is absent rather than failing on a fresh clone.
"""

import ast
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PKG = REPO / "backend" / "settings"
SETTINGS_MODULES = ["__init__.py", "base.py", "dev.py", "prod.py", "test.py"]
APPS = ["shared", "resources", "runsheets", "scheduling"]

# The values that were hard-coded in the flat backend/settings.py up to v1.34. They are
# disclosed (git history + the prompt library), so they must never reappear in a tracked
# source file. See prompts/00-CONTEXT.md S1/S3/S11.
#
# Kept base64-encoded on purpose. A guard that carries the plaintext of what it hunts for
# would add a fresh tracked copy of all five secrets to the very commit whose job is to
# remove them - and this is the one file the scan cannot simply exclude, because it is the
# file most likely to acquire a literal on the next edit. The encoding is not protection
# (prompts/00-CONTEXT.md S11 still names the backup key in the open); it keeps a plaintext
# grep of the tree clean, which is what a reviewer actually runs.
_LEGACY_SECRETS_B64 = {
    "SECRET_KEY": "ZGphbmdvLWluc2VjdXJlLTBeMWwkMnB4QCNod2ktbS1kNnBsMGZ2LWUlM2ttaDItcitkNm5tbDgyN2YmMmEybWwr",
    "COOKIE_VALUE": "N1pOSkpQQ0p4eFA2MXVI",
    "COOKIE_VALUE_STAFF": "YmszUlRGNjE3ZEJxMnB6",
    "COOKIE_VALUE_ADMIN": "RTJIaHA0c0tWaUVRS0w0",
    "BACKUP_ENCRYPTION_KEY": "NjcwMDE5MDYyMjE1NDQw",
}
LEGACY_SECRETS = [base64.b64decode(v).decode("ascii") for v in _LEGACY_SECRETS_B64.values()]
# Named, because the carry-across guard below compares against it instead of repeating
# the digits - see the operator note in prompts/02 §8 before ever changing it.
LEGACY_BACKUP_ENCRYPTION_KEY = int(base64.b64decode(_LEGACY_SECRETS_B64["BACKUP_ENCRYPTION_KEY"]).decode("ascii"))

# The prompt library quotes the legacy values on purpose - it is the record of what was
# moved and what must be carried across. A guard that fails by design only teaches people
# to delete guards, so prompts/ is excluded; redaction / history rewriting is the owner's
# call (prompts/02 §8.1).
SECRET_SCAN_SKIP_DIRS = ("prompts/",)

# django.setup() calls that survive Phase 1. §6 scoped the fix to the three scheduling
# modules; the rest belonged to later prompts. Prompt 06 §2 deleted the three
# `assistant.py` modules (the worker now lives in `shared/backup.py` and bootstraps
# inside `run()`, prompts/02 §6.1), which is why the set below shrank.
# mule.py must keep its own: uwsgi/uwsgi.ini:19 loads it directly
# (`mule = scheduling.mule:run`), bypassing backend/wsgi.py, so nothing else populates
# the app registry in that process. This list may only SHRINK.
PERMITTED_MODULE_LEVEL_SETUP = {
    "scheduling/mule.py",
}

BANNED_INSTALLED_APPS = {
    "multiprocessing",  # B3
    "django_filters",  # B4
    "django.contrib.postgres",  # B5
}

# Every AZURA_* variable base.py / the flavours understand. Kept here so the settings
# modules and settings_local.example.py cannot drift apart.
ENV_VAR_DOC = {
    "AZURA_SECRET_KEY",
    "AZURA_COOKIE_VALUE",
    "AZURA_COOKIE_VALUE_STAFF",
    "AZURA_COOKIE_VALUE_ADMIN",
    "AZURA_BACKUP_ENCRYPTION_KEY",
    "AZURA_NODE_ID",
    "AZURA_DELAY_SEED",
    "AZURA_DB_ENGINE",
    "AZURA_DB_NAME",
    "AZURA_DB_USER",
    "AZURA_DB_PASSWORD",
    "AZURA_DB_HOST",
    "AZURA_DB_PORT",
    "AZURA_CACHE_BACKEND",
    "AZURA_CACHE_LOCATION",
    "AZURA_CACHE_TIMEOUT",
    "AZURA_LOG_LEVEL",
    "AZURA_LOG_LEVEL_FILE",
    "AZURA_LOG_LEVEL_APP",
    "AZURA_LOG_FILE_MAX_BYTES",
    "AZURA_LOG_FILE_BACKUP_COUNT",
    "AZURA_ADMIN_EMAIL",
    "AZURA_DEFAULT_FROM_EMAIL",
    "AZURA_SERVER_EMAIL",
    "AZURA_EMAIL_BACKEND",
    "AZURA_EMAIL_HOST",
    "AZURA_EMAIL_PORT",
    "AZURA_EMAIL_HOST_USER",
    "AZURA_EMAIL_HOST_PASSWORD",
    "AZURA_EMAIL_USE_TLS",
    "AZURA_EMAIL_USE_SSL",
    "AZURA_EMAIL_TIMEOUT",
    "AZURA_CONTACT_FORM_EMAIL",
    "AZURA_CONTACT_FORM_REPLY",
    "AZURA_DOMAIN",
    "AZURA_RESET",
    "AZURA_HOME",
    "AZURA_ALLOWED_HOSTS",
    "AZURA_CORS_ALLOWED_ORIGINS",
    "AZURA_SECURE_SSL_REDIRECT",
    "AZURA_SECURE_HSTS_SECONDS",
    "AZURA_SECURE_HSTS_INCLUDE_SUBDOMAINS",
    "AZURA_SECURE_HSTS_PRELOAD",
    "AZURA_SECURE_PROXY_SSL_HEADER",
    "AZURA_X_FRAME_OPTIONS",
    "AZURA_TEST_DB_NAME",
    "AZURA_SETTINGS_FLAVOUR",
    # Phase 3b (prompts/05 §3.0 / §3.3 / §3.4 / §3.1): the 2FA handoff token, the
    # attempt budgets, the cookie lifetimes and the reset-token replay policy.
    "AZURA_AUTH_HANDOFF_SALT",
    "AZURA_AUTH_HANDOFF_MAX_AGE",
    "AZURA_AUTH_OTP_MAX_ATTEMPTS",
    "AZURA_AUTH_LOGIN_FAILURE_LIMIT",
    "AZURA_AUTH_ATTEMPT_WINDOW",
    "AZURA_AUTH_LOGIN_COOKIE_MAX_AGE",
    "AZURA_AUTH_AUTO_LOGIN_COOKIE_MAX_AGE",
    "AZURA_AUTH_COOKIE_SECURE",
    "AZURA_AUTH_SINGLE_USE_RESET_TOKEN",
    # Phase 3c (prompts/06 §1.2/§1.3/§1.1/§3.3): the legacy-pickle switch, the key
    # version list that makes rotation possible, the uncompended-size belt and the
    # optional job-state key in the status response.
    "AZURA_BACKUP_ALLOW_LEGACY_PICKLE",
    "AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS",
    "AZURA_BACKUP_MAX_UNCOMPENDED_BYTES",
    "AZURA_BACKUP_STATUS_INCLUDES_STATE",
    # Phase 3d (prompts/07 §1): the byte cap and the Cache-Control lifetime that
    # `files/profile_pictures/<str:path>` obeys.
    "AZURA_PROFILE_PICTURE_MAX_SERVE_BYTES",
    "AZURA_PROFILE_PICTURE_CACHE_MAX_AGE",
    # Phase 3d (prompts/07 §2): the upload caps the picture serializer obeys, and the
    # two request-body ceilings Django used to supply from its own defaults (measured:
    # both were absent from every settings module, so 2 621 440 governed).
    "AZURA_PROFILE_PICTURE_MAX_UPLOAD_BYTES",
    "AZURA_PROFILE_PICTURE_MAX_IMAGE_PIXELS",
    "AZURA_FILE_UPLOAD_MAX_MEMORY_SIZE",
    "AZURA_DATA_UPLOAD_MAX_MEMORY_SIZE",
    # Phase 5 (prompts/14 §3.3): the timezone the utilisation report falls back to when
    # `Globals` cannot resolve one. It used to be a literal repeated in two modules, and
    # a report that could not resolve its zone silently moved to a different one.
    "AZURA_DEFAULT_TIMEZONE",
    # Phase 7 follow-up: the cap on the `SELECT 1` the /healthz probe issues, so a wedged
    # database is reported unhealthy instead of hanging until uwsgi's harakiri. 0 = off.
    "AZURA_HEALTH_CHECK_STATEMENT_TIMEOUT_MS",
    # Phase 6b (prompts/16 §5, defect C23): which qualified resource the scheduler
    # picks when several are available. Default "uuid_sorted" keeps today's
    # np.intersect1d behaviour; "previous_id" is the deterministic alternative
    # that changes production schedules, so it is opt-in until approved.
    "AZURA_SCHEDULER_RESOURCE_ORDER",
}


def _pkg_text(name):
    return (PKG / name).read_text(encoding="utf-8")


def _pkg_tree(name):
    return ast.parse(_pkg_text(name), filename=str(PKG / name))


def _assigned_names(tree):
    """UPPERCASE module-level assignment targets -> their ast nodes."""
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id.isupper():
                    out[target.id] = node
    return out


def _settings_string_list(tree, name):
    """String elements of a module-level list-valued setting (e.g. INSTALLED_APPS)."""
    node = _assigned_names(tree).get(name)
    assert node is not None and isinstance(node.value, ast.List), f"{name} is not a module-level list literal any more"
    return [e.value for e in node.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]


def _pkg_assigned_names():
    """Every name the settings package assigns, anywhere (including inside `if` blocks).

    Used for "this setting must NOT exist" guards. Text matching is useless for that: the
    settings modules *explain* in comments why USE_L10N / CORS_ORIGIN_WHITELIST /
    CSRF_COOKIE_HTTPONLY are absent, and a text guard would fail on its own documentation.
    """
    names = set()
    for module in SETTINGS_MODULES:
        for node in ast.walk(_pkg_tree(module)):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name):
                        names.add(target.id)
                    elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
                        names.add(target.value.id)
    return names


def _run_python(code, env=None, timeout=180):
    """Run `code` in a fresh interpreter against backend.settings, from the repo root.

    AZURA_* variables already in the caller's environment are stripped, so a test can
    never be influenced - or falsely satisfied - by whatever the operator exported.
    """
    full_env = os.environ.copy()
    for key in [k for k in full_env if k.startswith("AZURA_")]:
        del full_env[key]
    full_env["DJANGO_SETTINGS_MODULE"] = "backend.settings"
    full_env["AZURA_REPO_ROOT"] = str(REPO)
    full_env.update(env or {})
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO),
        env=full_env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


_RESOLVE_CODE = """
import json, os, sys
sys.path.insert(0, os.environ["AZURA_REPO_ROOT"])
import django
django.setup()
from django.conf import settings as s
out = {
    "FLAVOUR": getattr(s, "FLAVOUR", None),
    "DEBUG": s.DEBUG,
    "ENGINE": s.DATABASES["default"]["ENGINE"],
    "HOST": s.DATABASES["default"]["HOST"],
    "NAME": s.DATABASES["default"]["NAME"],
    "PORT": s.DATABASES["default"]["PORT"],
    "PASSWORD_SET": bool(s.DATABASES["default"]["PASSWORD"]),
    "ALLOWED_HOSTS": s.ALLOWED_HOSTS,
    "INSTALLED_APPS": list(s.INSTALLED_APPS),
    "CORS_ALLOWED_ORIGINS": list(getattr(s, "CORS_ALLOWED_ORIGINS", [])),
    "CORS_ALLOW_CREDENTIALS": s.CORS_ALLOW_CREDENTIALS,
    "AUTH_USER_MODEL": s.AUTH_USER_MODEL,
    "DEFAULT_AUTO_FIELD": s.DEFAULT_AUTO_FIELD,
    "USE_TZ": s.USE_TZ,
    "TIME_ZONE": s.TIME_ZONE,
    "MEDIA_URL": s.MEDIA_URL,
    "MEDIA_ROOT": str(s.MEDIA_ROOT),
    "BASE_DIR": str(s.BASE_DIR),
    "STATIC_URL": s.STATIC_URL,
    "STATIC_ROOT": str(s.STATIC_ROOT),
    "HAS_USE_L10N": hasattr(s, "USE_L10N"),
    "HAS_REST_FRAMEWORK": hasattr(s, "REST_FRAMEWORK"),
    "EMAIL_BACKEND": s.EMAIL_BACKEND,
    "DEFAULT_FROM_EMAIL": s.DEFAULT_FROM_EMAIL,
    "NODE_ID": s.NODE_ID,
    "DELAY_SEED": s.DELAY_SEED,
    "BACKUP_KEY_TYPE": type(s.BACKUP_ENCRYPTION_KEY).__name__,
    "SECRET_KEY_SET": bool(s.SECRET_KEY),
    "COOKIES": [s.HTTP_ONLY_COOKIE, s.AUTO_LOGIN_COOKIE, s.COOKIE],
    "TEMPLATES_DIRS": s.TEMPLATES[0]["DIRS"],
    "TEMPLATES_APP_DIRS": s.TEMPLATES[0]["APP_DIRS"],
    "CACHE_BACKEND": s.CACHES["default"]["BACKEND"],
    "CACHE_LOCATION": s.CACHES["default"].get("LOCATION", ""),
    "LOG_HANDLERS": sorted(s.LOGGING["handlers"]),
    "ROOT_LEVEL": s.LOGGING["root"]["level"],
    "DJANGO_REQUEST_LEVEL": s.LOGGING["loggers"].get("django.request", {}).get("level"),
    "HAS_AZURA_LOGGER": "azura" in s.LOGGING["loggers"],
    "SECURE_KEYS": sorted(k for k in vars(s._wrapped) if k.startswith("SECURE_")),
    "SECURE_SSL_REDIRECT": getattr(s, "SECURE_SSL_REDIRECT", None),
    "SESSION_COOKIE_SECURE": getattr(s, "SESSION_COOKIE_SECURE", None),
    "CSRF_COOKIE_SECURE": getattr(s, "CSRF_COOKIE_SECURE", None),
    "SECURE_HSTS_SECONDS": getattr(s, "SECURE_HSTS_SECONDS", None),
    "SECURE_HSTS_INCLUDE_SUBDOMAINS": getattr(s, "SECURE_HSTS_INCLUDE_SUBDOMAINS", None),
    "SECURE_HSTS_PRELOAD": getattr(s, "SECURE_HSTS_PRELOAD", None),
    "SECURE_PROXY_SSL_HEADER": repr(getattr(s, "SECURE_PROXY_SSL_HEADER", "MISSING")),
    "X_FRAME_OPTIONS": getattr(s, "X_FRAME_OPTIONS", None),
}
print("@@JSON@@" + json.dumps(out))
"""


def _resolved(flavour=None, env=None):
    """The real settings object, loaded in a subprocess, as a plain dict."""
    merged = dict(env or {})
    if flavour:
        merged["AZURA_SETTINGS_FLAVOUR"] = flavour
    proc = _run_python(_RESOLVE_CODE, env=merged)
    assert proc.returncode == 0, f"loading settings (flavour={flavour}) failed:\n{proc.stderr}"
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("@@JSON@@")]
    assert lines, f"probe printed no JSON:\n{proc.stdout}\n{proc.stderr}"
    return json.loads(lines[-1][len("@@JSON@@") :])


def _prod_env():
    """Minimal env satisfying prod.py's fail-fast guards. Database-blind."""
    return {
        "AZURA_ALLOWED_HOSTS": "azura.example.com",
        "AZURA_SECRET_KEY": "prod-probe-key-" + "x" * 50,
        "AZURA_BACKUP_ENCRYPTION_KEY": "1",
    }


# ----------------------------------------------------------------------------------
# The split itself (§4)
# ----------------------------------------------------------------------------------


def test_flat_settings_module_replaced_by_package():
    assert not (REPO / "backend" / "settings.py").exists(), (
        "backend/settings.py is back: a module and the backend/settings/ package cannot "
        "coexist, and the package __init__.py is the settings entry point"
    )
    for name in SETTINGS_MODULES:
        assert (PKG / name).is_file(), f"backend/settings/{name} missing"


def _settings_module_literal(rel):
    """The literal passed to `os.environ.setdefault('DJANGO_SETTINGS_MODULE', ...)` in `rel`.

    Matched on the AST rather than by substring. The earlier form of this test pinned the
    exact source text including its single quotes, so `ruff format` - which normalises
    quotes to double - broke it without changing anything semantic (Phase 7, prompts/19
    §2). Parsing is also the stronger claim: it proves the value is a literal argument to
    that exact call, not merely that the characters appear somewhere in the file.
    """
    tree = ast.parse((REPO / rel).read_text(encoding="utf-8"), filename=rel)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr != "setdefault" or len(node.args) != 2:
            continue
        key = node.args[0]
        value = node.args[1]
        if (
            isinstance(key, ast.Constant)
            and key.value == "DJANGO_SETTINGS_MODULE"
            and isinstance(value, ast.Constant)
            and isinstance(value.value, str)
        ):
            return value.value
    return None


def test_django_settings_module_path_needs_no_change():
    """§4.3 - the dotted path backend.settings must keep resolving where it is written.

    The pyproject entry moved to `backend.settings.test` in Phase 2 (prompts/03 §8):
    pytest-django imports the settings module before conftest can select a flavour, so
    pytest is pinned to the test flavour directly. The three runtime entry points below
    are the ones prompt 02 §4.3 was about, and they still spell `backend.settings`.
    """
    for rel in ("manage.py", "backend/wsgi.py", "backend/asgi.py"):
        assert _settings_module_literal(rel) == "backend.settings", (
            f"{rel} no longer pins the backend.settings dotted path"
        )
    pytest_ini = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    assert 'DJANGO_SETTINGS_MODULE = "backend.settings.test"' in pytest_ini, (
        "pyproject.toml must run pytest on the test settings module (prompts/03 §8)"
    )


def test_flavour_shim_picks_the_right_module():
    assert _resolved()["FLAVOUR"] == "dev", "default flavour must be dev"
    assert _resolved(flavour="prod", env=_prod_env())["FLAVOUR"] == "prod"
    assert _resolved(flavour="test")["FLAVOUR"] == "test"
    assert _resolved(flavour="anything-else")["FLAVOUR"] == "dev", "unknown flavour -> dev"


def test_python_floor_guard_refuses_old_interpreters():
    """Prompt 24 (H4): the shim refuses interpreters below PYTHON_FLOOR at import time.

    The guard is the runtime half of the floor declaration; the other halves are
    `[tool.ruff] target-version = "py313"` and docs/deployment.md §2. `backend.settings`
    is imported by every entry point (manage.py / wsgi.py / asgi.py resolve it, and
    pytest imports it as the parent package of backend.settings.test), so a too-old
    server fails with one readable ImproperlyConfigured instead of a SyntaxError three
    frames deep in a dependency. The version is a parameter so this test can exercise
    the refusal without downgrading the host interpreter; the module-level call is
    pinned by the AST test below.
    """
    from backend.settings import PYTHON_FLOOR, _ensure_python_floor
    from django.core.exceptions import ImproperlyConfigured

    assert PYTHON_FLOOR == (3, 13), (
        "the floor moved - update docs/deployment.md §2, pyproject.toml and the CI step with it"
    )

    for old in ((3, 12, 9), (3, 10, 14), (2, 7, 18)):
        with pytest.raises(ImproperlyConfigured, match=r"Python >= 3\.13"):
            _ensure_python_floor(old)

    _ensure_python_floor((3, 13, 0))  # at the floor: silent
    _ensure_python_floor((3, 14, 4))  # the host: silent


def test_python_floor_guard_is_called_at_import_time():
    """Prompt 24 (H4): the shim must *call* the guard at module level, not merely define it.

    The functional test above proves the refusal; this proves the wiring - without the
    module-level call the guard is decoration.
    """
    tree = _pkg_tree("__init__.py")
    calls = [
        node
        for node in tree.body
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "_ensure_python_floor"
    ]
    assert calls, "backend/settings/__init__.py defines _ensure_python_floor but never calls it at module level"


def test_base_dir_still_points_at_the_repo_root():
    """base.py sits one directory deeper than the old flat settings.py, so the extra
    .parent is load-bearing - drop it and MEDIA_ROOT / LOGS_DIR / STATIC_ROOT all move."""
    values = _resolved()
    assert Path(values["BASE_DIR"]) == REPO, values["BASE_DIR"]
    assert Path(values["MEDIA_ROOT"]) == REPO / "files"
    assert Path(values["STATIC_ROOT"]) == REPO / "staticfiles"


# ----------------------------------------------------------------------------------
# The blockers (§2)
# ----------------------------------------------------------------------------------


def test_b1_database_engine_is_the_documented_postgresql_alias():
    """B1: base.py must name django.db.backends.postgresql.

    Measured on the pinned Django 6.1.4: the legacy alias STILL resolves - load_backend()
    rewrites it at django/db/utils.py:112 ("This backend was renamed in Django 1.9"), and
    `load_backend('django.db.backends.postgresql_psycopg2')` returns the postgresql base
    module. So the ledger's "alias removed in Django 6.0" is wrong and the old value never
    actually broke the app; this pin is correctness against the documented name, and it is
    what lets AZURA_DB_ENGINE be trusted by the dependency guard.
    """
    engines = set()
    for name in SETTINGS_MODULES:
        tree = _pkg_tree(name)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and node.value.startswith("django.db.backends.")
            ):
                engines.add(node.value)
    assert "django.db.backends.postgresql" in engines, engines
    assert "django.db.backends.postgresql_psycopg2" not in engines, engines
    assert _resolved()["ENGINE"] == "django.db.backends.postgresql"


def test_b2_use_l10n_is_gone():
    """B2: USE_L10N has been inert since Django 4.0 (it stopped being read, and the
    compat alias is gone in 5.x) - removing it changes nothing, but it must not return."""
    assert "USE_L10N" not in _pkg_assigned_names(), "USE_L10N is assigned again in the settings package"
    assert not _resolved()["HAS_USE_L10N"]


def test_b3_b4_b5_absent_from_installed_apps():
    apps = _settings_string_list(_pkg_tree("base.py"), "INSTALLED_APPS")
    for banned in BANNED_INSTALLED_APPS:
        assert banned not in apps, f"{banned} is back in INSTALLED_APPS"
    resolved = _resolved()["INSTALLED_APPS"]
    for banned in BANNED_INSTALLED_APPS:
        assert not any(banned in a for a in resolved), f"{banned} reached settings.INSTALLED_APPS"
    # ... and the app that must survive, survives.
    assert "corsheaders" in apps and "rest_framework" in apps
    assert {"shared", "runsheets", "resources", "scheduling"} <= set(apps)


def test_b6_cors_uses_the_modern_name_and_keeps_credentials():
    """B6: django-cors-headers 4.9 still honours CORS_ORIGIN_WHITELIST as a silent
    fallback (corsheaders/conf.py), so the stale name never raised - it just looked like
    a policy that was being applied. Rename to CORS_ALLOWED_ORIGINS, keep credentials."""
    names = _pkg_assigned_names()
    assert "CORS_ORIGIN_WHITELIST" not in names, "the pre-4.0 CORS name is assigned again"
    assert "CORS_ALLOWED_ORIGINS" in names
    dev = _resolved(flavour="dev")
    prod = _resolved(flavour="prod", env=_prod_env())
    assert dev["CORS_ALLOW_CREDENTIALS"] is True, "cookie auth depends on this"
    assert prod["CORS_ALLOW_CREDENTIALS"] is True
    # dev keeps the two origins the old file had; prod must not inherit them.
    assert dev["CORS_ALLOWED_ORIGINS"] == ["http://localhost:4200", "http://127.0.0.1:4200"]
    assert prod["CORS_ALLOWED_ORIGINS"] == [], "dev origins leaked into the prod flavour"


# ----------------------------------------------------------------------------------
# Secrets (§4.1) and the local override (§4.2, §4.4)
# ----------------------------------------------------------------------------------

# Settings that must not carry a value in tracked code (S1, S3, S11).
SECRET_SETTINGS = [
    "SECRET_KEY",
    "COOKIE_VALUE",
    "COOKIE_VALUE_STAFF",
    "COOKIE_VALUE_ADMIN",
    "BACKUP_ENCRYPTION_KEY",
    "EMAIL_HOST_PASSWORD",
]


def _unwrap_env_call(node):
    """Return the env(...) call behind `env(...)` / `int(env(...))`, or None."""
    current = node.value
    while isinstance(current, ast.Call) and not (isinstance(current.func, ast.Name) and current.func.id == "env"):
        if not current.args:
            return None
        current = current.args[0]
    if isinstance(current, ast.Call) and isinstance(current.func, ast.Name) and current.func.id == "env":
        return current
    return None


def test_every_secret_is_read_through_the_env_helper():
    """§4.1: one helper for every secret, and the tracked default must be empty."""
    assigned = _assigned_names(_pkg_tree("base.py"))
    for name in SECRET_SETTINGS:
        node = assigned.get(name)
        assert node is not None, f"{name} is no longer assigned in base.py"
        call = _unwrap_env_call(node)
        assert call is not None, f"{name} is not read through env(): {ast.unparse(node)}"
        default = call.args[1] if len(call.args) > 1 else None
        if default is not None:
            assert isinstance(default, ast.Constant) and default.value in ("", 0), (
                f"{name} has a non-empty tracked default: {ast.unparse(default)}"
            )


def _tracked_text_files():
    proc = subprocess.run(["git", "ls-files", "-z"], cwd=str(REPO), capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:  # not a git checkout we can enumerate - fall back to nothing
        return []
    files = [f for f in proc.stdout.split("\0") if f]
    suffixes = {".py", ".toml", ".ini", ".cfg", ".txt", ".json", ".sh"}
    return [REPO / f for f in files if not f.startswith(SECRET_SCAN_SKIP_DIRS) and Path(f).suffix.lower() in suffixes]


def test_legacy_secret_literals_are_not_in_tracked_source():
    """The v1.34 values are disclosed, so they must not survive in any tracked source file.

    prompts/ is excluded on purpose (it is the record of what was moved); see
    prompts/02 §8.1 - redaction and history rewriting are the repo owner's call.
    """
    tracked = _tracked_text_files()
    assert tracked, "could not enumerate tracked files - guard would be vacuous"
    hits = []
    for path in tracked:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:  # pragma: no cover
            continue
        for secret in LEGACY_SECRETS:
            if secret in text:
                hits.append(f"{path.relative_to(REPO)} contains {secret[:6]}...")
    assert not hits, "legacy secret literal(s) in tracked files:\n  " + "\n  ".join(hits)


def _local_import_try(tree):
    """The guarded `try: from backend.settings_local import * / except ImportError: pass`."""
    for node in tree.body:
        if isinstance(node, ast.Try) and any(
            isinstance(stmt, ast.ImportFrom)
            and stmt.module == "backend.settings_local"
            and any(alias.name == "*" for alias in stmt.names)
            for stmt in node.body
        ):
            caught = [
                handler.type
                for handler in node.handlers
                if isinstance(handler.type, ast.Name) and handler.type.id in {"ImportError", "ModuleNotFoundError"}
            ]
            assert caught, f"{node.lineno}: the settings_local import is not guarded on ImportError"
            return node
    return None


def test_settings_local_is_imported_last_and_guarded():
    """§4.2: base.py imports the local override at the end, wrapped in try/except ImportError."""
    for name in ["base.py", "dev.py", "prod.py", "test.py"]:
        tree = _pkg_tree(name)
        node = _local_import_try(tree)
        assert node is not None, f"{name} does not import backend.settings_local"
        assert tree.body[-1] is node, f"{name}: the settings_local import must be the last statement"


def test_settings_local_path_matches_gitignore():
    """§4.2/§4.4: the file must live where the pre-existing .gitignore pattern says."""
    proc = subprocess.run(
        ["git", "check-ignore", "-v", "backend/settings_local.py"],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, f"backend/settings_local.py is NOT ignored: {proc.stdout} {proc.stderr}"
    assert "backend/backend/settings_local.py" in proc.stdout, proc.stdout


def test_backup_encryption_key_is_never_rotated_by_accident():
    """The archive key is carried across verbatim (prompts/02 §3, §8): a fresh clone has no
    settings_local.py, so this only pins the value on machines that have one."""
    local = REPO / "backend" / "settings_local.py"
    if not local.is_file():
        return
    tree = ast.parse(local.read_text(encoding="utf-8"), filename=str(local))
    node = _assigned_names(tree).get("BACKUP_ENCRYPTION_KEY")
    assert node is not None, "settings_local.py must carry BACKUP_ENCRYPTION_KEY"
    assert isinstance(node.value, ast.Constant) and node.value.value == LEGACY_BACKUP_ENCRYPTION_KEY, (
        "BACKUP_ENCRYPTION_KEY changed - every existing archive under backend/files/backups/ "
        "is now unreadable. See the operator note in prompts/02 §8."
    )


# ----------------------------------------------------------------------------------
# Behaviour that §4 says is NOT tidiness (§3)
# ----------------------------------------------------------------------------------


def test_frozen_identity_settings_survived_the_split():
    values = _resolved()
    assert values["AUTH_USER_MODEL"] == "shared.User"
    assert values["DEFAULT_AUTO_FIELD"] == "django.db.models.BigAutoField"
    assert values["USE_TZ"] is True
    assert values["TIME_ZONE"] == "UTC"
    # Cookie NAMES are wire protocol the Angular client hard-codes - values are not.
    assert values["COOKIES"] == [
        "http-only-insecure",
        "http-only-insecure-auto-login",
        "cookie-Zqj5YCJlIUxyKfq",
    ]
    # shared/backup.py calls .to_bytes(32, 'big') on it: an env string would break it.
    assert values["BACKUP_KEY_TYPE"] == "int"


def test_media_url_relative_and_template_lookup_untouched():
    """MEDIA_URL keeps the source form the flat file had: 'files/', no leading slash.

    Measured: Django 6.1 rewrites the value on *read* (conf/__init__.py:140-141 ->
    Settings._add_script_prefix), so settings.MEDIA_URL is '/files/' here - and it was
    '/files/' for the old flat file too. Effective behaviour is unchanged; the source
    literal is what §3 pins.
    """
    node = _assigned_names(_pkg_tree("base.py")).get("MEDIA_URL")
    assert node is not None and isinstance(node.value, ast.Constant), "MEDIA_URL is not a literal"
    assert node.value.value == "files/", f"MEDIA_URL source form changed: {ast.unparse(node)}"
    values = _resolved()
    assert values["MEDIA_URL"] in {"files/", "/files/"}, values["MEDIA_URL"]
    assert values["TEMPLATES_DIRS"] == [] and values["TEMPLATES_APP_DIRS"] is True, (
        "shared/html/*.html resolves through the app-dirs loader; a DIRS entry changes "
        "template resolution (00-CONTEXT Q8)"
    )


def test_no_rest_framework_dict_anywhere():
    """§3: DRF defaults (AllowAny) apply today and the views gate themselves. A global
    DEFAULT_PERMISSION_CLASSES / DEFAULT_AUTHENTICATION_CLASSES would silently change the
    contract of every endpoint."""
    names = _pkg_assigned_names()
    for banned in ("REST_FRAMEWORK",):
        assert banned not in names, f"{banned} is configured again - see the docstring"
    assert not _resolved()["HAS_REST_FRAMEWORK"]


def test_csrf_cookie_httponly_is_not_touched():
    """Flipping it changes how a client reads the CSRF token - behaviour, not tidiness."""
    assert "CSRF_COOKIE_HTTPONLY" not in _pkg_assigned_names()
    assert "SESSION_COOKIE_HTTPONLY" not in _pkg_assigned_names()


# ----------------------------------------------------------------------------------
# What §5 adds
# ----------------------------------------------------------------------------------


def test_static_root_now_exists():
    values = _resolved()
    assert values["STATIC_URL"] == "/static/"
    assert values["STATIC_ROOT"].endswith("staticfiles")


def test_logging_has_console_rotating_file_and_the_azura_logger():
    values = _resolved()
    assert "console" in values["LOG_HANDLERS"], values["LOG_HANDLERS"]
    assert "rotating_file" in values["LOG_HANDLERS"], values["LOG_HANDLERS"]
    assert values["ROOT_LEVEL"] == "INFO"
    assert values["DJANGO_REQUEST_LEVEL"] == "ERROR"
    assert values["HAS_AZURA_LOGGER"], "the azura logger is the target for the print() migration"


def test_caches_default_to_locmem():
    assert "locmem" in _resolved()["CACHE_BACKEND"].lower()


# ----------------------------------------------------------------------------------
# prompts/22 (finding H1): the production cache must be shared, not per-worker
# ----------------------------------------------------------------------------------


def test_h1_prod_flavour_uses_a_shared_cache_backend():
    """§4.1: `prod` resolves to DatabaseCache with a non-empty LOCATION; dev/test keep LocMemCache.

    uwsgi/uwsgi.ini:12 runs four workers and the cache carries cross-process auth
    state (the 2FA handoff marker, the OTP attempt cap, the single-use reset marker),
    so a per-process LocMemCache quarters those controls in production. Asserted on
    the BACKEND string, not on an import (prompts/22 §4.1).
    """
    prod = _resolved(flavour="prod", env=_prod_env())
    assert prod["CACHE_BACKEND"] == "django.core.cache.backends.db.DatabaseCache", prod["CACHE_BACKEND"]
    assert prod["CACHE_LOCATION"], "DatabaseCache's LOCATION is its table name; it must not be empty"
    assert _resolved(flavour="dev")["CACHE_BACKEND"] == "django.core.cache.backends.locmem.LocMemCache"
    assert _resolved(flavour="test")["CACHE_BACKEND"] == "django.core.cache.backends.locmem.LocMemCache"


def test_h1_cache_backend_stays_env_overridable():
    """§4.2: with AZURA_CACHE_BACKEND present in the env, prod honours it.

    This is what proves an operator who runs Redis can move without a code change.
    """
    env = dict(_prod_env())
    env["AZURA_CACHE_BACKEND"] = "django.core.cache.backends.redis.RedisCache"
    assert _resolved(flavour="prod", env=env)["CACHE_BACKEND"] == "django.core.cache.backends.redis.RedisCache"


# ----------------------------------------------------------------------------------
# prompts/22 §3: the cache-table check (backend/checks.py)
#
# Not a subprocess probe and not an AST check: a direct unit test of the registered
# check function. It is still database-blind - the introspection call is monkeypatched
# and the LocMemCache path returns before any connection is opened, so this file's
# "nothing here opens a connection" guarantee holds.
# ----------------------------------------------------------------------------------


def test_cache_table_check_is_silent_for_locmem_and_needs_no_database():
    """The dev/test default must make the check return before touching the database.

    A connection attempt on the LocMemCache path would break the DB-cheap property
    prompt 02 §6.2 established for `manage.py check`.
    """
    from django.test import override_settings

    from backend.checks import check_cache_table_exists

    caches = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "azura-test"}}
    with override_settings(CACHES=caches):
        assert check_cache_table_exists() == []


def test_cache_table_check_fires_only_when_the_database_table_is_absent(monkeypatch):
    """§3: complain only when the backend is DatabaseCache AND the table is absent."""
    from django.db import connections
    from django.test import override_settings

    from backend.checks import CHECK_ID, check_cache_table_exists

    caches = {"default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "azura_cache"}}
    wrapper = connections["default"]  # lazy: no connection is opened by the subscript
    with override_settings(CACHES=caches):
        # Table absent -> exactly one Error whose HINT names the fix.
        monkeypatch.setattr(wrapper.introspection, "table_names", lambda: ["shared_user"])
        problems = check_cache_table_exists()
        assert len(problems) == 1, problems
        assert problems[0].id == CHECK_ID
        assert "createcachetable" in problems[0].hint
        # Table present -> silent.
        monkeypatch.setattr(wrapper.introspection, "table_names", lambda: ["shared_user", "azura_cache"])
        assert check_cache_table_exists() == []


def test_email_backend_per_flavour():
    assert "console" in _resolved(flavour="dev")["EMAIL_BACKEND"]
    assert "smtp" in _resolved(flavour="prod", env=_prod_env())["EMAIL_BACKEND"]
    assert "locmem" in _resolved(flavour="test")["EMAIL_BACKEND"]


def test_default_from_email_derives_from_admin_email():
    marker = "ops-phase1@example.com"
    assert _resolved(env={"AZURA_ADMIN_EMAIL": marker})["DEFAULT_FROM_EMAIL"] == marker


def test_allowed_hosts_per_flavour():
    assert _resolved(flavour="dev")["ALLOWED_HOSTS"] == ["*"]
    prod = _resolved(flavour="prod", env={**_prod_env(), "AZURA_ALLOWED_HOSTS": "a.example.com, b.example.com"})
    assert prod["ALLOWED_HOSTS"] == ["a.example.com", "b.example.com"]


def test_prod_security_block():
    prod = _resolved(flavour="prod", env=_prod_env())
    assert prod["DEBUG"] is False
    # Asserted by value, not by key presence: a name can be set to nothing, a value cannot.
    assert prod["SECURE_SSL_REDIRECT"] is True
    assert prod["SESSION_COOKIE_SECURE"] is True, "session cookies over plain HTTP leak"
    assert prod["CSRF_COOKIE_SECURE"] is True
    assert prod["SECURE_HSTS_SECONDS"] == 31536000, "a full year"
    assert prod["SECURE_HSTS_INCLUDE_SUBDOMAINS"] is True
    # Preload submission is a hard-to-undo commitment for every subdomain: stays off (W021).
    assert prod["SECURE_HSTS_PRELOAD"] is False
    assert prod["X_FRAME_OPTIONS"] == "DENY"
    # ... and none of it leaks into dev, where it would break http://localhost work.
    dev = _resolved(flavour="dev")
    assert dev["DEBUG"] is True
    assert dev["SESSION_COOKIE_SECURE"] is False
    assert dev["CSRF_COOKIE_SECURE"] is False
    assert dev["SECURE_HSTS_SECONDS"] == 0


def test_secure_proxy_ssl_header_stays_off_unless_asked_for():
    """Off by default. It has to be set explicitly behind a TLS-terminating proxy, and
    setting it when nothing injects the header lets any client spoof https."""
    assert _resolved(flavour="prod", env=_prod_env())["SECURE_PROXY_SSL_HEADER"] == "None"
    with_header = _resolved(
        flavour="prod", env={**_prod_env(), "AZURA_SECURE_PROXY_SSL_HEADER": "X-Forwarded-Proto,https"}
    )
    assert with_header["SECURE_PROXY_SSL_HEADER"] == "('X-Forwarded-Proto', 'https')", with_header


def test_scheduling_knobs_stay_settings_but_come_from_env():
    default = _resolved()
    assert default["NODE_ID"] == "XYZ"
    assert default["DELAY_SEED"] == 0
    from_env = _resolved(env={"AZURA_NODE_ID": "node-7", "AZURA_DELAY_SEED": "42"})
    assert from_env["NODE_ID"] == "node-7"
    assert from_env["DELAY_SEED"] == 42 and isinstance(from_env["DELAY_SEED"], int)


# ----------------------------------------------------------------------------------
# Prod fails fast instead of booting insecure (§4.3)
# ----------------------------------------------------------------------------------

_GUARD_CODE = """
import os, sys, types
sys.path.insert(0, os.environ["AZURA_REPO_ROOT"])
# Neutralise this machine's backend/settings_local.py so what is under test is the guard,
# not a developer's local file: an empty pre-seeded module makes the guarded
# `from backend.settings_local import *` re-export nothing.
sys.modules["backend.settings_local"] = types.ModuleType("backend.settings_local")
os.environ["DJANGO_SETTINGS_MODULE"] = "backend.settings"
os.environ["AZURA_SETTINGS_FLAVOUR"] = "prod"
import django
from django.core.exceptions import ImproperlyConfigured
try:
    django.setup()
except ImproperlyConfigured as exc:
    print("@@GUARD@@" + str(exc))
else:
    from django.conf import settings
    print("@@OK@@" + json_repr(settings.DEBUG) + json_repr(settings.ALLOWED_HOSTS))
"""


def _prod_guard(env):
    """Load the prod flavour with the local override neutralised. Returns (guard, ok)."""
    proc = _run_python(_GUARD_CODE.replace("json_repr", "repr"), env=env)
    assert proc.returncode == 0, f"prod settings crashed instead of raising ImproperlyConfigured:\n{proc.stderr}"
    guard = [ln[len("@@GUARD@@") :] for ln in proc.stdout.splitlines() if ln.startswith("@@GUARD@@")]
    ok = [ln[len("@@OK@@") :] for ln in proc.stdout.splitlines() if ln.startswith("@@OK@@")]
    return (guard[0] if guard else None), (ok[0] if ok else None)


def test_prod_refuses_to_start_without_allowed_hosts():
    guard, ok = _prod_guard({})
    assert guard and "AZURA_ALLOWED_HOSTS" in guard, (guard, ok)


def test_prod_refuses_to_start_without_a_secret_key():
    guard, ok = _prod_guard({"AZURA_ALLOWED_HOSTS": "azura.example.com"})
    assert guard and "AZURA_SECRET_KEY" in guard, (guard, ok)


def test_prod_refuses_to_start_without_the_backup_key():
    guard, ok = _prod_guard({"AZURA_ALLOWED_HOSTS": "a.example.com", "AZURA_SECRET_KEY": "k" * 50})
    assert guard and "AZURA_BACKUP_ENCRYPTION_KEY" in guard, (guard, ok)


def test_prod_boots_once_every_guard_is_satisfied():
    guard, ok = _prod_guard(_prod_env())
    assert guard is None, guard
    assert ok is not None and ok.startswith("False"), f"prod must boot with DEBUG False, got {ok}"


# ----------------------------------------------------------------------------------
# The scheduling landmines (§6) - all pure source-shape guards, none touches the DB.
# ----------------------------------------------------------------------------------

# Directories that hold no importable application code.
SCAN_SKIP = {
    ".git",
    ".venv",
    ".tmp",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "node_modules",
    "staticfiles",
    "files",
    "logs",
    "prompts",
    "html",
    "__pycache__",
}


def _scan_app_modules():
    for path in sorted(REPO.rglob("*.py")):
        rel = path.relative_to(REPO)
        if any(part in SCAN_SKIP for part in rel.parts[:-1]):
            continue
        yield rel.as_posix(), path


def _call_dotted_name(node):
    """'django.setup' for Call(func=Attribute(...)), 'env' for Call(func=Name('env'))."""
    parts = []
    current = node.func
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if isinstance(current, ast.Name):
        parts.append(current.id)
        return ".".join(reversed(parts))
    return None


def _import_time_nodes(tree):
    """Statements that run on import: module level, descending into if/try/for/while/with,
    but never into def/class bodies."""
    out = []

    def walk(body):
        for stmt in body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            out.append(stmt)
            for section in ("body", "orelse", "finalbody"):
                walk(getattr(stmt, section, None) or [])
            for handler in getattr(stmt, "handlers", None) or []:
                walk(handler.body)

    walk(tree.body)
    return out


def _module_level_call_lines(tree, dotted_names):
    return sorted(
        node.lineno
        for stmt in _import_time_nodes(tree)
        for node in ast.walk(stmt)
        if isinstance(node, ast.Call) and _call_dotted_name(node) in dotted_names
    )


def _module_level_orm_lines(tree):
    return sorted(
        node.lineno
        for stmt in _import_time_nodes(tree)
        for node in ast.walk(stmt)
        if isinstance(node, ast.Attribute) and node.attr == "objects"
    )


def _class_method(tree, class_name, method_name):
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == method_name:
                    return item
    return None


def test_module_level_django_setup_is_confined_to_the_documented_modules():
    found, offenders = set(), []
    for rel, path in _scan_app_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        lines = _module_level_call_lines(tree, {"django.setup"})
        if not lines:
            continue
        found.add(rel)
        if rel not in PERMITTED_MODULE_LEVEL_SETUP:
            offenders.append(f"{rel}:{lines[0]}")
    assert not offenders, "django.setup() moved back to import time in: " + ", ".join(offenders)
    assert found == PERMITTED_MODULE_LEVEL_SETUP, (
        f"module-level django.setup() set drifted: unexpected {sorted(found - PERMITTED_MODULE_LEVEL_SETUP)}, "
        f"missing {sorted(PERMITTED_MODULE_LEVEL_SETUP - found)}"
    )
    for rel in ("scheduling/utils.py", "scheduling/services.py", "scheduling/utils_mixin.py"):
        assert rel not in found, f"{rel}: §6 regression - import-time bootstrap is back"


def test_module_level_orm_queries_are_zero_repo_wide():
    """`Globals.objects.get(pk=1)` used to sit at scheduling/views.py:44 and opened a real
    connection during `manage.py check` (prompts/02 §6.2)."""
    offenders = []
    for rel, path in _scan_app_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        lines = _module_level_orm_lines(tree)
        if lines:
            offenders.append(f"{rel}:{lines[0]}")
    assert not offenders, "module-level .objects access: " + ", ".join(offenders)


def test_the_bootstrap_moves_into_the_worker_and_service_run_methods():
    """§6.1: bootstrap per child process, inside run() - spawn- AND forkserver-safe."""
    for rel, class_name in [
        ("scheduling/utils.py", "WorkerProcess"),
        ("scheduling/services.py", "UpdateProcess"),
    ]:
        tree = ast.parse((REPO / rel).read_text(encoding="utf-8"), filename=str(REPO / rel))
        assert _module_level_call_lines(tree, {"django.setup"}) == [], f"{rel}: import-time bootstrap is back"
        run = _class_method(tree, class_name, "run")
        assert run is not None, f"{class_name}.run not found in {rel}"
        bootstraps = [
            node.lineno
            for node in ast.walk(run)
            if isinstance(node, ast.Call) and _call_dotted_name(node) in {"django.setup", "setup"}
        ]
        assert bootstraps, f"{class_name}.run in {rel} no longer bootstraps Django"
        guards = [n for n in ast.walk(run) if isinstance(n, ast.UnaryOp) and "ready" in ast.dump(n)]
        assert guards, f"{class_name}.run in {rel} bootstraps without an apps.ready guard"


def test_feed_password_is_resolved_at_use_time_not_import_time():
    """§6.2: the Globals row is read lazily, so importing views no longer touches the DB."""
    views = (REPO / "scheduling" / "views.py").read_text(encoding="utf-8")
    assert "def get_feed_password(" in views, "the lazy feed-password accessor is gone"
    assert "FEED_PASSWORD = Globals" not in views, "the import-time Globals read is back"
    assert re.search(r"password\s*=\s*get_feed_password\(\)", views), "EventFeed is not using the accessor"


_IMPORT_IO_CODE = """
import os, socket, sys
sys.path.insert(0, os.environ["AZURA_REPO_ROOT"])
opened = []


def _blocked(kind):
    def _fail(*args, **kwargs):
        opened.append(f"{kind}:{args!r}")
        raise AssertionError(f"network access at import time ({kind}): {args!r}")
    return _fail


socket.socket.connect = _blocked("connect")
socket.socket.connect_ex = _blocked("connect_ex")
socket.create_connection = _blocked("create_connection")
socket.getaddrinfo = _blocked("getaddrinfo")
import django
django.setup()
import scheduling.services, scheduling.utils, scheduling.utils_mixin, scheduling.views
print("@@OK@@" + repr(opened))
"""


def test_scheduling_imports_open_no_database_connection():
    """§6.3: importing the scheduling modules must not reach the database at all.

    A real tripwire - the socket layer is poisoned before django.setup(), so any
    psycopg connection attempt fails the probe instead of needing a live server.
    """
    proc = _run_python(_IMPORT_IO_CODE)
    assert proc.returncode == 0, f"import-time I/O (or an import error):\n{proc.stderr[-2000:]}"
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("@@OK@@")]
    assert lines and lines[-1] == "@@OK@@[]", f"unexpected import-time socket activity: {lines}"


# Leading-boundary lookbehind matters: base.py keeps module-private helpers named
# _AZURA_LOG_FORMAT / _AZURA_HANDLERS, and those are not environment variables.
_AZURA_NAME = re.compile(r"(?<![A-Za-z0-9_])AZURA_[A-Z0-9_]+")

# The variables whose values must be discoverable by whoever sets up a deployment.
# The example file documents the cookie trio as "env: AZURA_COOKIE_VALUE / _STAFF /
# _ADMIN", so those three are matched on their base name.
SECRET_ENV_DOCS = {
    "AZURA_SECRET_KEY": "AZURA_SECRET_KEY",
    "AZURA_COOKIE_VALUE": "AZURA_COOKIE_VALUE",
    "AZURA_COOKIE_VALUE_STAFF": "AZURA_COOKIE_VALUE",
    "AZURA_COOKIE_VALUE_ADMIN": "AZURA_COOKIE_VALUE",
    "AZURA_BACKUP_ENCRYPTION_KEY": "AZURA_BACKUP_ENCRYPTION_KEY",
}


def test_env_var_documentation_does_not_drift():
    """The settings modules, ENV_VAR_DOC above and settings_local.example.py must list the
    same AZURA_* variables - an undocumented knob is a knob nobody can set at deploy time."""
    used = set()
    for name in SETTINGS_MODULES:
        used |= set(_AZURA_NAME.findall(_pkg_text(name)))
    example = REPO / "backend" / "settings_local.example.py"
    assert example.is_file(), "settings_local.example.py is gone: operators have no template"
    documented = set(_AZURA_NAME.findall(example.read_text(encoding="utf-8")))
    assert used == ENV_VAR_DOC, (
        f"read but undocumented here: {sorted(used - ENV_VAR_DOC)}; "
        f"documented but never read: {sorted(ENV_VAR_DOC - used)}"
    )
    assert documented <= used, f"example file mentions unknown variables: {sorted(documented - used)}"
    missing = sorted(n for n, token in SECRET_ENV_DOCS.items() if token not in documented)
    assert not missing, f"secrets with no hint in settings_local.example.py: {missing}"
