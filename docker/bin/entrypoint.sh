#!/bin/bash
# ---------------------------------------------------------------------------------------
# Azura ELN container entrypoint.
#
# Responsibilities, in order:
#
#   1. refuse to start on a misconfigured deployment (a gate without a secret key, an
#      API without ALLOWED_HOSTS, a database that is not there yet);
#   2. render the nginx configuration from /opt/azura/conf into /run, because the
#      container runs with a read-only root filesystem (docker-compose.yml);
#   3. decide HTTP vs HTTPS once, and write the file that says which;
#   4. fix ownership on the two writable trees (files/, logs/) so the unprivileged users
#      can use the mounted volumes;
#   5. apply the in-container firewall (docker/bin/firewall.sh);
#   6. apply pending database migrations and the cache table, both idempotent;
#   7. hand over to supervisord, which owns the three long-lived processes.
#
# Subcommands (first argument):
#
#   serve              everything above, then supervisord  (the default)
#   manage ARGS...     `manage.py ARGS...` with the same environment, no server started
#                      e.g. docker compose run --rm azura manage createsuperuser
#   check              env validation + rendered configs + `manage.py check`, then exit
#
# Read docker/README.md before changing any of the defaults assumed here.
# ---------------------------------------------------------------------------------------
set -Eeuo pipefail

PREFIX=/opt/azura
CONF=$PREFIX/conf
VENV=$PREFIX/venv
NGX=/run/nginx
TLS_DIR=/etc/letsencrypt
WEBROOT=/var/www/certbot

log()  { printf '[entrypoint] %s\n' "$*"; }
warn() { printf '[entrypoint] WARNING: %s\n' "$*" >&2; }
die()  { printf '[entrypoint] FATAL: %s\n' "$*" >&2; exit 1; }

on_error() {
    local status=$? line=${1:-?}
    die "aborted at line $line (exit $status). Nothing here is destructive; fix the " \
        "reported problem and start the container again."
}
trap 'on_error $LINENO' ERR

# --------------------------------------------------------------------------------------
# 1. Environment
# --------------------------------------------------------------------------------------

# Fail, the way settings/prod.py refuses to guess.
need() {
    local name=$1
    [[ -n "${!name:-}" ]] || die "$name is not set. Required; see docker/conf/azura.env.example."
}

# Default when unset or empty.
default() {
    local name=$1 value=$2
    [[ -n "${!name:-}" ]] || export "$name=$value"
}

validate_env() {
    # The gate cannot tell a real session cookie from a forged one without the signing
    # key, and Django's prod flavour raises on the same three (settings/prod.py:24-52).
    need AZURA_SECRET_KEY
    need AZURA_ALLOWED_HOSTS
    need AZURA_BACKUP_ENCRYPTION_KEY
    need AZURA_DB_NAME

    default AZURA_SETTINGS_FLAVOUR prod
    [[ $AZURA_SETTINGS_FLAVOUR == prod ]] ||
        warn "AZURA_SETTINGS_FLAVOUR=$AZURA_SETTINGS_FLAVOUR: a production container should run the prod flavour (DEBUG=False, HSTS, secure cookies)."

    # nginx terminates TLS and talks plaintext to uwsgi, so Django has to be told which
    # header says "the browser was on https" (settings/prod.py:83-86).
    default AZURA_SECURE_PROXY_SSL_HEADER "HTTP_X_FORWARDED_PROTO"

    # Site layout and nginx placeholders.
    default AZURA_SERVER_NAMES "_"
    default AZURA_HTTP_PORT 80
    default AZURA_DEFAULT_LOCALE en
    default AZURA_STATIC_ROOT $PREFIX/static
    default AZURA_STATICFILES_ROOT $PREFIX/backend/staticfiles
    default AZURA_MEDIA_ROOT $PREFIX/backend/files
    default AZURA_CERTBOT_WEBROOT $WEBROOT
    default AZURA_ADMIN_EMAIL "root@localhost"
    default AZURA_TLS auto

    # Startup behaviour.
    default AZURA_AUTO_MIGRATE on
    default AZURA_FIREWALL auto
    default AZURA_DB_WAIT 60

    # certbot's own convention, for the first name the deployment serves.
    if [[ -z "${AZURA_CERT_DIR:-}" ]]; then
        local first=${AZURA_SERVER_NAMES%%,*}
        first=${first//[[:space:]]/}
        export AZURA_CERT_DIR=$TLS_DIR/live/$first
    fi

    case $AZURA_TLS in
        on|off|auto) ;;
        *) die "AZURA_TLS must be on, off or auto, not '$AZURA_TLS'." ;;
    esac
}

# on  -> certificates exist (or were demanded), serve https and redirect port 80
# off -> no certificates, serve the site on plain HTTP
tls_mode() {
    # The rendered azura-tls.conf needs THREE files, not two: ssl_trusted_certificate
    # (OCSP stapling verification, azura-tls.conf:30) loads chain.pem when nginx
    # starts. Certbot's live directory always carries it (cert.pem, chain.pem,
    # fullchain.pem, privkey.pem), but a hand-copied certificate often does not - and
    # such a certificate used to pass this check and then crash-loop nginx (measured
    # 2026-12-27: SSL_CTX_load_verify_locations(.../chain.pem) failed, docker/
    # VALIDATION.md §2.10). The check now demands exactly what the config demands, and
    # says which file is missing instead of letting nginx find out.
    local missing=()
    [[ -f $AZURA_CERT_DIR/fullchain.pem ]] || missing+=(fullchain.pem)
    [[ -f $AZURA_CERT_DIR/privkey.pem ]] || missing+=(privkey.pem)
    [[ -f $AZURA_CERT_DIR/chain.pem ]] || missing+=(chain.pem)

    case $AZURA_TLS in
        on)
            if ((${#missing[@]})); then
                die "AZURA_TLS=on but $AZURA_CERT_DIR is missing ${missing[*]}. The live directory needs fullchain.pem, privkey.pem and chain.pem (azura-tls.conf's ssl_trusted_certificate loads chain.pem at nginx startup); copy certbot's whole directory, or switch to AZURA_TLS=auto to fall back to plain HTTP."
            fi
            echo on
            ;;
        off) echo off ;;
        auto)
            if ((${#missing[@]})); then
                warn "no complete certificate in $AZURA_CERT_DIR (missing ${missing[*]}) - serving plain HTTP. Point certbot at $WEBROOT (docker/README.md), then restart."
                echo off
            else
                echo on
            fi
            ;;
    esac
}


# --------------------------------------------------------------------------------------
# 2 and 3. Render the configuration, and record the HTTP/HTTPS decision
# --------------------------------------------------------------------------------------

render_configs() {
    [[ -d $CONF/nginx ]] || die "$CONF/nginx is missing; the image was built wrong."

    install -d -m 0755 "$NGX" "$NGX/sites-enabled" "$NGX/snippets" "$NGX/body" "$NGX/proxy"

    AZURA_TEMPLATE_DIR=$CONF/nginx \
    AZURA_OUTPUT_DIR=$NGX \
    AZURA_TLS_MODE="$TLS_MODE" \
        "$VENV/bin/python" - <<'PY'
"""Substitute ${NAME} placeholders in the nginx templates and write what nginx reads.

Why python and not envsubst: envsubst has no way to say "every placeholder must have a
value" - an unset variable silently becomes the empty string, which inside a nginx config
either errors three levels deep or, worse, produces a working-looking `server_name` that
matches nothing. It also cannot express which file goes where, or write the one file
(port 80's redirect-or-site include) that comes from a decision rather than a template.
"""
import os
import pathlib
import re
import sys

src = pathlib.Path(os.environ["AZURA_TEMPLATE_DIR"])
out = pathlib.Path(os.environ["AZURA_OUTPUT_DIR"])
tls_on = os.environ["AZURA_TLS_MODE"] == "on"

# Only these are substituted. Everything else that starts with a dollar sign ($host,
# $request_uri, the $uri in a map) belongs to nginx and survives byte for byte.
NAMES = (
    "AZURA_SERVER_NAMES",
    "AZURA_HTTP_PORT",
    "AZURA_CERT_DIR",
    "AZURA_ADMIN_EMAIL",
    "AZURA_DEFAULT_LOCALE",
    "AZURA_STATIC_ROOT",
    "AZURA_STATICFILES_ROOT",
    "AZURA_MEDIA_ROOT",
    "AZURA_CERTBOT_WEBROOT",
)
VALUES = {name: os.environ.get(name, "") for name in NAMES}
PLACEHOLDER = re.compile(r"\$\{([A-Z0-9_]+)\}")


def render(text, origin):
    def substitute(match):
        name = match.group(1)
        if name not in VALUES:
            sys.exit(f"{origin}: unknown placeholder ${{{name}}}")
        if not VALUES[name]:
            sys.exit(f"{origin}: ${{{name}}} has no value")
        return VALUES[name]

    rendered = PLACEHOLDER.sub(substitute, text)
    leftover = sorted({m.group(1) for m in PLACEHOLDER.finditer(rendered)})
    if leftover:
        sys.exit(f"{origin}: unsubstituted placeholders {leftover}")
    return rendered


def write(target, text, mode=0o644):
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    target.chmod(mode)
    print(f"[entrypoint] wrote {target}")


for template in sorted((src / "snippets").glob("*.conf")):
    write(out / "snippets" / template.name,
          render(template.read_text(encoding="utf-8"), template.name))

write(out / "nginx.conf", render((src / "nginx.conf").read_text(encoding="utf-8"),
                                 "nginx.conf"))
write(out / "sites-enabled" / "10-azura.conf",
      render((src / "azura.conf").read_text(encoding="utf-8"), "azura.conf"))

# The HTTPS server exists only when there is a certificate to point at; nginx fails to
# start on a missing ssl_certificate, so this is not something to leave in and hope with.
tls_file = out / "sites-enabled" / "20-azura-tls.conf"
if tls_on:
    write(tls_file, render((src / "azura-tls.conf").read_text(encoding="utf-8"),
                           "azura-tls.conf"))
else:
    tls_file.unlink(missing_ok=True)

# What port 80 does with everything that is not an ACME challenge. Written here rather
# than expressed in nginx because `if` inside a server block is the most bug-prone corner
# of the configuration language, and the answer cannot change without a restart anyway.
#
# The redirect lives in `location /`, NOT at server level: a server-level `return` runs in
# nginx's server-rewrite phase, which happens before the location is even looked up, so it
# would swallow the two URIs that must answer on plain HTTP - /.well-known/acme-challenge/
# (declared in 10-azura.conf) and /nginx-live, docker's liveness probe.
WEBROOT = VALUES["AZURA_CERTBOT_WEBROOT"]

LIVE_LOCATION = f"""    location = /nginx-live {{
        root {WEBROOT};
        default_type "text/plain";
        access_log off;
        add_header Cache-Control "no-store";
    }}
"""

write(out / "snippets" / "azura-http-decision.conf", (
    "# Written by docker/bin/entrypoint.sh (AZURA_TLS / certificate presence).\n"
    + (
        "# Certificate present: everything except the ACME challenge and the health check\n"
        "# moves to https. 308 keeps the method, so a browser that cached a redirect in\n"
        "# front of a POST does not turn it into a GET.\n"
        + LIVE_LOCATION
        + """
    location / {
        return 308 https://$host$request_uri;
    }
"""
        if tls_on else
        "# No certificate: serve the site over plain HTTP. Behind a TLS-terminating proxy\n"
        "# on the host, keep it this way and tell Django which header says the browser was\n"
        "# on https: AZURA_SECURE_PROXY_SSL_HEADER, and AZURA_SECURE_SSL_REDIRECT=off if\n"
        "# the outside really is http (see docker/README.md).\n"
        "# azura-site.conf carries its own /nginx-live, so this file must not add one.\n"
        "include /run/nginx/snippets/azura-site.conf;\n"
    )
))
PY

    # /etc/azura/{uwsgi.ini,supervisord.conf} come from the image (read-only root
    # filesystem: nothing here may write to /etc). Verify rather than create, so a broken
    # image fails here with a sentence instead of in uwsgi's parser.
    [[ -r /etc/azura/uwsgi.ini && -r /etc/azura/supervisord.conf ]] ||
        die "/etc/azura/uwsgi.ini or /etc/azura/supervisord.conf is missing from the image."
}

# --------------------------------------------------------------------------------------
# 4. The two trees the application writes to
# --------------------------------------------------------------------------------------

manage() {
    ( cd "$PREFIX/backend" && exec "$VENV/bin/python" manage.py "$@" )
}

prepare_filesystem() {
    # Volumes mounted onto a read-only root filesystem arrive owned by root. The user the
    # code runs as needs exactly two writable places: MEDIA_ROOT plus the backup tree
    # under it, and Django's rotating log directory. Everything else in the image is left
    # root-owned and unreadable-for-writes on purpose (backend/docs/deployment.md §3.1): a file
    # upload vulnerability must not be able to rewrite the source it runs from.
    #
    # The two differ in who else reads them. nginx serves /files/ from MEDIA_ROOT as
    # www-data, so that tree goes to uwsgi:www-data with setgid, which keeps new uploads
    # group-readable instead of turning the proxy's 200 into a 403 (the same pair the image
    # sets, repeated here because the volume re-arrives as root on every fresh install).
    # logs/ is nobody's business but the application's, so it stays 0750 uwsgi:uwsgi.
    local path
    for path in "$AZURA_MEDIA_ROOT" "$AZURA_MEDIA_ROOT/backups"; do
        if [[ -d $path ]]; then
            chown uwsgi:www-data "$path"
            chmod 2750 "$path"
        else
            warn "$path does not exist; the application cannot write there (missing volume?)"
        fi
    done

    if [[ -d $PREFIX/backend/logs ]]; then
        chown uwsgi:uwsgi "$PREFIX/backend/logs"
        chmod 0750 "$PREFIX/backend/logs"
    else
        warn "$PREFIX/backend/logs does not exist; Django cannot write its log"
    fi

    # certbot's HTTP-01 webroot (the shared volume), and the file nginx's HEALTHCHECK
    # asks for. Both under writable mounts; nothing else about nginx is written at runtime.
    install -d -m 0755 "$WEBROOT"
    printf 'ok\n' > "$WEBROOT/nginx-live" 2>/dev/null ||
        warn "$WEBROOT is not writable: docker's HEALTHCHECK will report the container unhealthy"
}

# --------------------------------------------------------------------------------------
# 5. Firewall
# --------------------------------------------------------------------------------------

apply_firewall() {
    # firewall.sh owns the policy and the capability handling; this only decides how loud
    # a failure has to be. `auto` and `required` are both a refusal to start when the
    # ruleset cannot be installed (README's firewall table and conf/azura.env.example both
    # promise this, and prompt-2-validation.md §4 asks for it explicitly: the default must
    # not quietly degrade to no firewall). `on` is the operator who asked for the
    # ruleset but accepted a warn-and-continue if the kernel says no.
    local status=0
    "$PREFIX/bin/firewall.sh" "$AZURA_FIREWALL" || status=$?
    case $status in
        0) ;;
        3)
            if [[ $AZURA_FIREWALL == auto || $AZURA_FIREWALL == required ]]; then
                die "AZURA_FIREWALL=$AZURA_FIREWALL but the ruleset could not be installed. The container normally needs CAP_NET_ADMIN (see docker-compose.yml); set AZURA_FIREWALL=on to warn-and-continue, or off (with AZURA_ALLOW_NO_FIREWALL=yes) when the host owns the filtering."
            fi
            warn "continuing WITHOUT the in-container firewall (see the lines above). The loopback-only binds and the published-port list in docker-compose.yml still apply."
            ;;
        *) die "firewall.sh exited with status $status" ;;
    esac
}

# --------------------------------------------------------------------------------------
# 6. Database
# --------------------------------------------------------------------------------------

wait_for_db() {
    # Compose orders container startup, not service readiness: Postgres accepts connections
    # only a few seconds after it starts, and `migrate` failing is a restart loop.
    local host=${AZURA_DB_HOST:-localhost} port=${AZURA_DB_PORT:-5432}
    (( AZURA_DB_WAIT > 0 )) || return 0

    "$VENV/bin/python" - "$host" "$port" "$AZURA_DB_WAIT" <<'PY'
import socket
import sys
import time

host, port, limit = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
deadline = time.monotonic() + limit
while True:
    try:
        with socket.create_connection((host, port), timeout=3):
            print(f"[entrypoint] database {host}:{port} is accepting connections")
            sys.exit(0)
    except OSError as error:
        if time.monotonic() >= deadline:
            print(f"[entrypoint] FATAL: database {host}:{port} unreachable after {limit}s ({error})",
                  file=sys.stderr)
            sys.exit(1)
        time.sleep(2)
PY
}

run_migrations() {
    if [[ $AZURA_AUTO_MIGRATE != on ]]; then
        log "AZURA_AUTO_MIGRATE=off: apply pending migrations yourself (docker compose run --rm azura manage migrate)."
        return 0
    fi
    # Both commands are idempotent (backend/docs/deployment.md §11 steps 3-4; the cache
    # table is NOT a migration - `migrate` never creates it - and without it the shared
    # login-attempt budget silently degrades, §5.2). The ORDER departs from the docs on
    # purpose, because on a FRESH database the docs' order deadlocks: `migrate` runs system
    # checks (requires_system_checks = "__all__") and azura.E001 (backend/checks.py) fails
    # while the DatabaseCache table is missing - and createcachetable is the only thing
    # that creates it. Measured 2026-12-27: the first live boot died in exactly this
    # restart loop (docker/VALIDATION.md §2.5). createcachetable itself declares
    # requires_system_checks = [] in Django and is standalone DDL; on an existing database
    # it reports "already exists" and exits 0, so it is safe on every boot.
    manage createcachetable
    manage migrate --noinput
}

# --------------------------------------------------------------------------------------
# 7. Dispatch
# --------------------------------------------------------------------------------------

TLS_MODE=off

case ${1:-serve} in
    serve)
        validate_env
        TLS_MODE=$(tls_mode)
        log "starting: tls=$TLS_MODE server_names='$AZURA_SERVER_NAMES' cert_dir=$AZURA_CERT_DIR"
        render_configs
        prepare_filesystem
        apply_firewall
        wait_for_db
        run_migrations
        log "handing over to supervisord (gate, uwsgi, nginx)"
        exec /usr/bin/supervisord -c /etc/azura/supervisord.conf
        ;;

    manage)
        # Same environment as the service, no server: use it for createsuperuser, a
        # one-off `showmigrations`, a backup restore, and so on.
        shift
        validate_env
        exec "$VENV/bin/python" "$PREFIX/backend/manage.py" "$@"
        ;;

    check)
        validate_env
        TLS_MODE=$(tls_mode)
        render_configs
        nginx -t -c "$NGX/nginx.conf" -p /etc/nginx
        manage check --deploy
        log "configuration OK"
        ;;

    *)
        die "unknown subcommand '$1' (expected: serve, manage, check)"
        ;;
esac

