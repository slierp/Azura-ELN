# Azura ELN - the container

One image, one container, three processes: nginx in front, Django under uwsgi behind it,
and a small Go-free Python service that answers nginx's `auth_request` so a session cookie
is verified before any bytes leave. The old estate was an Ubuntu host with Apache,
`mod_authnz_jwt`, a hand-built uwsgi and a Cython pass over the whole backend; this
directory is the container equivalent, with the parts of that setup that were load-bearing
explained where they show up.

Application-level documentation lives in `../backend/docs/` - `deployment.md` in particular
is the process model this image implements (four workers, one mule, loopback socket,
privilege drop). This README covers only what is specific to running it in Docker.

```
browser
   │  443 (or 80 before a certificate exists)
   ▼
nginx ─────── serves /portal, /<locale>/*, /static/*, /files/*
   │  auth_request                          │ proxy_pass
   ▼                                        ▼
gate (127.0.0.1:8124)                  uwsgi (127.0.0.1:8000)
verifies the HS256 session JWT         4 workers + 1 scheduler mule, uid `uwsgi`
signed with AZURA_SECRET_KEY           Django, AZURA_SETTINGS_FLAVOUR=prod
```

Nothing but nginx has a published port. `127.0.0.1:8000` and `127.0.0.1:8124` exist inside
the container's network namespace only, and `docker/bin/firewall.sh` additionally drops any
packet that arrives on a non-loopback interface while addressed to loopback - so the
loopback bind is not the only thing enforcing that.

## Contents

| Path | What it is |
| --- | --- |
| `Dockerfile` | three stages: node build of both Angular apps, Python venv + Cython + collectstatic, runtime with nginx/supervisor/nftables |
| `Dockerfile.dockerignore` | context exclusions, read automatically because the build is `-f docker/Dockerfile` (keeps host `node_modules`, `dist`, venvs, `.env` out) |
| `docker-compose.yml` | ports, volumes, capabilities, the read-only root filesystem; optional PostgreSQL behind the `local-db` profile |
| `VALIDATION.md` | the dated validation record: what was measured, what was fixed because of it, and what is still unverified and why (2026-12-27) |
| `conf/azura.env.example` | every setting the container reads, with why; copy to `.env` |
| `conf/uwsgi.ini` | four workers, one mule, `uid = uwsgi`, `127.0.0.1:8000` (from `old/apps_uwsgi/uwsgi.ini`) |
| `conf/supervisord.conf` | starts gate, then uwsgi, then nginx; all logs to stdout |
| `conf/nginx/nginx.conf` | top of the nginx config; pid, logs and temp paths under `/run` for a read-only root |
| `conf/nginx/azura.conf` | upstreams, the maps, the port-80 server; template |
| `conf/nginx/azura-tls.conf` | the port-443 server; rendered only when a certificate exists |
| `conf/nginx/snippets/azura-site.conf` | the actual routing and gating policy |
| `conf/nginx/snippets/azura-headers.conf` | CSP, HSTS, the rest of the response headers |
| `conf/nginx/snippets/azura-proxy.conf` | the shared proxy header/timeout set; also hides the two headers Django would double |
| `bin/entrypoint.sh` | validate env, render nginx config into `/run`, firewall, migrate, exec supervisord |
| `bin/auth_gate.py` | the `auth_request` service; stdlib + PyJWT only |
| `bin/firewall.sh` | nftables default-deny input policy |
| `bin/healthcheck.py` | the three loopback probes `HEALTHCHECK` runs |
| `cython/setup_scheduling.py` | the scheduler-only Cython build; see "What is compiled" |
| `tests/test_auth_gate.py` | gate tests: signature, expiry, claims, cookie matching, fail-closed |
| `tests/test_nginx_renderer.py` | tests for the entrypoint's config renderer: both TLS modes, the `/nginx-live` rule, placeholder handling, the phase-order and header fixes |
| `tests/test_cython_guard.py` | the §7 option B guard: the Cython skip set is exactly `{scheduling/views.py}`, enforced in the build |
| `tests/test_firewall_modes.py` | firewall mode semantics: `off` needs the opt-in, `auto` refuses without the capability, the entrypoint mapping |
| `old/` | the Apache vhosts, the original uwsgi.ini and the original Cython scripts, for reference |

## First run

```bash
cd docker
cp conf/azura.env.example .env      # then fill in the blanks
docker compose build
docker compose run --rm azura check # env + `nginx -t` + `manage.py check --deploy`, no server
docker compose up -d
docker compose logs -f azura
```

`check` is worth running before `up`: it is the only place that reports a missing
environment variable, an unrenderable nginx template and a Django deployment warning in one
pass, without the container restarting underneath you.

Against a database that is not the throw-away one - a staging or production PostgreSQL - set
`AZURA_DB_HOST` to something reachable and leave the `local-db` profile unused. The
entrypoint waits for that host and port to accept connections before it runs migrations
(`AZURA_DB_WAIT`; the example sets 180 s), because compose orders containers, not
readiness.

The first thing to do once it answers is create a login:

```bash
docker compose run --rm azura manage createsuperuser
```

`run` (not `exec`) - it starts a one-off container with the same environment and never
touches the running services. Two things to know before you use it twice: `User.name` is
required and unique in the model while `createsuperuser` never asks for it, so the account gets
an empty `name` - a second `createsuperuser` then fails on the unique constraint, and backup
restore refuses that row (`VALIDATION.md` §8.5). Give the account a real display name in the UI
afterwards, or register it through the application instead.

### Activating the account you just created

That superuser cannot sign in yet. `createsuperuser` never sets `email_verified` - the model
default is false (`backend/shared/models.py:16`) - and `login` refuses an unverified account
with `403 Email address not verified!` (`backend/shared/views.py:483-485`, pinned by
`tests/test_shared_auth.py:376`). `backend/scripts/activate_user.py` is the activation step,
and it is the one operator script you run by replacing the entrypoint, because
`bin/entrypoint.sh` dispatches only `serve`, `manage` and `check`:

```bash
docker compose run --rm --entrypoint /opt/azura/venv/bin/python azura \
    /opt/azura/backend/scripts/activate_user.py --email you@example.org
```

`run` still loads `.env`, so the host / port / database / user / password prompts arrive
pre-filled with the same `AZURA_DB_*` values the application uses; press enter to accept one.
The script imports no Django, prints the row it matched, asks for confirmation, then sets
`email_verified` and `is_active` to true in one transaction and re-reads the row to show the
result (`--yes` skips the confirmation, exit codes 0 / 1 / 2 are documented in the module
docstring).

Two things to know about it. `TokenGenerator` hashes `is_active` and `EmailTokenGenerator`
hashes `email_verified`, so flipping the flags invalidates any activation or verification link
outstanding for that account - wanted, since a verified and active account has no business
holding a pending token. And login matches the address **exactly** (`filter(email=email)`, no
`iexact`), while the script also resolves a case-variant address; activate it with the address
printed in the script's output, and tell the user to type that spelling.

## Settings

Everything lives in `.env` and is documented in `conf/azura.env.example`. The four the
container refuses to start without:

* `AZURA_SECRET_KEY` - Django's `SECRET_KEY`, and therefore the HS256 key the gate
  verifies session cookies with. Rotating it logs everybody out, including the sessions the
  gate would otherwise accept.
* `AZURA_ALLOWED_HOSTS` - `settings/prod.py:24` rejects a request whose `Host` is not listed.
* `AZURA_BACKUP_ENCRYPTION_KEY` - an integer; see `backend/docs/backup-rotation.md`. This is
  not a rotate-at-will value: existing archives are unreadable without the old one.
* `AZURA_DB_NAME` plus `AZURA_DB_USER` / `AZURA_DB_PASSWORD` / `AZURA_DB_HOST`.

Two pairs have to agree, which is easy to get wrong from two places:

* `AZURA_SERVER_NAMES` (nginx's `server_name`) and `AZURA_ALLOWED_HOSTS` (Django's). A name
  in the first and not the second reaches Django and comes back 400.
* `AZURA_TLS=on` and `AZURA_CERT_DIR`: `on` is a demand, not a hope - the container exits
  with a sentence telling you to obtain the certificate first.


## Certificates

Three modes, `AZURA_TLS`:

| Mode | Port 80 | Port 443 |
| --- | --- | --- |
| `on` | ACME challenges, then `308` to https | the site |
| `off` | the site | not configured |
| `auto` (default) | depends on whether `$AZURA_CERT_DIR/fullchain.pem` exists at boot | same |

`auto` exists because Let's Encrypt cannot validate a host that refuses to serve plain
HTTP, and a config that listens on 443 with a missing certificate makes nginx refuse to
start at all. So the HTTPS server is a separate template (`conf/nginx/azura-tls.conf`) that
the entrypoint renders only when the key and chain are there. A first deployment is
therefore: bring it up in `auto` (no certificate yet, so plain HTTP), get the certificate,
recreate the container, and it is https from then on.

Two named volumes are shared with certbot: `letsencrypt` (`/etc/letsencrypt`) and
`certbot-webroot` (`/var/www/certbot`). Their real names are prefixed with the compose
project - check with `docker volume ls`. Issue a certificate (keep the container running;
the webroot location is served before any redirect):

```bash
docker run --rm \
  -v azura_letsencrypt:/etc/letsencrypt \
  -v azura_certbot-webroot:/var/www/certbot \
  certbot/certbot certonly --webroot -w /var/www/certbot \
    -d azura.example.org -m ops@example.org --agree-tos --rsa-key-size 3072
```

Then set `AZURA_CERT_DIR=/etc/letsencrypt/live/azura.example.org`, set `AZURA_TLS=on`, and
`docker compose up -d` (a recreate, since the environment changed). Renewal is the same
volume plus a reload, not a restart - `HUP` makes the master re-read the certificates:

```bash
docker run --rm -v azura_letsencrypt:/etc/letsencrypt -v azura_certbot-webroot:/var/www/certbot \
  certbot/certbot renew --quiet
docker compose exec azura supervisorctl -c /etc/azura/supervisord.conf signal HUP nginx
```

If TLS really is terminated by a proxy on the host, keep `AZURA_TLS=off` and tell Django
which header the proxy sets: `AZURA_SECURE_PROXY_SSL_HEADER=HTTP_X_FORWARDED_PROTO` (the
default, read at `settings/prod.py:83`), plus `AZURA_SECURE_SSL_REDIRECT=off` if the
container genuinely is reached over http, or every request bounces to an https URL nothing
serves.

## What gets authorised in front of Django

`conf/nginx/snippets/azura-site.conf` is the policy and `bin/auth_gate.py` the check it
calls. Public:

* `/portal/**` - the login application; it has to be reachable without a session.
* `/static/**` - the `collectstatic` output (DRF's own CSS/JS/fonts), no user data.
* `/.well-known/acme-challenge/**`, and `/nginx-live` (the health probe).
* the nine API endpoints the old Apache vhost also exempted, because the browser cannot
  already have a session when it calls them: `/backend/api/login`, `/login-otp`,
  `/auto-login`, `/register`, `/activate`, `/verify`, `/reset-request`, `/reset-password`,
  and `/ical-feed` (a feed URL carries its own token). Plus `/backend/healthz`.

Checked by the gate, i.e. refused before Django is reached:

* everything under `/backend/` that is not in that list;
* the application itself under `/<locale>/`, its hashed assets, and `/files/` (uploads).

Two things about the shape of the policy, both fixed 2026-12-27 after review (details and
tests in `VALIDATION.md` §2):

* `/` itself is **not** gated, and cannot be: its `return 302 /<locale>/` runs in nginx's
  rewrite phase, before the access phase where `auth_request` would fire, so a gate above
  it is dead code. The anonymous visitor reaches `/portal/` one hop later, from the
  `/<locale>/` location's `error_page`. Same landing page, no unreachable directives.
* The nine public endpoints and `/backend/healthz` carry the same security headers as the
  gated `/backend/` location, and nginx is the **single source** of `X-Frame-Options` and
  HSTS: `azura-proxy.conf` hides the copies Django's `SecurityMiddleware` /
  `XFrameOptionsMiddleware` would otherwise send alongside them. Consequence: the wire
  values are the nginx snippet's (SAMEORIGIN, 180 d over TLS), not Django's
  `AZURA_X_FRAME_OPTIONS` / `AZURA_SECURE_HSTS_SECONDS` - change headers in
  `conf/nginx/snippets/azura-headers.conf`, not in the environment.

**Which gate configuration this deployment runs:** the shipped default verifies the signed
session cookie only - `AZURA_ACCESS_COOKIE_VALUES` is empty (see
`conf/azura.env.example` §2). Reason: the access cookie travels in the clear, so the
signed JWT is the stronger signal, and Django still enforces the privilege levels itself.
Filling the values reproduces the old Apache parity exactly; the live run is where both
configurations get exercised (`VALIDATION.md` §6).

The gate reads the session cookie as a JWT and verifies the signature (HS256 keyed with
`AZURA_SECRET_KEY`), `exp`, and that the claims Django depends on are present (`id`, `tag`,
`stf`, `spr`, `res`, `acc`). Anything with `alg` other than HS256 is refused by
construction, and so is a request handled by a gate that failed to load its secret: it
exits at startup instead of answering 200 to everything. Two differences from the old
`mod_authnz_jwt` host worth knowing:

* The old frontend vhost also compared a **second** cookie's value against a hard-coded
  per-privilege string. The gate can do that too (`AZURA_ACCESS_COOKIE_VALUES`), but it is
  optional: that cookie travels in the clear, so a signed session cookie is the stronger
  signal, and Django still enforces the privilege levels itself. Filling the values in
  reproduces the old behaviour exactly.
* `auth_request` fails closed. If the gate is down, nginx sees a connection error and
  answers 500 for the gated paths rather than letting them through. That is why
  supervisord starts the gate first (`conf/supervisord.conf`, `priority`).


## What is and is not compiled

`prompt.txt` asks for the scheduler only, so `cython/setup_scheduling.py` compiles the
`scheduling` app and nothing else. The old host ran a Cython pass over the whole backend;
that is deliberately not reproduced - one app is where the algorithmic code lives, and every
module left as source is a module you can read in a stack trace and patch without a rebuild.

In the image build:

```
build_ext --inplace   scheduling/*.py -> scheduling/*.so, inside the tree
prune                 delete the .py and the generated .c of a module, but ONLY where its
                      .so exists
```

Measured on 2026-12-27, CPython 3.14 / Cython 3.3.2 (the versions `backend/requirements.txt`
pins and the image installs): **12 of the 13 modules
compile, and `scheduling/views.py` does not.** It uses a PEP 654 starred exception tuple in
two places:

```python
except (KeyError, ToolItem.DoesNotExist, WaitItem.DoesNotExist, *LOOKUP_ERRORS):
```

CPython has allowed that since 3.11 (line 588, line 672). Cython parses it and then refuses
to translate it. Rather than let the whole build die on one line, the script:

* detects it by parsing each module before compiling anything (`_blockers()`),
* prints the file, the line numbers and the reason on **stderr** - a build that quietly
  compiles less than you asked for is worse than one that fails,
* excludes those modules from `build_ext` and from `prune`, so the `.py` stays on disk and
  importable, and
* exits 0; the scheduler runs, with one module as plain source.

To close the gap, the backend needs a change of one line per site, which is a decision for
the owner of that code rather than something a deployment should make on its own: hoist the
tuple into a module-level constant and name the constant in the `except` clause -

```python
_LOOKUP_TYPES = (KeyError, *LOOKUP_ERRORS)     # module level
...
except _LOOKUP_TYPES:                          # the sites at 588 and 672
```

(`except` accepts a named tuple and Cython compiles that. Resolve `ToolItem`/`WaitItem`
lazily if they cannot be named at import time, and re-run the scheduler's tests - both
sites are error paths, which is exactly what a test suite tends not to cover.) Afterwards
`build_ext` picks the file up with no change here, and the `[skip]` line disappears from the
build log; that line is the check to watch.

**Decision recorded 2026-12-27 (`prompts/prompt-2-validation.md` §7): option B.** The skip
stays - option A edits `backend/scheduling/`, which is the owner's code - and the exception
is made auditable: `tests/test_cython_guard.py` pins the skip set to **exactly**
`{scheduling/views.py}` and runs inside the image build (Dockerfile: between
`build_ext --inplace` and `prune`, while the sources the guard needs still exist). A second
module growing a starred exception tuple now fails the build loudly instead of quietly
compiling less than was asked for; so does `views.py` becoming compilable without
`ALLOWED_SKIPS`, this section and the Dockerfile comment being updated with the date - a
changed skip set is a decision, and decisions get recorded. The guard also drift-checks
itself against `setup_scheduling.cython_blockers()` whenever numpy and Cython are
importable, so the scan cannot silently diverge from the build script.

Two consequences of compiling at all, worth knowing before you debug:

* A traceback through a compiled module names the `.so`, with Cython's own line markers.
  The Django log still says what happened; getting more out of it is a
  `cythonize -X linetrace` question, not a rebuild of this image.
* `scheduling/tests.py` is among the 12, so the image cannot run the app's own test suite.
  Run tests from a source checkout, as you would anyway.

## The firewall

`bin/firewall.sh` runs at boot, before the services come up, and installs an nftables input
policy of default-drop: loopback and established/related accepted, the published ports
accepted with a modest connection rate limit, everything else dropped, IPv4 and IPv6 alike.
It also drops packets that arrive on a non-loopback interface while addressed to
`127.0.0.0/8` - without that, the loopback-only bind of uwsgi and the gate is reachable from
the Docker network on some kernel/netfilter combinations, which is the whole point of the
exercise.

Outbound traffic is deliberately **not** filtered: the container must reach a database, an
SMTP relay and whatever the scheduler's integrations call, and a default-deny egress policy
inside a container whose network the operator configures is mostly a way to break
deployments. If you need egress control, do it in the host's rules and say so.

| `AZURA_FIREWALL` | Behaviour |
| --- | --- |
| `auto` (default) | install it; if that is impossible (no `CAP_NET_ADMIN`, no `nft`), **refuse to start** |
| `on` | install it, warn and continue if impossible |
| `required` | same as `auto`, kept for the name you would guess first |
| `off` | no ruleset; needs `AZURA_ALLOW_NO_FIREWALL=yes`, for a host that owns the filtering |

The accepted ports are `AZURA_LISTEN_PORTS` - the container-side ports nginx listens on, so
a rule set and a port mapping cannot drift apart silently. Note that compose publishes the
same numbers by default and can publish different ones
(`AZURA_PUBLISH_HTTP`/`AZURA_PUBLISH_HTTPS`); the firewall always speaks about the container
side, because that is the traffic it sees.

The mode semantics above are not just promised: `tests/test_firewall_modes.py` runs them
for real (measured 2026-12-27 - `off` refuses without `AZURA_ALLOW_NO_FIREWALL=yes`, and
`auto` exits 3 when `nft list ruleset` fails, which is exactly what a container without
`CAP_NET_ADMIN` does).

One limit on what the ruleset protects, measured the hard way (`VALIDATION.md` §4.3): for a
published port, Docker's `docker-proxy` completes the TCP handshake **in the host's network
namespace** and forwards only what it admitted, so the container's chain never sees the flood
the host sends. From inside the Docker network - which is what a compromised neighbour
container can do - the limit enforces at its face value (measured: 150/s dropped nothing,
223/s dropped 98 of 900, 364/s dropped 896 of 1800). The published socket is therefore the
host's responsibility: its own `nftables`, `--network host`, or publishing without the
userland proxy. Flooding the container from the host and concluding the limit is broken is the
mistake this note exists to prevent.

## Health, logs and day to day

`HEALTHCHECK` runs `bin/healthcheck.py`, which asks all three processes on loopback: nginx
`/nginx-live`, uwsgi `/healthz` (Django's own probe, `backend/health.py`: `SELECT 1` under a
bounded statement timeout), gate `/healthz`. It names the probe that failed. The 120 s
`--start-period` is not padding: uwsgi needs 15 s to count as started, boot may be running
migrations, and `/healthz` needs the database to answer.

```bash
docker compose logs -f azura                    # all three, interleaved, prefix-identifiable
docker compose exec azura supervisorctl -c /etc/azura/supervisord.conf status
docker compose exec azura manage showmigrations scheduling | tail
docker compose exec azura nft list ruleset      # what the firewall actually installed
docker compose run --rm azura check             # validate a config change before shipping it
```

* Application log: Django's rotating `azura.log` in the `azura-logs` volume
  (`backend/docs/deployment.md §7`), unchanged. nginx's access log goes to stdout, and
  compose caps it (`logging:` options) so a long-lived container cannot fill the disk.
* Uploads, exports and backup archives: the `azura-files` volume (`MEDIA_ROOT`). Backing
  this deployment up means that volume plus a PostgreSQL dump;
  `backend/docs/backup-rotation.md` explains the key that makes an archive readable.
* A deploy is `docker compose build && docker compose up -d`; migrations run at boot. To
  gate a schema change, set `AZURA_AUTO_MIGRATE=off`, run
  `docker compose run --rm azura manage migrate` from the release job, then recreate. The
  full release-with-migration sequence and the rollback path are in
  `VALIDATION.md` §8.3, which links `backend/docs/migration-runbook.md` instead of
  repeating it.
* `supervisorctl restart nginx` **stops** the proxy and starts a new one; for a reload use
  `supervisorctl -c /etc/azura/supervisord.conf signal HUP nginx`.

`tools/` holds the four probes the validation record is built on, kept so a drill can be
re-run instead of re-invented: `flood_network.py` (the rate limit, from inside the Docker
network - see "The firewall"), `gate_bench.py` (gate throughput and bytes-per-decision, run
inside the container), `backup_drill.py` (backup → restore through the API, including the
upload leg) and `pg_restore_drill.sh` (`pg_dump` → scratch database → row-count comparison,
the leg that proves the archive an operator keeps is reloadable). They are never copied into
the image.

## Troubleshooting

| Symptom | Where it comes from | What to do |
| --- | --- | --- |
| Exits with `AZURA_... is not set` | `validate_env`, matching the way `settings/prod.py` refuses to guess | Fill it in `.env`; `conf/azura.env.example` says what each one is for |
| `AZURA_TLS=on but .../fullchain.pem does not exist` | `tls_mode()` | Run certbot against the shared volume (see "Certificates"), or set `AZURA_TLS=auto` while you sort it out |
| Every request 400 with "Invalid HTTP_HOST header" | nginx matched, Django did not | Put the same name in `AZURA_ALLOWED_HOSTS` as in `AZURA_SERVER_NAMES` |
| Every gated path 500, `/portal/` fine | `auth_request` failed closed: the gate is down or refused its config | `supervisorctl status gate`, then `docker compose logs azura \| grep -i gate` - a missing `AZURA_SECRET_KEY` is the usual reason and the gate says so |
| Loop works, https does not; browser bounces to an https URL | Django's `SECURE_SSL_REDIRECT` on a plaintext hop | Either give the container a certificate, or set `AZURA_SECURE_SSL_REDIRECT=off` and keep `AZURA_SECURE_PROXY_SSL_HEADER` |
| Login answers 200, then the portal bounces straight back | `SESSION_COOKIE_SECURE`/`CSRF_COOKIE_SECURE` are unconditional in `settings/prod.py:61-62`: a browser on plain http drops the session cookie | Serve the site over https (own certificate, or TLS terminated on the host with `AZURA_SECURE_PROXY_SSL_HEADER`). There is no env knob for this and there should not be |
| Login answers `403 Email address not verified!` for the account `createsuperuser` just made | `createsuperuser` leaves `email_verified` false (model default, `backend/shared/models.py:16`) and `shared/views.py:483` checks it | Activate it: `docker compose run --rm --entrypoint /opt/azura/venv/bin/python azura /opt/azura/backend/scripts/activate_user.py --email <address>` (see "Activating the account you just created") |
| `docker compose build` fails compiling uwsgi | uwsgi publishes no wheels | The `backend` stage needs `build-essential`; it is there - if you trimmed it, that is the failure |
| Build aborts with a Rust error on `cryptography` | wrong interpreter, so pip reached for the sdist | `PYTHON_BASE` must be a 3.14 base (see "The base image") |
| Container "unhealthy" but the site answers | One of the three probes | `docker compose exec azura /opt/azura/venv/bin/python /opt/azura/bin/healthcheck.py` prints which one |
| `/files/...` returns 403 for a fresh upload | ownership on the media volume | `docker compose exec azura ls -ld /opt/azura/backend/files` should say `uwsgi www-data` with `2750` |
| `migrate` refused, "database unreachable after Ns" | `AZURA_DB_HOST`/`AZURA_DB_PORT` wrong, or the database is not up | Raise `AZURA_DB_WAIT`, or start the optional `--profile local-db` |
| Restore answers 500 `Backup restore was not successful!` | a `multiprocessing` child cannot start: Python 3.14's `forkserver` re-execs `sys.executable`, which inside uwsgi is the uwsgi binary (`invalid option -- 'B'` in the log). `docker/lib/sitecustomize.py` pins `fork` | Check the boot log for `azura-boot: multiprocessing start method forkserver -> fork`. If it is missing, `/opt/azura/lib` is not on `PYTHONPATH` and the shim is not running (`VALIDATION.md` §8.6) |
| A restore says `finished` but data is missing | `BackupService` **skips** rows whose serializer rejects them, by design, and only logs `event=restore_row_rejected` | `docker compose logs azura \| grep restore_row_rejected` after every restore. Known trigger: an account created with `manage createsuperuser` has an empty `name`, which the backup serializer refuses (`VALIDATION.md` §8.5) |
| Container restart-loops and the published port answers nothing, while `docker compose logs` repeats one `[entrypoint] FATAL` line | a precondition the entrypoint refuses to serve without - an incomplete certificate with `AZURA_TLS=on`, or the firewall modes above | Read the FATAL line: it names the file or variable. This is deliberate, and the state is "down", not "degraded" |


## The base image, and why it is not plain Debian

`python:3.14-slim-trixie` for both Python stages. Not `debian:trixie-slim`, whose Python is
3.13: `backend/requirements.txt` is pip-compiled for 3.14, and `cryptography==51.0.1`
publishes wheels for cp314 only - on 3.13 pip would fall back to the sdist and need a Rust
toolchain, which is a slow build at best and a mystery failure at worst. Checked on PyPI on
2026-12-27 for every binary dependency: `numpy`, `pandas`, `pillow`, `cffi`,
`psycopg-binary` and `cython` all ship cp314 manylinux wheels, and `uwsgi` ships nothing but
an sdist (hence `build-essential` in the builder only).

The rule that keeps the image working: the stage that builds the venv and the stage that runs
it must be the **same base**, because a venv is a symlink to an interpreter plus a
`pyvenv.cfg` naming its version. If you change `PYTHON_BASE`, change it once - compose passes
it to both.

## What has been checked, and what has not

**`VALIDATION.md` is the record.** Dated 2026-12-27, it replaces this section's old
"checked / not checked" list: what was measured on the validation host (commands and
observed outputs), the static-review findings that were fixed because of it (each with the
test that pins it), and the exact list of what remains unverified and why.

The short version: the image has been built, booted, load-tested and drained on this host —
including the request matrix (§3.1), the firewall from inside the Docker network (§4.3), all
four TLS modes (§5.1), the access-cookie gate mode (§6.1), the backup/restore drill through
the API and through `pg_dump` (§8.1), 228 000 gate decisions for log growth (§8.2) and the
signal matrix (§8.7). Two bugs found by running it and fixed here: the Python 3.14
multiprocessing default that broke every restore (§8.6), and the gate's log/exit behaviour
under client aborts and SIGTERM (§2.12). One bug found and reported rather than fixed,
because it belongs to `backend/`: a `createsuperuser` account has an empty `name`, which the
backup serializer refuses (§8.5).

```bash
python3 docker/tests/test_auth_gate.py        # 22/22: signature, exp, claims, alg=none,
                                              # cookie matching, fail-closed, loopback bind,
                                              # quiet client-abort log, SIGTERM exit 0
python3 docker/tests/test_nginx_renderer.py   # 14/14: both TLS modes, /nginx-live once per
                                              # server, placeholders, + the phase-order,
                                              # header-duplication and public-endpoint fixes
python3 docker/tests/test_cython_guard.py     #  3/3: the skip set is exactly
                                              # {scheduling/views.py}; drift-checked against
                                              # setup_scheduling.cython_blockers() in the venv
python3 docker/tests/test_firewall_modes.py   #  5/5: off needs AZURA_ALLOW_NO_FIREWALL=yes,
                                              # auto refuses without CAP_NET_ADMIN (real, on
                                              # this host), entrypoint mapping pinned
python3 docker/tests/test_boot_order.py       #  2/2: createcachetable before migrate - the
                                              # order a fresh database deadlocks without
python3 docker/tests/test_tls_mode.py         #  5/5: on/auto/off against the certificate file
                                              # set azura-tls.conf actually loads
python3 docker/tests/test_multiprocessing_start_method.py  #  8/8: the 3.14 default, the shim's
                                              # contract, the PYTHONPATH mechanism and the
                                              # Dockerfile that installs it
backend/.venv/bin/python -m pytest docker/tests -q   # 59 passed
bash -n docker/bin/entrypoint.sh docker/bin/firewall.sh
docker/cython/setup_scheduling.py list        # 12 compiled, 1 skipped, in the backend venv
```

`prompt-2-validation.md` (now under `prompts/`) has been executed as far as this machine
allows: its §7 decision is recorded as **option B** (the skip stays, the guard runs in the
build — see "What is and is not compiled" and `VALIDATION.md` §7), its §8 drills were run and
are written up in `VALIDATION.md` §8. What is left is `VALIDATION.md` §9: OCSP stapling on a
CA-issued certificate, the OTP login leg, a release that carries a migration, a day of real
traffic, and the three owner decisions (§7 option A, the `die-on-term` trade-off in §8.4, and
the `User.name` blank-ability in §8.5).

If one of those fails, the fix belongs in this directory and the comment that explains why
belongs next to it, and `VALIDATION.md` gets the measured output.
