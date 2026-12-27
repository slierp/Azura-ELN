# Prompt 02 — run the container: validating what could not be validated, and two decisions

`prompt.txt` is implemented: `docker/` now contains the three-stage image, the nginx policy
with its `auth_request` gate, the scheduler-only Cython pass, the entrypoint, the firewall,
the health check, compose, the env template and the README. What it has **not** done is run,
because the machine it was written on had no Docker daemon, no nginx binary, no
`CAP_NET_ADMIN` namespace and no certificates. Every claim in `docker/README.md` is therefore
either measured (and dated) or reasoned (and labelled as such).

This prompt is the gap-closing work, in the order that makes the later steps possible. Read
`docker/README.md` first, and treat its section "What has been checked, and what has not" as
the checklist this prompt empties.

## 0. How to work

* **Evidence, with a date.** When you verify something, write down the command and the
  observed output (version numbers, HTTP statuses, `nft` rules, cookie flags). "It works" is
  not a result. The README already models this for the Cython blocker and the PyPI wheel
  check; copy that.
* **Where a fix belongs.** nginx behaviour → `docker/conf/nginx/`; boot-time behaviour →
  `docker/bin/entrypoint.sh`; privileges, ports, volumes → `docker/docker-compose.yml`;
  gate and health Python → `docker/bin/`; the compile pass →
  `docker/cython/setup_scheduling.py`. Each area has a test file next to it
  (`docker/tests/`) — extend it, don't just fix the symptom.
* **Comment the why, not the what.** The existing files are written for someone who has to
  change them at 3 a.m.; match that.
* **Boundaries.** Do not touch the frozen `/api/` contract (`backend/docs/api/`), and do not
  edit anything under `backend/` — §7 in particular is a decision for the owner of that code
  and needs an explicit yes. The response protocol in `prompt.txt` (never end a turn without
  a tool call, verify before claiming, foreground + poll) still applies.

## 1. Build the image

```bash
cd docker
cp conf/azura.env.example .env          # fill the four required values
docker compose build 2>&1 | tee /tmp/azura-build.log
```

Acceptance, in the log:

1. `npm ci` for both projects, then both `npm run build`s finish within their budget
   (`angular.json` warns at 1.4 MB and errors at 1.7 MB initial for the frontend — a budget
   error fails the stage, and that is the build telling you something real).
2. The pip resolve installs on CPython 3.14 with no source build other than `uwsgi`. If
   `cryptography` or another binary dependency starts compiling, `PYTHON_BASE` and
   `backend/requirements.txt` have drifted apart; see README "The base image".
3. The Cython pass prints exactly one `[skip] ...` block naming `./scheduling/views.py` with
   its two line numbers, and `12` on the `.so` count line. More skips is a regression; zero
   skips means §7 has been done and the README must be updated with it.
4. `collectstatic` reports a file count, and the runtime image contains no
   `build-essential`, no node and no `.c` files: `docker run --rm azura-eln:local ls
   /opt/azura/backend/scheduling`.

Also record the image size and `docker history azura-eln:local | head -20`; a surprisingly
large layer is normally a cache that should have been removed in the same layer.

## 2. Boot and configuration acceptance

```bash
docker compose --profile local-db up -d
docker compose run --rm azura check                       # nginx -t + manage.py check --deploy
docker compose exec azura supervisorctl -c /etc/azura/supervisord.conf status
docker inspect --format '{{json .State.Health}}' $(docker compose ps -q azura)
docker compose exec azura nginx -V | tr ' ' '\n' | grep -E 'auth_request|http_v2|http_ssl'
docker compose exec azura supervisorctl --version
```

Acceptance:

* `nginx -t` says the configuration is valid **and** `nginx -V` lists
  `--with-http_auth_request_module`. The TLS server uses `http2 on;`, which needs nginx
  ≥ 1.25.1; if the Debian package is older, fix `azura-tls.conf`, not the base image.
* All three programs `RUNNING` after ~30 s, started in the order gate → uwsgi → nginx, and
  the container's health moves `starting → healthy` inside the 120 s start period. If it
  does not, `bin/healthcheck.py` names the failing probe — start there.
* `manage.py check --deploy` warnings: put each one in a short table (README or a new
  `docker/VALIDATION.md`) with the reason it is acceptable here. The HSTS, Secure-cookie and
  `X_FRAME_OPTIONS` ones are answered by nginx (`conf/nginx/snippets/azura-headers.conf`),
  and that reasoning belongs in writing because the next person will ask exactly this.
* uwsgi drops to the `uwsgi` user and the mule is up: `ps -o user,pid,ppid,cmd -C uwsgi`
  inside the container — four workers, one mule, none of them root.

## 3. The request matrix, in both TLS modes

The proxy is where a mistake hides, so test it as the boundary it is. Run the matrix in
`AZURA_TLS=off` first and then with a certificate (§5): two behaviours (`/nginx-live`,
ACME) differ by mode and one (`/files/`) depends on volume ownership. Use
`curl -sS -o /dev/null -D -` and record status codes plus the headers that matter.

| Request | Expected |
| --- | --- |
| `GET /nginx-live` | 200 `ok` in **both** modes, `Cache-Control: no-store`, never redirected |
| `GET /.well-known/acme-challenge/x` with the file present | 200 in both modes, `text/plain` |
| `GET /` with no cookie | 302 to `/portal/` (gate refused → `@portal_login`) |
| `GET /portal/`, `GET /portal/<locale>/login` | 200, HTML, `Cache-Control: no-store` |
| `GET /<locale>/` with no cookie | 302 to `/portal/` |
| `GET /en/<hashed>.js` with no cookie | 302 to `/portal/` — hashed assets are gated as well |
| `GET /static/rest_framework/css/bootstrap.min.css` | 200 public, `max-age=2592000, immutable` |
| `GET /files/<real upload>` with no cookie | refused, never 200 |
| The nine public API endpoints (`login`, `login-otp`, `auto-login`, `register`, `activate`, `verify`, `reset-request`, `reset-password`, `ical-feed`) | reach Django: a DRF 400/401/200, **not** the gate's body |
| `GET /backend/api/resources` with no cookie | 401 with body `{"detail": ["Login credentials expired or not accepted!"]}` — the old host's `ErrorDocument` text, kept deliberately |
| `GET /backend/healthz` | 200 public, `no-store` |
| `GET /backend/api/ical-feed/<token>` | 200 on its own token, no session |
| `GET /.git/config`, `GET /some/dotfile` | 403 |
| A prerendered deep link, e.g. `/<locale>/...` | 200 from its `index.html`; a client-route deep link falls back to `/<locale>/index.html` |
| A `POST` above `client_max_body_size` | 413 from nginx, not a worker timeout |
| `HEAD`/`OPTIONS` on the API | whatever DRF does, and not a 500 from the proxy |

Also verify, and fix in `conf/nginx/` if wrong:

* **Fail closed, observably.** `supervisorctl stop gate`, then request a gated path: it must
  be 500 (the `auth_request` upstream is refused), never 200; public paths must still work.
  Restart the gate and confirm recovery. Record the actual status nginx chooses.
* **The rewrite is what you think it is.** `location /backend/ { proxy_pass
  http://azura_backend/; }` strips `/backend`, so Django must receive `/api/...`. Prove it
  with a route that answers distinctly, and check absolute-URL generation (activation e-mails
  use `AZURA_DOMAIN`) rather than assuming.
* **No header applied twice.** Django sends `X-Frame-Options`/`Vary`; nginx adds CSP and
  HSTS. Look for a doubled `Vary: Cookie` or two CSP headers on one response.
* **Nothing leaks.** An nginx 404 and a Django 500 must not reveal versions or paths; confirm
  `server_tokens off` took effect and that the debug page is genuinely impossible.
* Extend `docker/tests/test_nginx_renderer.py` for anything structural you change — the
  `/nginx-live` once-per-server rule is already asserted; keep it and add to it.

## 4. The firewall, including the negative cases

```bash
docker compose exec azura nft list ruleset | tee /tmp/azura-nft.txt
```

* The ruleset contains: default drop on input (both families), loopback accepted,
  established/related accepted, `AZURA_LISTEN_PORTS` accepted with the rate limit, and the
  rule that drops a packet arriving on a non-loopback interface while addressed to
  `127.0.0.0/8`.
* Prove the last one is not decorative: from the host, or from a second container that shares
  the network namespace, attempt `nc -z 127.0.0.1 8000` and `nc -z 127.0.0.1 8124` in a way
  that arrives on `eth0`. It must be unreachable from outside while both still answer from
  inside (the health check is the inside proof). If the rule does not fire, say so in the
  README rather than letting "loopback only" read as a guarantee.
* Ports that are not published are refused from outside; IPv6 behaves like IPv4; the rate
  limit engages under a connection flood (`ab -c 200` or `nc` loop) without breaking a normal
  browsing session — record the number that triggered it.
* Capability behaviour: `AZURA_FIREWALL=auto` must **refuse to start** without
  `CAP_NET_ADMIN`; `on` must warn and continue; `off` must refuse unless
  `AZURA_ALLOW_NO_FIREWALL=yes`. Test by removing the capability from compose temporarily.
* Egress is untouched by design: database, SMTP and any scheduler integration still reach
  out. If the host policy is where egress belongs, write that down in the README's firewall
  section instead of leaving it implied.


## 5. Certificates, in the order that avoids the chicken and the egg

```bash
docker volume ls | grep azura_            # the real names, not the ones README guesses
docker run --rm -v <letsencrypt-volume>:/etc/letsencrypt -v <webroot-volume>:/var/www/certbot \
  certbot/certbot certonly --webroot -w /var/www/certbot -d <host> \
  -m <admin e-mail> --agree-tos --test-cert --rsa-key-size 3072
```

* Check the volume names the README prints (`azura_letsencrypt`, `azura_certbot-webroot`)
  against `docker volume ls` and correct the README if compose prefixes them differently.
  Renewal instructions that name a volume that does not exist are worse than none.
* Walk the `auto` → `on` transition deliberately: boot with nothing (plain HTTP), issue,
  recreate with `AZURA_TLS=on`, and confirm `20-azura-tls.conf` appeared in `/run/nginx`
  while the port-80 server now carries `/nginx-live` plus `location / { return 308 ... }`.
* `openssl s_client -connect <host>:443 -servername <host> -status </dev/null` — is OCSP
  stapled? Debian's nginx needs a `resolver` for the responder in some networks; if stapling
  is silently off, add `resolver` to `azura-tls.conf` with a comment explaining the measured
  reason, or turn `ssl_stapling` off rather than shipping a directive that does nothing.
* HSTS: present over https with the configured max-age, absent over plain http (that is what
  the `$ssl_protocol` map is for). Confirm the redirect keeps the method by POSTing to a
  public endpoint through port 80.
* Renewal: run `certbot renew --dry-run`, then the real thing plus
  `supervisorctl -c /etc/azura/supervisord.conf signal HUP nginx`, and prove the reload
  served the new certificate (`openssl s_client ... | openssl x509 -noout -serial -dates`
  before and after).

## 6. The authenticated session, end to end

This is the one test that exercises the whole chain — portal, cookie, gate, uwsgi, Django —
and the first place a `Secure`/`SameSite`/proxy assumption breaks. Do it over **https**:
`settings/prod.py:61-62` sets `SESSION_COOKIE_SECURE` and `CSRF_COOKIE_SECURE`
unconditionally, so on plain http the browser discards the session cookie and login appears
to succeed and then bounces. If a plain-HTTP smoke test of login is wanted, it is a
`backend/` settings change, which §0 forbids; do not work around it in nginx.

With `curl -c jar -b jar` (or a browser dev tools session), verify and record:

1. `POST /backend/api/login` → 200, and the cookie set: names, `Secure`, `HttpOnly`,
   `SameSite`, and whether the second access cookie appears.
2. `GET /<locale>/` with that jar → 200, not 302: the gate accepted the JWT.
3. `GET /backend/api/<something real>` with the jar → 200 (so the rewrite, the session and
   the privilege claims all line up).
4. The OTP step (`/backend/api/login-otp`) and the logout step, each with their status.
5. A `POST` through the proxy with a CSRF token → not 403 for the wrong reason (the
   `Origin`/`Referer` check runs against `AZURA_ALLOWED_HOSTS`).
6. **Both** gate configurations: `AZURA_ACCESS_COOKIE_VALUES` empty (gate checks the signed
   session only) and filled with the three `AZURA_COOKIE_VALUE*` strings (the old Apache
   parity: a request carrying the session but not the access cookie is refused). State in
   the README which one this deployment runs and why.
7. A forged cookie (any payload, wrong signature) and an expired one → both refused, and
   refused **without** reaching Django (confirm in the uwsgi/Django log, and confirm the gate
   never logs cookie values).
8. Under load: `ab`/`hey` the gated path for a minute. The gate is one single-threaded
   process (`conf/supervisord.conf`); if it becomes the bottleneck, the fix is a measured
   number of processes plus `keepalive`, and the number belongs in the README.

Then update the README's "What gets authorised in front of Django" section with the measured
status codes, and cross-check `backend/docs/auth-flows.md` — if the container changes what
that document claims, say so there rather than letting the two drift.

## 7. The scheduler module that is not compiled — an owner decision, not a deployment fix

Measured 2026-12-27 with the versions the image installs: `scheduling/views.py` is the one
module of 13 that Cython 3.3.2 refuses, because two of its `except` clauses unpack a starred
expression (PEP 654, legal in CPython since 3.11):

```python
except (KeyError, ToolItem.DoesNotExist, WaitItem.DoesNotExist, *LOOKUP_ERRORS):   # 588, 672
```

The build already degrades loudly — `[skip]` on stderr, the `.py` kept on disk, exit 0 — so
the deployment works today. Choose one of these, explicitly, and write the choice where
people will find it:

* **A. Refactor, with approval.** Hoist the tuple to a module-level constant
  (`_LOOKUP_TYPES = (KeyError, *LOOKUP_ERRORS)`) and name the constant in both clauses;
  resolve `ToolItem`/`WaitItem` lazily if they cannot be named at import time. Both sites are
  error paths, which is precisely what a suite tends not to cover — so add tests that reach
  them **before** the change, not after. Acceptance: the build log has no `[skip]`, the count
  line reads `13`, the scheduler's own tests pass, and no `/api/` response changes. Ask the
  owner of `backend/scheduling/` first; this is their code, not the deployment's.
* **B. Leave it, and make the exception auditable.** Then the work is a guard: extend
  `docker/tests/` with a test asserting that the skipped set is **exactly**
  `{scheduling.views}` and that every other module in the app has a `.so`. A future star-tuple
  elsewhere then fails the build loudly instead of quietly compiling less than was asked for.

Either way, the README section "What is and is not compiled" must end up describing reality,
with the date of the measurement.

## 8. Operations that are only half-written

* **Backups.** The README currently says "backing this deployment up means the files volume
  plus a `pg_dump`", which is true and incomplete. Find out how archives under
  `files/backups/` are actually produced in this codebase (the API, the mule, a management
  command — the answer is in `backend/docs/backup-subsystem.md`,
  `backup-rotation.md` and the code, not in the README) and write the container recipe:
  the host-side schedule, whether it calls `docker compose exec` or `run`, where the
  encrypted archives land, how the rotation window in `backup-rotation.md` is honoured, and
  how `AZURA_BACKUP_ENCRYPTION_KEY` / `..._VERSIONS` behave across a key rotation. Then do a
  **restore drill** onto a scratch volume and write down the timings; a backup nobody has
  restored is a hope.
* **Log growth.** `azura.log` rotates inside the `azura-logs` volume and stdout is capped by
  compose; confirm over a day of real traffic that neither grows without bound, and record
  what `docker compose logs` retains.
* **Upgrade and rollback.** Write the exact sequence for a release that includes a migration:
  build → `AZURA_AUTO_MIGRATE=off` + `manage migrate` in the release job → recreate →
  verify → and the rollback path when the migration was not reversible. `backend/docs/`
  already has a migration runbook; link it rather than repeating it.
* **A watchable failure.** Confirm that `docker stop` stops gate, uwsgi and nginx in a sane
  order within `stop_grace_period`, that a mule job mid-flight is not SIGKILLed (uwsgi has
  `worker-reload-mercy = 300`; if 75 s is too short, raise the number and say why), and that
  `restart: unless-stopped` brings the container back after a `kill -9` of supervisord.

## 9. Deliverables

1. A dated `docker/VALIDATION.md` (or a README rewrite of the same name) with the commands,
   versions and observed outputs for §1–§6 — replacing "What has been checked, and what has
   not" rather than sitting next to it.
2. Fixes in `docker/`, each with the comment that explains why, and tests extended in
   `docker/tests/` (`python3 -m pytest docker/tests` green, plus the standalone runners,
   which are how these run in the image).
3. README and `conf/azura.env.example` updated so that they describe what this deployment
   actually does — TLS mode, gate configuration, ports, volume names.
4. A decision recorded for §7, with the guard test in place either way.
5. Anything still unverified written down **with the reason it is unverified**, so the next
   person inherits a question and not a false assurance.

Commit per area, matching the repository's style (`feat(docker): …`, `fix(docker): …`,
`docs(docker): …`), and put the measured evidence in the commit message when the change is a
behavioural one.

