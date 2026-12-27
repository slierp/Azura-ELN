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
| `conf/azura.env.example` | every setting the container reads, with why; copy to `.env` |
| `conf/uwsgi.ini` | four workers, one mule, `uid = uwsgi`, `127.0.0.1:8000` (from `old/apps_uwsgi/uwsgi.ini`) |
| `conf/supervisord.conf` | starts gate, then uwsgi, then nginx; all logs to stdout |
| `conf/nginx/nginx.conf` | top of the nginx config; pid, logs and temp paths under `/run` for a read-only root |
| `conf/nginx/azura.conf` | upstreams, the maps, the port-80 server; template |
| `conf/nginx/azura-tls.conf` | the port-443 server; rendered only when a certificate exists |
| `conf/nginx/snippets/azura-site.conf` | the actual routing and gating policy |
| `conf/nginx/snippets/azura-headers.conf` | CSP, HSTS, the rest of the response headers |
| `conf/nginx/snippets/azura-proxy.conf` | the shared proxy header/timeout set |
| `bin/entrypoint.sh` | validate env, render nginx config into `/run`, firewall, migrate, exec supervisord |
| `bin/auth_gate.py` | the `auth_request` service; stdlib + PyJWT only |
| `bin/firewall.sh` | nftables default-deny input policy |
| `bin/healthcheck.py` | the three loopback probes `HEALTHCHECK` runs |
| `cython/setup_scheduling.py` | the scheduler-only Cython build; see "What is compiled" |
| `tests/test_auth_gate.py` | gate tests: signature, expiry, claims, cookie matching, fail-closed |
| `tests/test_nginx_renderer.py` | tests for the entrypoint's config renderer: both TLS modes, the `/nginx-live` rule, placeholder handling |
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
touches the running services.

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
  `docker compose run --rm azura manage migrate` from the release job, then recreate.
* `supervisorctl restart nginx` **stops** the proxy and starts a new one; for a reload use

## Troubleshooting

| Symptom | Where it comes from | What to do |
| --- | --- | --- |
| Exits with `AZURA_... is not set` | `validate_env`, matching the way `settings/prod.py` refuses to guess | Fill it in `.env`; `conf/azura.env.example` says what each one is for |
| `AZURA_TLS=on but .../fullchain.pem does not exist` | `tls_mode()` | Run certbot against the shared volume (see "Certificates"), or set `AZURA_TLS=auto` while you sort it out |
| Every request 400 with "Invalid HTTP_HOST header" | nginx matched, Django did not | Put the same name in `AZURA_ALLOWED_HOSTS` as in `AZURA_SERVER_NAMES` |
| Every gated path 500, `/portal/` fine | `auth_request` failed closed: the gate is down or refused its config | `supervisorctl status gate`, then `docker compose logs azura \| grep -i gate` - a missing `AZURA_SECRET_KEY` is the usual reason and the gate says so |
| Loop works, https does not; browser bounces to an https URL | Django's `SECURE_SSL_REDIRECT` on a plaintext hop | Either give the container a certificate, or set `AZURA_SECURE_SSL_REDIRECT=off` and keep `AZURA_SECURE_PROXY_SSL_HEADER` |
| Login answers 200, then the portal bounces straight back | `SESSION_COOKIE_SECURE`/`CSRF_COOKIE_SECURE` are unconditional in `settings/prod.py:61-62`: a browser on plain http drops the session cookie | Serve the site over https (own certificate, or TLS terminated on the host with `AZURA_SECURE_PROXY_SSL_HEADER`). There is no env knob for this and there should not be |
| `docker compose build` fails compiling uwsgi | uwsgi publishes no wheels | The `backend` stage needs `build-essential`; it is there - if you trimmed it, that is the failure |
| Build aborts with a Rust error on `cryptography` | wrong interpreter, so pip reached for the sdist | `PYTHON_BASE` must be a 3.14 base (see "The base image") |
| Container "unhealthy" but the site answers | One of the three probes | `docker compose exec azura /opt/azura/venv/bin/python /opt/azura/bin/healthcheck.py` prints which one |
| `/files/...` returns 403 for a fresh upload | ownership on the media volume | `docker compose exec azura ls -ld /opt/azura/backend/files` should say `uwsgi www-data` with `2750` |
| `migrate` refused, "database unreachable after Ns" | `AZURA_DB_HOST`/`AZURA_DB_PORT` wrong, or the database is not up | Raise `AZURA_DB_WAIT`, or start the optional `--profile local-db` |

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

Checked on the development host (no Docker daemon, so nothing was built or run here):

```bash
python3 docker/tests/test_auth_gate.py        # 17 tests: signature, exp, claims, alg=none,
                                              # cookie matching, fail-closed, loopback bind
python3 docker/tests/test_nginx_renderer.py   #  8 tests: both TLS modes rendered, the
                                              # /nginx-live location exactly once per server,
                                              # unknown/empty placeholders abort
bash -n docker/bin/entrypoint.sh docker/bin/firewall.sh
python3 -c "import yaml,sys; yaml.safe_load(open('docker/docker-compose.yml'))"
docker/cython/setup_scheduling.py list        # 12 compiled, 1 skipped, in the backend venv
```

Not checked, and worth doing on a machine with Docker before this goes anywhere real:

1. `docker compose build` - the node build, the pip resolve on 3.14, the Cython pass, and
   collectstatic have only been reasoned about, not executed.
2. `docker compose run --rm azura check`, which runs `nginx -t` against the rendered config.
   There is no nginx binary on this host, so the templates have been checked for structure
   and for the duplicate-location trap, not validated by nginx itself.
3. The firewall: needs `CAP_NET_ADMIN` in a real network namespace.
4. Certificate issuance and renewal against Let's Encrypt (staging first: add
   `--test-cert`).
5. An authenticated browser session end to end - the portal login, the cookie the frontend
   sets, and an API call through the gate. The path through nginx is where a mistake would
   hide.

If one of those fails, the fix belongs in this directory and the comment that explains why
belongs next to it.

The follow-up work - including the two decisions that need the owner (the `views.py` refactor
in "What is and is not compiled", and how backups are scheduled around a container) - is
written up as `prompt-2-validation.md` in this directory.

  `supervisorctl -c /etc/azura/supervisord.conf signal HUP nginx`.
