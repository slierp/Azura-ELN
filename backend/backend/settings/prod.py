"""
Production flavour - AZURA_SETTINGS_FLAVOUR=prod.

DEBUG off, HTTPS enforced, cookies secure, HSTS on. It **refuses to start** rather than
fall back to an insecure default: a missing host list, SECRET_KEY or
BACKUP_ENCRYPTION_KEY is a deployment error, not something to paper over.

Serving behind a TLS-terminating proxy? Set AZURA_SECURE_PROXY_SSL_HEADER
(see below) or SECURE_SSL_REDIRECT will bounce the proxy's plaintext hop in a loop.
"""

from django.core.exceptions import ImproperlyConfigured

from backend.settings.base import *

DEBUG = False

# ------------------------------------------------------------------------------------
# Fail-fast guards
# ------------------------------------------------------------------------------------

# S2: the old file had ALLOWED_HOSTS = [] with DEBUG = True, i.e. Host-header
# protection effectively off.
ALLOWED_HOSTS = env_list("AZURA_ALLOWED_HOSTS", [])
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "AZURA_ALLOWED_HOSTS must list the host names this deployment serves, "
        'comma-separated (e.g. "azura.example.com,api.azura.example.com"). '
        "Refusing to start rather than defaulting to a wildcard."
    )

# S1
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "AZURA_SECRET_KEY (or SECRET_KEY in backend/settings_local.py) must be set for the "
        "prod flavour. Generate one with: "
        'python -c "from django.core.management.utils import get_random_secret_key; '
        'print(get_random_secret_key())"'
    )

# S11 + the operator note in prompts/02 §8. A fresh value here is DATA LOSS: every
# archive under backend/files/backups/ is Fernet-decrypted with a key derived from the
# original integer (base64.urlsafe_b64encode(key.to_bytes(32, "big")) in shared/backup.py,
# _fernet_key_bytes). AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS is what makes a rotation
# survivable (docs/backup-rotation.md §2); prod.py still demands the *current* key rather
# than letting a blank default through.
if not BACKUP_ENCRYPTION_KEY:
    raise ImproperlyConfigured(
        "AZURA_BACKUP_ENCRYPTION_KEY must be set for the prod flavour. Supply the value "
        "this deployment has ALWAYS used - generating a new one makes every existing "
        "backup archive under backend/files/backups/ permanently unreadable."
    )

# ------------------------------------------------------------------------------------
# HTTPS / HSTS (S2). Values are env-tunable so an operator can dial HSTS back without a
# code change; the defaults are a full year.
# ------------------------------------------------------------------------------------

SECURE_SSL_REDIRECT = env("AZURA_SECURE_SSL_REDIRECT", "True").strip().lower() in {"1", "true", "yes", "on"}

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

# CSRF_COOKIE_HTTPONLY / SESSION_COOKIE_HTTPONLY are deliberately NOT touched: Django's
# defaults already apply and changing them alters how the client reads the CSRF token -
# behaviour, not tidiness (prompts/02 §3).

SECURE_HSTS_SECONDS = int(env("AZURA_SECURE_HSTS_SECONDS", 31536000))
SECURE_HSTS_INCLUDE_SUBDOMAINS = env("AZURA_SECURE_HSTS_INCLUDE_SUBDOMAINS", "True").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

# W021 will still warn about this in a prod check, ON PURPOSE: preload submission is a
# hard-to-undo commitment for every subdomain, so it stays an operator decision.
SECURE_HSTS_PRELOAD = env("AZURA_SECURE_HSTS_PRELOAD", "False").strip().lower() in {"1", "true", "yes", "on"}

# Off unless set, as prescribed. Format: "Header,Value", e.g. "X-Forwarded-Proto,https".
# Only set this when something in front of uwsgi actually injects the header, otherwise
# a client can spoof it.
_proxy_header = env("AZURA_SECURE_PROXY_SSL_HEADER", "")
if _proxy_header:
    _name, _, _value = _proxy_header.partition(",")
    SECURE_PROXY_SSL_HEADER = (_name.strip(), _value.strip() or "https")

X_FRAME_OPTIONS = env("AZURA_X_FRAME_OPTIONS", "DENY")

# ------------------------------------------------------------------------------------
# CORS in prod: the dev origins must NOT leak into a deployment. Unset -> [] -> only
# same-origin requests are permitted (CORS_ALLOW_CREDENTIALS stays True, from base.py).
# ------------------------------------------------------------------------------------

CORS_ALLOWED_ORIGINS = env_list("AZURA_CORS_ALLOWED_ORIGINS", [])

# ------------------------------------------------------------------------------------
# Email: real SMTP. Host / credentials come from the environment (never from this file).
# ------------------------------------------------------------------------------------

EMAIL_BACKEND = env("AZURA_EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")

# ------------------------------------------------------------------------------------
# Cache (prompts/22, finding H1): ONE auth budget per deployment, not per worker.
#
# uwsgi/uwsgi.ini:12 runs `processes = 4` (plus the scheduling mule), and the cache
# carries cross-process auth state - the one-attempt 2FA handoff marker, the OTP
# attempt counter behind AUTH_OTP_MAX_ATTEMPTS, the single-use password-reset marker
# (shared/utils.py). base.py's LocMemCache default is PER-PROCESS, so with it every
# one of those controls is effectively multiplied by the worker count: a spent handoff
# token is redeemable against the other three workers, and the OTP cap is 4x its
# configured value. DatabaseCache puts that state in the database, so all four workers
# share ONE budget. dev.py and test.py keep LocMemCache on purpose (prompts/22 §2.2).
#
# The table is created by `manage.py createcachetable` (docs/deployment.md §11), NOT
# by `migrate` - and backend/checks.py fails `manage.py check` (azura.E001) when a
# DatabaseCache backend is configured without its table, so a forgotten step fails
# loudly instead of 500-ing on login-otp (prompts/22 §2.3/§3).
#
# incr atomicity - MEASURED, prompts/22 §2.4 (.tmp/incr_probe.py): DatabaseCache
# inherits BaseCache.incr (django/core/cache/backends/base.py:275-285), a get ->
# +delta -> set, NOT an atomic increment (LocMemCache overrides it under a lock;
# DatabaseCache does not). So the OTP counter is now (a) SHARED BUT RACY: two workers
# incrementing the same subject in the same window can both read the same value and
# both write value+1, losing one increment (measured: 75 of 100 concurrent increments
# lost against a single key). That is still strictly better than four independent
# budgets - the race only ever UNDER-counts (a stored value is always a previously
# stored value + 1, so it can never fabricate attempts or lock out a legitimate
# user), whereas LocMem deterministically quadrupled the ceiling. A real atomic
# increment (row lock, or INSERT ... ON CONFLICT DO UPDATE ... RETURNING on a
# dedicated counter table) is described in docs/ledger.md §8 and is the operator's
# decision - prompts/22 explicitly does not build a custom cache backend.
#
# Everything stays env-overridable in base.py's style: an operator who runs Redis sets
# AZURA_CACHE_BACKEND (and AZURA_CACHE_LOCATION) and needs no code change (prompts/22
# §2.1, guarded by tests/test_settings.py).
# ------------------------------------------------------------------------------------

CACHES = {
    "default": {
        "BACKEND": env("AZURA_CACHE_BACKEND", "django.core.cache.backends.db.DatabaseCache"),
        "LOCATION": env("AZURA_CACHE_LOCATION", "azura_cache"),
        "TIMEOUT": int(env("AZURA_CACHE_TIMEOUT", 300)),
        "KEY_PREFIX": "azura",
    }
}

# Re-import so a settings_local.py override survives every assignment above.
try:  # noqa: SIM105 - pinned as ast.Try by tests/test_settings.py (prompts/02 4.2)
    from backend.settings_local import *
except ImportError:
    pass
