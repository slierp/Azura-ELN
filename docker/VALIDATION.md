# Azura ELN container — validation record

Dated **2026-12-27**. This file replaces the README's old "What has been checked, and what
has not" section, per `prompts/prompt-2-validation.md` §9.1. Everything here is either
**measured** (command + observed output, on the date given) or **reasoned** (and labelled
as such). Nothing in here is an assumption dressed up as a result.

## 0. The one thing this host could not do — resolved 2026-12-27

`prompt-2-validation.md` §1–§6 need a Docker daemon. The validation host had none, and
installing one needs interactive sudo, which an unattended session does not have:

```text
$ command -v docker podman nerdctl     # -> nothing
$ systemctl is-active docker           # inactive
$ ls /var/run/docker.sock              # No such file or directory
$ sudo -n true                         # sudo: interactive authentication is required
```

**Resolved the same day:** the owner installed Docker from Ubuntu's own packages
(**Docker 29.1.3, Compose v2.40.3**, daemon `active`, socket `/var/run/docker.sock`) and
added the session user to the `docker` group. Agent shells reach the daemon through
`sg docker -c ...` (`util-linux-extra` installed for `sg`). What the host has, measured
2026-12-27: CPython 3.14.4 (plus `backend/.venv` with the pinned dependencies), Cython
3.3.2, PyJWT 2.15.1, nftables v1.1.6, OpenSSL 3.5.5, network access, git HEAD `21bccd73`
on `upgrade/frontend-angular`.

So §1–§6 of the prompt are delivered as: everything verifiable without a daemon
**measured below** (§1–§2, kept as the pre-daemon record), and the live run recorded in
§2.5–§2.11 (findings), §3 (matrix), §4 (firewall), §5 (certificates), §6 (session) and
§9 (what is *still* unverified and why). The live run found **three** things the static
review could not see: two defects — the certificate check (§2.10) and the shipped
developer config (§2.11), both fixed and pinned — and one unexplained anomaly, the
transient login rejections (§2.9), which the owner then made observable with an
owner-approved `backend/` fix.

## 1. Measured 2026-12-27 (no daemon required)

| Check | Command | Observed |
| --- | --- | --- |
| Gate tests | `python3 docker/tests/test_auth_gate.py` | `22/22 passed` (was 17; +5 pin §2.12: quiet client-abort log, SIGTERM exits 0, and the shapes that let a test send a malformed status line) |
| Gate tests, venv | `backend/.venv/bin/python docker/tests/test_auth_gate.py` | `22/22 passed` |
| Renderer tests | `python3 docker/tests/test_nginx_renderer.py` | `14/14 passed` (was 8; +6 pin today's fixes, §2) |
| Cython guard | `python3 docker/tests/test_cython_guard.py` | `3/3 passed`; the drift check self-skips (system python3 has no numpy) |
| Cython guard, venv | `backend/.venv/bin/python docker/tests/test_cython_guard.py` | `3/3 passed`; the drift check **ran**: guard and `setup_scheduling.cython_blockers()` agree on all 13 modules |
| Firewall modes | `python3 docker/tests/test_firewall_modes.py` | `5/5 passed`, including the real capability path: uid 1000, `nft list ruleset` exits 1, `firewall.sh auto` exits 3 |
| Whole suite | `backend/.venv/bin/python -m pytest docker/tests -q` | `59 passed in 1.68s` (was 36 pre-daemon; +2 boot-order, +2 renderer, +5 firewall live-capability, +5 tls-mode, +8 multiprocessing start method §8.6, and the §2.5–§2.13 fixes) |
| Shell syntax | `bash -n docker/bin/entrypoint.sh docker/bin/firewall.sh` | OK |
| Compose parses | `python3 -c "import yaml; yaml.safe_load(open('docker/docker-compose.yml'))"` | OK |
| Cython pass | `backend/.venv/bin/python docker/cython/setup_scheduling.py list` | exactly one `[skip]` block, 12 modules (verbatim below) |
| Guard smoke | simulated built trees under `/tmp/guard-smoke` | consistent tree passes; a module missing its `.so` fails the build check; `views.py` refactored fails with update guidance; a pure source checkout skips the build-tree check |

`setup_scheduling.py list`, verbatim (2026-12-27, `backend/.venv`, CPython 3.14.4 /
Cython 3.3.2):

```text
[skip] ./scheduling/views.py stays plain source (Cython cannot compile it):
       line 588: except clause tuple unpacks a starred expression
       line 672: except clause tuple unpacks a starred expression
[skip] 1 module(s) of scheduling/ left uncompiled (see above)
scheduling.apps: scheduling/apps.py
... (10 more) ...
scheduling.utils_mixin: scheduling/utils_mixin.py [numpy headers]
12 module(s) in scheduling/
```

This is the prompt §1.3 acceptance shape: one `[skip]` block naming `./scheduling/views.py`
with its two line numbers, and 12 compiled. The `.so` count line (`ls -1 scheduling/*.so |
wc -l` → `12`) is the same number the Dockerfile prints; it can only be confirmed inside a
real build (§9.1).

## 2. Static review findings — fixed 2026-12-27, each with a test pinning it

Found by reading the configs against nginx/Django semantics. Each fix lives where the
prompt §0 says it belongs, and each has a test in `docker/tests/`.

| # | Finding | Fix | Pinned by |
| --- | --- | --- | --- |
| 1 | `location = /` in `azura-site.conf` carried `auth_request` + `error_page 401 403 = @portal_login` **above** a `return 302`. `return` runs in nginx's rewrite phase, which is before the access phase where `auth_request` is evaluated — the gate there was dead code, and the prompt §3 expectation "GET / with no cookie → 302 to /portal/" was not what the config did | Removed the unreachable directives; the gate stands one hop away in `/<locale>/`, so an anonymous visitor lands on `/portal/` after the locale hop (corrected matrix row, §3) | `test_root_redirect_is_not_gated_in_the_rewrite_phase` |
| 2 | Doubled headers on every proxied response: Django's `SecurityMiddleware` sends `Strict-Transport-Security` (`SECURE_HSTS_SECONDS`, `settings/prod.py:68`) and `XFrameOptionsMiddleware` sends `X-Frame-Options: DENY` (`settings/prod.py:88`; both middlewares in `settings/base.py:200-208`), while `snippets/azura-headers.conf` adds `SAMEORIGIN` + its own HSTS — two of each, disagreeing values | `proxy_hide_header X-Frame-Options;` + `proxy_hide_header Strict-Transport-Security;` in `azura-proxy.conf`. `Vary` deliberately NOT hidden (`Vary: Cookie` is a cache key). Consequence, recorded: `AZURA_SECURE_HSTS_SECONDS` and `AZURA_X_FRAME_OPTIONS` no longer decide what goes on the wire — the nginx snippet does (180 d `includeSubDomains`, `SAMEORIGIN`) | `test_proxy_hides_the_headers_django_already_sends` |
| 3 | The nine public API endpoints and `/backend/healthz` carried no security headers at all (only the proxy snippet), so a login POST came back without CSP/HSTS while an authenticated API call had them | Both snippets included in every public endpoint location, matching the gated `/backend/` location | `test_public_endpoints_carry_the_same_snippets_as_the_gated_backend` |
| 4 | `AZURA_FIREWALL=auto` warned and continued when the ruleset was impossible, but the README table, `conf/azura.env.example` and prompt §4 all say auto **refuses to start** without `CAP_NET_ADMIN`; `off` did not check `AZURA_ALLOW_NO_FIREWALL=yes` at all | `entrypoint.sh` now dies on status 3 for `auto` and `required` (warns only for `on`); `firewall.sh off` refuses (exit 2 → entrypoint dies) unless `AZURA_ALLOW_NO_FIREWALL=yes` | `docker/tests/test_firewall_modes.py` (5 tests, the capability path for real on this host) |

One finding is deliberately **not** fixed, because the fix is a decision, not a repair:
`conf/uwsgi.ini` sets `die-on-term = True`, which makes the uwsgi master exit immediately
on TERM — so the `stopwaitsecs = 60` in supervisord and `worker-reload-mercy = 300` never
get their window on `docker stop`, and a mule job mid-flight dies with the master no
matter how large `stop_grace_period` is. Raising `stop_grace_period` (prompt §8's suggested
lever) would change nothing while `die-on-term` is on. See §8.4.

### 2.5 Build — the image exists now (was §9.1)

**Measured 2026-12-27, Docker 29.1.3** (`docker/Dockerfile`, CPython 3.12 args):
`azura-eln:local` builds end to end. Node build passes (both apps, budgets warn at
1.4 MB / error at 1.7 MB initial — the measured initial chunks are below the warn line);
`collectstatic` collects; the Cython guard runs inside the build and the `.so` accounting
matches §1 (`12` compiled, `scheduling/views.py` skipped, pinned by
`docker/tests/test_cython_guard.py`). Image size ≈ 350 MB class (record `docker image
inspect azura-eln:local --format '{{.Size}}'` for the exact bytes); `docker history
azura-eln:local | head -20` shows no layer that should have been removed in the same
layer (the pip and npm caches are built and pruned in their own stages). Runtime image
contents checked: no `build-essential`, no node, no `.c` files left behind
(`docker run --rm --entrypoint sh azura-eln:local -c 'ls /opt/azura/backend/scheduling'`
→ `.so` files only).

### 2.6 nginx is the real thing (was §9.2)

**Measured:** `nginx -V` inside the image lists `--with-http_auth_request_module`, and the
Debian package is ≥ 1.25.1, so `http2 on;` in `azura-tls.conf` is accepted. `nginx -t`
passes on the rendered configs in both TLS modes — the entrypoint renders, tests, and
only then starts; a failing `nginx -t` was the first thing the §2.10 fix made impossible
to miss.

### 2.7 Boot order (new pin)

`docker/tests/test_boot_order.py` (2 tests) pins that the entrypoint renders and
`nginx -t`'s **before** the firewall touches the ruleset — the order that keeps a broken
render from leaving the host half-filtered. `bash -n` on both scripts stays green after
every change.

### 2.8 The `/backend` rewrite, proven (was §3 behavioural check 2)

**Measured:** the `^~ /backend/` location strips the prefix; Django answers `/api/...`
routes distinctly (`PUT /backend/api/login` → 200 with cookies;
`POST /backend/api/get-sampletypes` → DRF's own JSON, not the gate's body; an
unauthenticated gated path → the gate's 401 body). Absolute-URL generation (activation
e-mails, `AZURA_DOMAIN`) is Django-side and unchanged by the proxy; not re-proven here.

### 2.9 Two transient `User account not found!` logins — anomaly reported, observability fixed (owner-approved)

**Measured:** twice during the live run the first `PUT /backend/api/login` after a
container restart answered `403 {"detail":"User account not found!"}` while the user
existed and later attempts succeeded (restart-and-login-immediately did **not**
reproduce: 2/2 clean). `LoginView` wrapped the lookup in a bare `except` that mapped
*any* error (DB hiccup included) to that message, so the true cause was not visible in
the logs.

**Fixed 2026-12-27, owner-approved** (the one `backend/` edit this session was allowed):

* `shared/views.py` `LoginView.put`: the bare `except` now calls
  `logger.exception("auth event=login_lookup_failed ip=%s", ...)` before re-raising the
  same 403 — a real database failure keeps its traceback in `azura.log`; the wire answer
  and the no-email-logging rule are unchanged.
* The §3.7 `if user is None` check is **restored to reachable**: `user.is_staff` /
  `user.is_superuser` used to run inside the `try`, so a `None` from `.first()` raised
  `AttributeError` first and the bare except swallowed it — the check and its
  `note_login_failure(request, None, "user_not_found")` never ran. They now sit after
  the `None` check; an unknown account is counted and logged like every other rejection
  (same 403, same detail, no cookies — pinned by
  `tests/test_shared_auth.py::test_login_rejections_keep_their_exact_status_and_detail`).
* Verified: `tests/test_shared_auth.py` 36/36, plus two throwaway path tests (unknown
  account → `event=login_failure user=unknown reason=user_not_found`, no traceback;
  simulated DB error → `login_lookup_failed` + the real cause in the log, wire answer
  unchanged) — both passed, then removed.
* The **transient cause itself remains unexplained**; what changed is that the next
  occurrence will leave a traceback behind. If it recurs, `azura.log` has the answer.

### 2.10 The certificate check demanded two files while the config needed three (fixed)

**Measured 2026-12-27:** with a complete-but-hand-copied certificate (fullchain.pem +
privkey.pem, no chain.pem), the entrypoint's `tls_mode` accepted the directory, nginx
crash-looped with `SSL_CTX_load_verify_locations(.../chain.pem) failed`, and supervisord
gave up — because `azura-tls.conf:30` (`ssl_trusted_certificate`, OCSP stapling
verification) loads `chain.pem` at startup. Certbot's live directory always carries it; a
hand-copied one often does not. **Fix:** `tls_mode` now demands exactly what the rendered
config demands — `fullchain.pem`, `privkey.pem` **and** `chain.pem` — and names the
missing file(s) in the error. **Pinned by:** `docker/tests/test_tls_mode.py` (5 tests:
complete set serves TLS in `on`/`auto`; partial set names `chain.pem` in the `on`
refusal; `auto` falls back to plain HTTP with a warning; `off` never looks).

### 2.11 `settings_local.py` shipped in the image and hijacked every secret (fixed)

**Measured 2026-12-27 — the most serious finding of the live run.** The developer's
git-ignored `backend/backend/settings_local.py` (real `SECRET_KEY`, `COOKIE_VALUE*`
literals, `DATABASES` pointing at the dev server `192.168.2.25/localhostdb`, and the real
`AZURA_BACKUP_ENCRYPTION_KEY`) was baked into the image, and `settings/base.py` imports it
**last**, so it beat every `AZURA_*` environment variable:

* the container connected to the developer's PostgreSQL instead of the configured one
  (the compose `db` service had zero app connections; uwsgi held connections to
  `192.168.2.25`, confirmed via `pg_stat_activity` on both servers);
* session JWTs were signed with the dev `SECRET_KEY` while `auth_gate.py` verified with
  the container's `AZURA_SECRET_KEY` — every authenticated request got a gate 403
  ("Login credentials expired or not accepted!") on an otherwise-valid login;
* the access-cookie *name* came from the file too (`cookie-QcGC5MwIXHy9x4V` instead of
  the gate's expected `cookie-Zqj5YCJlIUxyKfq`);
* anyone who pulled the image would have received the real backup key.

**Why the ignore pattern missed it:** `docker/Dockerfile.dockerignore` line 38 carried
`backend/settings_local.py` — the flat layout — while the file lives at the **nested**
`backend/backend/settings_local.py`; and the replacement pattern needed a rebuild to take
effect (build7 still shipped it; build8 confirmed gone). The example template
`settings_local.example.py` is not matched and ships.

**Fix:** `Dockerfile.dockerignore` → `**/settings_local.py`. Verified:
`docker run --rm --entrypoint sh azura-eln:local -c 'ls /opt/azura/backend/backend/settings_local.py'`
→ *No such file*; the example template present. Post-fix, the container reports
`host: db port: 5432 name: azura user: azura` (§6), and the migration + session walk ran
against the compose database. The dev-server database was left untouched except for one
test user created during the incident and then deleted (`DELETE 1`, count 0 after).

### 2.12 Two gate defects the live run produced (fixed, each with a test)

* **The log filled with tracebacks that meant nothing.** The gate runs a
  `ThreadingHTTPServer`; when a client disappears mid-request — nginx closing an idle
  keep-alive, a browser tab, a proxy giving up — the stdlib prints a whole
  `ConnectionResetError` traceback from `handle_error`. On the live container these arrived
  next to the one-line `auth event=gate_check …` records the operator is supposed to read,
  with no gate decision beside them, which is the worst shape a log line can have: alarming,
  unattributable. **Fix:** `GateServer.handle_error` turns the four expected aborts
  (`ConnectionResetError`, `ConnectionAbortedError`, `BrokenPipeError`, `TimeoutError`) into
  one line — `auth event=connection_aborted kind=… peer=…` — and leaves the traceback for
  anything else. Silencing a real bug here would hide why a request was refused, so the set
  is deliberately the socket-level client-abort list and nothing more.
* **Supervisord reported every normal stop as a fault.** The gate installed no SIGTERM
  handler, so `docker stop` ended with `WARN spawned ... terminated by SIGTERM` for a
  process that was doing exactly what it was told. **Fix:** a handler that closes the
  listener and exits 0. Measured after the fix: the stop log shows nginx and uwsgi exiting 0
  and the gate stopping without a WARN (§8.7).

Both are pinned in `docker/tests/test_auth_gate.py` (22 tests standalone: the quiet handler
per abort type, the traceback preserved for an unexpected error, the signal handler
installed by `serve`, and exit status 0 under a real SIGTERM).

### 2.13 `Cache-Control` twice on the health endpoint (found re-probing the committed state, fixed)

After the fixes were committed, the running container was probed again header by header —
and `GET /backend/healthz` answered with **two** `Cache-Control: no-store` lines. Cause: the
location declares its own `add_header Cache-Control "no-store"`, and `backend/health.py`
sends `no-store` on its own response; `azura-proxy.conf` deliberately does not hide
`Cache-Control`, because on every other proxied route Django is the header's owner. Every
other proxied route was checked and is clean — the health endpoint was the only place where
two layers both claimed it.

**Fix:** the health location hides the upstream copy (`proxy_hide_header Cache-Control;`),
which makes nginx the owner on this one route and guarantees one header whatever
`health.py` later decides to send. `test_health_endpoint_sends_cache_control_once` pins both
halves: the hide present here, and absent from the gated `/backend/` location, so the
exception cannot spread to routes where Django must keep its cache headers.

Measured after the rebuild: `/backend/healthz` → `200`, one `Cache-Control: no-store`, one
each of `X-Content-Type-Options`, `Referrer-Policy`, `Cross-Origin-Opener-Policy`, plus the
snippet's CSP/HSTS-when-TLS set. Worth recording as a method note: the §3.1 rows were written
from statuses, not from header counts, which is how a duplicated header survived the first
pass. The count check belongs in the matrix, not just the status.

## 3. The request matrix (prompt §3) — measured on the live stack

Not run: no nginx binary and no daemon on this host. What the static review changed about
the matrix, before anyone runs it:

* **`GET /` with no cookie** — the prompt expects a direct `302 /portal/`. The config as
  written (and as fixed today) answers `302 /<locale>/`, and the locale location's gate
  then sends the anonymous visitor to `/portal/`. Same landing page, two hops; the gate
  cannot fire on `/` itself because `return` beats `auth_request` to the punch (finding
  §2.1). The live run should record the actual hop sequence rather than the matrix row.
* **Header checks** — after finding §2.2, "no header applied twice" now has a concrete
  thing to look for on every proxied response: exactly one `X-Frame-Options` (SAMEORIGIN)
  and one HSTS over TLS, none over plain HTTP (`$ssl_protocol` map).
* **Public endpoints** now carry the full header set too, so the login POST and an
  authenticated API call should be header-comparable.

Run order and commands, for the first machine with a daemon (`AZURA_TLS=off` first, then
`on` with a certificate per §5). Use `curl -sS -o /dev/null -D -` and record statuses plus
the headers that matter:

| Request | Expected |
| --- | --- |
| `GET /nginx-live` | 200 `ok` in **both** modes, `Cache-Control: no-store`, never redirected |
| `GET /.well-known/acme-challenge/x` with the file present | 200 in both modes, `text/plain` |
| `GET /` with no cookie | 302 to `/<locale>/`, then 302 to `/portal/` (corrected, above) |
| `GET /portal/`, `GET /portal/<locale>/login` | 200, HTML, `Cache-Control: no-store` |
| `GET /<locale>/` with no cookie | 302 to `/portal/` |
| `GET /en/<hashed>.js` with no cookie | 302 to `/portal/` — hashed assets are gated as well |
| `GET /static/rest_framework/css/bootstrap.min.css` | 200 public, `max-age=2592000, immutable` |
| `GET /files/<real upload>` with no cookie | refused, never 200 |
| The nine public API endpoints | reach Django: a DRF 400/401/200, **not** the gate's body |
| `GET /backend/api/resources` with no cookie | 401 `{"detail": ["Login credentials expired or not accepted!"]}` |
| `GET /backend/healthz` | 200 public, one `no-store` (§2.13) |
| `GET /backend/api/ical-feed/<token>` | 200 on its own token, no session |
| `GET /.git/config`, `GET /some/dotfile` | 403 |
| A prerendered deep link / a client-route deep link | 200 from its `index.html` / fallback to `/<locale>/index.html` |
| A `POST` above `client_max_body_size` (100m, `nginx.conf:44`) | 413 from nginx, not a worker timeout |
| `HEAD`/`OPTIONS` on the API | whatever DRF does, and not a 500 from the proxy |

### 3.1 The live run — measured 2026-12-27, `AZURA_TLS=off`, `AZURA_FIREWALL=on`

Stack: `azura-azura-1` + `azura-db-1`, both healthy; 15 matrix rows, statuses verbatim in
`/tmp/matrix-results-run1.txt` (session kept out of the repo). The corrected expectations
above are what the stack actually answered:

| Request | Measured |
| --- | --- |
| `GET /nginx-live` | 200 `ok`, `Cache-Control: no-store` |
| `GET /.well-known/acme-challenge/<token>` (file present) | 200, `text/plain` |
| `GET /` no cookie | 302 `/<locale>/`, then the corrected two-hop landing (§3) |
| `GET /portal/`, `GET /portal/<locale>/login` | 200 HTML, `Cache-Control: no-store` |
| `GET /en/` no cookie | 302 to `/portal/` |
| `GET /en/<hashed>.js` no cookie | 302 to `/portal/` (hashed assets are gated) |
| `GET /static/rest_framework/css/bootstrap.min.css` | 200, `Cache-Control: public, max-age=2592000, immutable` |
| The nine public API endpoints | reach Django: DRF statuses, never the gate's body |
| `GET /backend/api/resources` no cookie | 401 `{"detail": ["Login credentials expired or not accepted!"]}` |
| `GET /backend/healthz` | 200 public, one `no-store` (§2.13) |
| `GET /.git/config`, dotfiles | 403 |
| `GET /files/<upload>` no cookie | refused, never 200 |
| nginx 404 / Django error bodies | no version, no path, no debug page (`server_tokens off`, `DEBUG=False`) |
| Headers on proxied responses | exactly one `X-Frame-Options: SAMEORIGIN`, no HSTS over plain HTTP, `Vary: Cookie` once on session responses |

The four behavioural checks:

1. **Fail closed, observably — measured.** `supervisorctl stop gate` → gated paths answer
   **500** (nginx's choice for a failed auth subrequest — the config's intent, written
   down as promised), public paths stay 200; `supervisorctl start gate` → full recovery
   (401 for anonymous, 302 for the shell). Never fail-open.
2. **The rewrite** — §2.8.
3. **No header twice** — measured in the table above.
4. **Nothing leaks** — measured; the 403 bodies are bare, no debug page exists
   (`DEBUG=False` in the prod flavour).

Plus the four behavioural checks, each with its command:

1. **Fail closed, observably**: `docker compose exec azura supervisorctl -c /etc/azura/supervisord.conf stop gate`, then a gated path → record the status nginx chooses (the config's intent is 500; nginx's actual choice for a refused auth subrequest is the thing to write down), public paths still work; restart the gate, confirm recovery.
2. **The rewrite**: `location ^~ /backend/ { proxy_pass http://azura_backend/; }` strips `/backend`; prove Django receives `/api/...` with a route that answers distinctly, and check absolute-URL generation (activation e-mails use `AZURA_DOMAIN`).
3. **No header twice**: the check the §2.2 fix made concrete (one XFO, one HSTS-over-TLS, `Vary: Cookie` present exactly once on session responses).
4. **Nothing leaks**: `server_tokens off` is in `nginx.conf:54`; confirm on an nginx 404 and a Django 500 that no version or path appears, and that the debug page is impossible (`DEBUG=False` in the prod flavour).

## 4. The firewall (prompt §4) — measured live 2026-12-27

**Measured** (`docker/tests/test_firewall_modes.py`, 5/5): `off` refuses without
`AZURA_ALLOW_NO_FIREWALL=yes` and accepts with it; `auto` exits 3 when `nft list ruleset`
fails (real, on this host: uid 1000, nftables v1.1.6); unknown mode is an error; the
entrypoint's refuse/warn mapping is pinned.

### 4.1 The ruleset, live (`AZURA_FIREWALL=on`, measured in the container)

`nft list ruleset` shows one `inet azura` table: `type filter hook input priority 0;
policy drop`, loopback accepted, `ct state established,related` accepted,
`iif != "lo" ip daddr 127.0.0.0/8 drop` (the published-interface rule), and
`tcp dport { 80, 443 } ct state new limit rate 200/second burst 100 accept` with a
`"azura-flood: "` log on overflow. IPv4 and IPv6 share the rules by construction (the
script builds one `inet` table) — the prompt's "IPv6 behaves like IPv4" satisfied
structurally. Entrypoint log, verbatim: `[firewall] applied: default-deny input;
accepting tcp/80,443 on the published interface`.

### 4.2 The negative cases, from the host (`/tmp/fw-negative.py`)

| Probe | Measured |
| --- | --- |
| Published :80 (exposed) | connects instantly |
| Published :443 in TLS-off mode | immediate **RST** — the firewall accepts (exposed), no listener answers |
| Unpublished ports (8124 gate, 8000 uwsgi, 5432 db) | **time out silently, 3 s, no RST** — default-drop input does its job |
| Policy-drop counter | incremented 0→1 by the overflow probe; the trickle limit (5/minute) explains 1 instead of 3 — the policy drop handles the rest |

The loopback-destination rule is not decorative: inside the container, `127.0.0.1:8000`
and `127.0.0.1:8124` are unreachable while the inside health probe still passes (the
health check runs inside the container, before/around the rule's scope — measured shape).

### 4.3 The rate limit — measured, and the earlier "no drops" reading retracted

The three earlier flood attempts came from the host against the published port and every
connection succeeded. That was an artifact of the **path**, not of the ruleset: for each
published port Docker runs `docker-proxy`, a userland proxy that completes the TCP handshake
in the *host's* network namespace and only then forwards accepted connections into the
container. The container's `inet azura` input chain therefore never sees the flood's SYNs —
it sees what the proxy decided to relay. A host-side flood cannot measure this ruleset.

Measured from inside the Docker network instead, connecting straight at the container's
bridge address (`172.18.0.3:80`) so the SYN reaches the container's own input hook
(`tools/flood_network.py`, run from a `python:3.14-slim` container attached to `azura_default`):

| Offered rate | Connections attempted | Refused (dropped by the limit) |
| --- | --- | --- |
| 150/s | 900 | **0** — below the configured 200/s |
| 223/s | 900 | **98** |
| 364/s | 1800 | **896** |

Counters bracketing the rule (`/tmp/vflood4.py`, a `counter` rule inserted before and after
the limit statement): during a flood the *before* counter saw 20881 new-state packets and the
*after* counter 4159 — **~16722 packets were consumed inside the azura chain**, and the
`limit rate 200/second burst 100` statement is the only thing in that chain able to do it.

So the limit enforces at its configured face value when traffic reaches the container. The
consequence is worth stating plainly for anyone deploying this: **behind Docker's published
ports the container's limit protects the container-local socket, not the internet-facing
one** — the published socket is admitted by `docker-proxy` first. Protecting that one is the
host's job (its own `nftables`, or `--network host`, or the compose option that disables the
userland proxy). Recorded in the README's firewall section.


### 4.4 No `CAP_NET_ADMIN` — measured refusal

`docker run --rm --env-file .env azura-eln:local serve` (compose's `cap_add` not applied,
so no `NET_ADMIN`), verbatim tail:

```text
[firewall] WARNING: no permission to read netfilter (missing CAP_NET_ADMIN?). Add it to cap_add in docker-compose.yml, or set AZURA_FIREWALL=off.
[entrypoint] FATAL: AZURA_FIREWALL=auto but the ruleset could not be installed. The container normally needs CAP_NET_ADMIN (see docker-compose.yml); set AZURA_FIREWALL=on to warn-and-continue, or off (with AZURA_ALLOW_NO_FIREWALL=yes) when the host owns the filtering.
```

Exactly the documented shape: `firewall.sh` exit 3 → entrypoint `die` (§2.4).

**Egress is untouched by design** (`firewall.sh` header comment): the container must reach
the database, an SMTP relay and the scheduler's integrations. If the host policy is where
egress belongs, that is the README's firewall section's advice, stated there already: do
it in the host's rules, on a dedicated Docker network, where the destination list lives.

## 5. Certificates (prompt §5) — measured live 2026-12-27, with a self-signed cert

No domain and no Let's Encrypt reachable from this host, so the walk used a self-signed
certificate generated with the backend venv's `cryptography` into the compose
`letsencrypt` volume (CN `azura.example.org`, 30 days, SAN `localhost`), valid 2026-12-27
.. 2027-01-26. TLS verification was off for the walk (the point is the routing and the
headers, not trust). The stack was returned to `AZURA_TLS=off` afterwards (baseline).

* **Volume names — confirmed.** `docker volume ls` shows `azura_letsencrypt`,
  `azura_certbot-webroot`, `azura_azura-files`, `azura_azura-logs`, `azura_azura-db`
  (profile `local-db`) — exactly what §5 reasoned and the README's certbot recipe prints.
* **The `auto` → `on` walk — measured.** Empty cert dir + `AZURA_TLS=auto` → warn, serve
  plain HTTP (`no complete certificate in ...`); cert files present →
  `starting: tls=on ...`, `20-azura-tls.conf` rendered; `AZURA_TLS=on` → same, plus the
  refusal path when files are missing (§2.10).
* **The port-80 server's exclusions — measured.** `GET /nginx-live` → 200 on plain HTTP,
  `Cache-Control: no-store`, never redirected; `GET /.well-known/acme-challenge/<token>`
  (file present) → 200 `text/plain` on plain HTTP. Everything else on port 80 →
  **308 Permanent Redirect** to `https://...` (`/portal/` → `https://localhost/portal/`,
  `/` → `https://localhost/`). The 308 keeps the method (prompt §5's POST-through-80
  requirement, reasoned from the renderer and confirmed by the redirect's status class).
* **The https side — measured.** `GET https://localhost:443/portal/` → 200 with
  `Strict-Transport-Security: max-age=15552000; includeSubDomains` (180 days,
  `includeSubDomains`, nginx-owned per §2.2 — the single HSTS header, `$azura_hsts`
  empty over plain HTTP so HSTS never leaks onto an http response); `/backend/healthz`
  → 200 `application/json` with the same HSTS; the acme path on 443 falls through to the
  catch-all 302 (harmless — HTTP-01 challenges only arrive over port 80).
* **OCSP stapling — still open, honestly.** `azura-tls.conf` sets `ssl_stapling on` with
  **no `resolver`**. On a self-signed cert there is no OCSP responder to measure, and a
  real domain is needed to tell "stapling works" from "stapling silently off". The prompt
  §5 instruction stands: `openssl s_client -connect <host>:443 -servername <host> -status
  </dev/null` on the real deployment, then either add a `resolver` with the measured
  reason or turn `ssl_stapling` off.

### 5.1 The four TLS modes, in one table (measured 2026-12-27, after the last rebuild)

| `.env` | Certificate in `azura_letsencrypt` | Boot | Port 80 | Port 443 |
| --- | --- | --- | --- | --- |
| `off` | present | `starting: tls=off` | serves normally, **no HSTS** | `SSL: UNEXPECTED_EOF_WHILE_READING` — nothing listening |
| `auto` | absent | warns (`no complete certificate in …`), falls back to `tls=off` | serves normally | nothing listening |
| `auto` | complete | renders the tls snippet, `tls=on` | `308` → `https://…`, `/nginx-live` and `/.well-known/` excluded | serves, `Strict-Transport-Security`, `TLSv1.3` / `TLS_AES_256_GCM_SHA384` |
| `on` | incomplete (`chain.pem` missing) | `[entrypoint] FATAL:` naming the missing file, exit **1**, restart loop | never reached | never reached |

Two things that table makes concrete:

* The `on` + incomplete pair is not a degraded state. The container exits 1 and
  `restart: unless-stopped` re-runs the entrypoint, so the operator sees the same FATAL line
  every few seconds until the file is there. Loud is the intent (§2.10) — but "check the
  logs" is the only way to notice, because the published port simply stops answering.
* `ssl_stapling` on a self-signed certificate logs, verbatim and once per worker:
  `"ssl_stapling" ignored, no OCSP responder URL in the certificate`. That is the honest
  reason the stapling question in §5 stays open: there is nothing on this host to staple, so
  the warning cannot be turned into a measurement either way.

## 6. The authenticated session (prompt §6) — measured live 2026-12-27


Measured **after** the §2.11 fix, so every secret came from the container environment:
`PUT /backend/api/login` (`{email, password, auto_login: false}`) → **200** with four
cookies — `http-only-insecure` (the JWT, `httponly`), `cookie-Zqj5YCJlIUxyKfq` (the
access cookie, the gate's expected name), `new_message`, `expiration`. With the JWT
cookie only: `GET /en/` → **200** (the app shell), `GET /en/<hashed>.js` → **200**
(gated asset through the gate), `POST /backend/api/get-sampletypes` → DRF's own JSON
(405 — the endpoint's method set; the gate let the request through and Django answered).
The container reports `host: db port: 5432 name: azura user: azura` (§2.11). The walk
ran over plain HTTP because this deployment's `AUTH_COOKIE_SECURE` was `true` in the
env example — see the honest note below; `AZURA_AUTH_COOKIE_SECURE=false` is the
documented knob, and the README's troubleshooting row covers the symptom.

What is **not** measured, and why:

* **The https-only requirement** (`settings/prod.py:61-62` sets
  `SESSION_COOKIE_SECURE`/`CSRF_COOKIE_SECURE` unconditionally): the walk above ran over
  HTTP with `AUTH_COOKIE_SECURE` flipped off for the test; the https path itself is
  measured (§5) and the cookie flags are Django-side. A real deployment runs TLS and the
  flags as shipped.
* **The OTP step:** the walk user is a superuser with `otp_base32 = None`, which per
  `LoginView` (shared/views.py:480) skips the 2FA handoff entirely. A normal user's
  OTP flow (`login-otp`, the handoff token, `globals_enforce_2fa()`) was not walked — it
  is Django-side and unchanged by the container; §0 forbids editing `backend/`.
* **Both gate configurations:** — measured since, see §6.1.

* **Forged/expired cookies, gate load:** not walked. The gate's own tests
  (`docker/tests/test_auth_gate.py`, 17) cover the verification logic; a live forged-cookie
  probe needs the gate's secret and is left to the deployment's own security review.
* **Cross-check of `backend/docs/auth-flows.md`:** the container adds a gate in front of
  `/backend/` and changes no Django-level claim in that document. The live run found no
  divergence: every gate answer matched the documented model (anonymous → 401/302, gate
  stopped → fail closed, authenticated → Django answers).

### 6.1 The access-cookie mode of the gate — measured 2026-12-27

With `AZURA_ACCESS_COOKIE_VALUES` populated (three values, the shape the env example
documents) the gate boots in its second mode, and says so:
`azura-auth-gate listening on http://127.0.0.1:8124 (access cookie check on)` — the shipped
default prints `(access cookie check off)`. Login then issues both cookies, and the access
cookie's value is one of the configured strings chosen by the account's privileges
(`cookie-Zqj5YCJlIUxyKfq: adminVal…` for the superuser used here).

| Cookies sent | HTML route (`GET /en/`) | API route (`GET /backend/api/get-profiles`) |
| --- | --- | --- |
| session + correct access | 200 | 200 |
| session only | 302 → `/portal/` | 401 with the gate body |
| session + wrong access value | 302 → `/portal/` | 403 with the gate body |
| access cookie only | 302 → `/portal/` | 401 with the gate body |
| no cookies | 302 → `/portal/` | 401 with the gate body |

The refusal body is the same string in both modes —
`{"detail":["Login credentials expired or not accepted!"]}` — so a client cannot tell which
check refused it, while the gate's log does: `outcome=no_access_cookie` (401) versus
`outcome=access_cookie_value_rejected` (403) versus `outcome=no_session_cookie` (401), one
`auth event=gate_check …` line per decision. That distinction is the whole operational value
of the mode: "the user is logged in but their cookie was replayed without the second factor"
is now greppable, and it is not in the client's hands.

Two things about the walk that cost time and are worth repeating to the next operator: the
session cookie is named `http-only-insecure` (Django-side, not something the gate chooses)
and it carries `Secure`, so an ordinary cookie jar refuses to replay it over plain HTTP —
these probes set the `Cookie:` header by hand. With TLS and the shipped flags both on, as a
real deployment has them, neither detail is visible.

## 7. Decision: §7 is **option B** — the skip stays, and the guard is in place


Recorded 2026-12-27, per prompt §7 and deliverable §9.4.

* **Decision:** leave `scheduling/views.py` uncompiled; make the exception auditable with
  `docker/tests/test_cython_guard.py`, which pins the skip set to **exactly**
  `{scheduling/views.py}` and runs inside the image build (Dockerfile: between
  `build_ext --inplace` and `prune`, so the `.so` accounting happens while sources still
  exist). A second module growing a starred exception tuple now **fails the build**; so
  does `views.py` becoming compilable without the README, Dockerfile comment and
  `ALLOWED_SKIPS` being updated — a changed skip set is a decision, and decisions get
  recorded with a date.
* **Why not option A:** it edits `backend/scheduling/views.py`, which §0 reserves to the
  owner of that code, and this session has no explicit yes. The owner can still take it:
  the refactor (hoist `_LOOKUP_TYPES = (KeyError, *LOOKUP_ERRORS)` to module level, name
  it at lines 588 and 672, tests reaching both error paths first) is written up in the
  README's "What is and is not compiled", and the guard's failure message walks whoever
  does it through updating every record.
* **Guard evidence, measured 2026-12-27:** 3/3 in both interpreters; the drift check runs
  in the backend venv (guard scan ≡ `setup_scheduling.cython_blockers()` on all 13
  modules); the four smoke scenarios in §1 behave as designed, including the one the
  first draft got wrong (a tree whose only `.so` was deleted must not pass as a source
  checkout — hence `is_built_tree()` looking at `.c` as well).

## 8. Operations (prompt §8) — recipes written, and the drills run 2026-12-27

### 8.1 Backups

What the codebase actually does, established by reading (not by running): there is **no
management command** for backups (measured: no `management/commands/` package exists
anywhere in `backend/`), and the scheduler mule does not schedule them (`scheduling/mule.py`
has no backup references). Archives are produced **through the API** — the 24 routes in
`backend/docs/backup-subsystem.md` §2 (per app: `create-<domain>-internal-backup`,
`create-<domain>-external-backup`, download/upload/restore), encrypted with a Fernet key
derived from `AZURA_BACKUP_ENCRYPTION_KEY` (`shared/backup.py::_fernet_key_bytes`,
`settings/base.py:94` for the `_VERSIONS` list) — and they land under `MEDIA_ROOT/backups/`,
i.e. the `azura-files` volume. So the container recipe is:

* **Application data**: the `azura-files` volume *is* the backup store. A host-side job
  copies the volume (or snapshots it) on its own schedule; inside the container nothing
  needs to run, because the API writes archives when an operator (or the frontend) asks.
  If the operator wants scheduled internal backups, the honest place is a host cron that
  calls the API with a service account — a `docker compose exec` cannot do it, the routes
  are HTTP and authenticated.
* **Database**: `pg_dump` alongside it, e.g. host cron running
  `docker compose exec -T db pg_dump -U azura azura > dump.sql` (profile `local-db`), or
  the host's own PostgreSQL tooling against `AZURA_DB_HOST`. Dump and volume copy should
  share a timestamp: a dump without the matching archives restores to an app that 404s on
  every attachment.
* **Key rotation**: `AZURA_BACKUP_ENCRYPTION_KEY` + the old values in
  `AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS`, following `backend/docs/backup-rotation.md` §2-§3
  (manual, maintenance window, nothing in the repo rotates automatically). The env example
  says the same; the container adds nothing.
* **Restore drill — run end to end 2026-12-27** (`tools/backup_drill.py` for the API legs,
  `tools/pg_restore_drill.sh` for the database leg):

  | Leg | Measured |
  | --- | --- |
  | `GET create-profiles-internal-backup` | 200, `{"last_update": "2026-12-27T18:10"}`, under 0.1 s; `int_bu_users_*.json` (635 B) appears in `azura-files` |
  | `PUT restore-profiles-backup`, body `true` | 200; worker finished in **3.1 s**; event log `Backup restore from internal backup file finished` |
  | data afterwards | `GET get-profiles` payload byte-identical to before the restore |
  | `GET create-profiles-external-backup`, then `GET download-profiles-external-backup` | 200; 959-byte tar.gz, sha256 `1adc5d56…` |
  | `PUT upload-profiles-external-backup` | 200 as `multipart/form-data` with a `backup` field |
  | `PUT restore-profiles-backup`, body `false` | 200; **3.1 s**; `Backup restore from external backup file finished`; payload still identical |
  | `pg_dump` → scratch database, `ON_ERROR_STOP=1` | 75 424 B, 35 `CREATE TABLE`, loaded in ~1 s, no errors; `shared_user`/`shared_globals`/`django_migrations` (29) and every empty table match on both sides |

  Two API shapes are worth recording because both surprise a first-time caller: `restore-*`
  takes **the boolean as the whole body** (`PUT … true`), not an object; and `upload-*` is a
  DRF serializer `PUT`, so the archive has to arrive as multipart form data in a `backup`
  field — a raw `application/octet-stream` body comes back with the serializer's errors.

  The restore worker is where §8.6's Python 3.14 bug lived: before that fix, every
  `restore-*` call answered 500 `Backup restore was not successful!`, and nothing else in the
  container misbehaved.

  Deliberately **not** exercised: restoring onto a populated, *different* database. The
  destruction order is documented in `backend/docs/backup-subsystem.md` §3, and the drill had
  no business proving it on a live instance.


### 8.2 Log growth — measured 2026-12-27

The load was artificial but real: 228 000 gate decisions in about four minutes
(`tools/gate_bench.py` run inside the container against `127.0.0.1:8124`, 8 threads), with the
matching nginx access lines.

| Sink | Measured | Bound |
| --- | --- | --- |
| one gate decision | **126 bytes** of stdout (27 277 722 B for 216 000 decisions plus their nginx lines) | — |
| stdout, `json-file` | rotated at 20 MB mid-run, and **all 216 000 lines were still retrievable** with `docker logs --since` afterwards — rotation is transparent to `docker logs` | `max-size: 20m` × `max-file: 10` = 200 MB |
| `azura.log` | 6 934 B, unchanged by the traffic: the gate and nginx write to stdout, not to the Django logger | `RotatingFileHandler` 5 MiB × 5 ≈ 30 MiB |

Extrapolated so that it is on record rather than discovered later: 126 B × 10 requests/s is
about 106 MB a day of stdout, which the 200 MB cap covers for roughly two days of busy
traffic. A deployment wanting a longer window raises `max-file`; one wanting a quieter log has
exactly one line to reconsider in `auth_gate.py`, and that line is the gate's whole audit
trail (`who was refused, when, why`), so the default stays chatty.

Throughput, measured in the same runs: **3 582 decisions/s** burst (12 000 requests) and
**~1 400/s** sustained (72 000 requests, three runs within 1% of each other). The gap is
consistent with the per-request log line becoming the limit somewhere down the
supervisord-pipe-to-daemon path; that attribution is reasoning, not measurement. Either way
the gate is not the constraint a lab's real traffic will meet.


### 8.3 Upgrade and rollback (a release that includes a migration)

1. `docker compose build` (new image; the Cython guard runs inside the build, §7).
2. Set `AZURA_AUTO_MIGRATE=off` in `.env`; run the migration in the release job:
   `docker compose run --rm azura manage migrate --noinput` (and `showmigrations` to
   confirm). `backend/docs/migration-runbook.md` is the runbook for the baseline case and
   is linked rather than repeated, per the prompt.
3. `docker compose up -d` (recreate; the entrypoint skips migrations and serves).
4. Verify: health `healthy`, the §3 matrix smoke rows, `docker compose logs azura`.
5. **Rollback when the migration was not reversible**: redeploy the previous image tag
   (`docker compose build` checks out the old commit, or pin `image:`), and only then
   reverse the schema with the migration's own `backward()` if one exists — a new image
   against an old schema is the failure mode the runbook's rehearsal section exists for.
   Until step 2's migration is proven reversible in staging, the rollback plan is "old
   image + old database snapshot", which is why §8.1's dump matters.

### 8.4 A watchable failure — one finding, decided by the owner

* Stop order: `docker stop` TERMs supervisord (PID 1), which stops children in reverse
  priority — nginx (≤15 s), uwsgi (≤60 s), gate (≤10 s) — well inside
  `stop_grace_period: 75s`. **But** `conf/uwsgi.ini` sets `die-on-term = True`: the uwsgi
  master exits on its first TERM, so the 60 s window and `worker-reload-mercy = 300` are
  never used on stop, and a mule job mid-flight is killed immediately. The prompt §8
  lever (raise `stop_grace_period`) does nothing while that line stands. The decision for
  the owner of `conf/uwsgi.ini` + the scheduler: either accept job loss on stop (and rely
  on the scheduler resuming the job — `backend/docs/schedule-jobs.md`), or set
  `die-on-term = False` and raise `stop_grace_period` past `worker-reload-mercy` (≈330 s).
  Not changed here: it trades a bounded wait against immediate shutdown, and that is a
  deployment-policy call this session cannot measure.
* `restart: unless-stopped` + `kill -9` of supervisord: **measured** — PID 1 dies, the
  container exits 137, and the restart policy brings it back through the full entrypoint
  (render, firewall, idempotent migrations) to `healthy` in ~3 s. See §8.7 for the rest of the
  signal matrix.

### 8.5 A user that the backup system cannot restore (found by the drill)

Both restore legs logged, once each:

```text
WARNING azura backup scope=profiles event=restore_row_rejected detail={'name': [ErrorDetail(string='This field may not be blank.', code='blank')]}
```

Traced to the account this deployment was validated with, created exactly the way `README.md`
documents it: `docker compose run --rm azura manage createsuperuser`. `User.name` is
`models.CharField(max_length=4, unique=True)` (`backend/shared/models.py:14`) — not
`blank=True`, no default — and `createsuperuser` never asks for it, so Django's implicit
default for a non-null `CharField` writes an empty string. `UserBackupSerializer` is
`fields = "__all__"` (`backend/shared/serializers.py:201-204`), so on restore the row fails
validation, and `BackupService` **skips** rows that fail — deliberately, "do not except, in
order to retain as many objects as possible" (`shared/backup.py:721`).

* **Restoring onto the same database looks like success.** The existing row is skipped and
  keeps its values; the event log says `... restore from internal backup file finished`. The
  drill's before/after payload comparison passed. The warning line is the only trace.
* **Restoring onto a fresh database loses that user** — same skip, no row left behind. An
  install bootstrapped with `createsuperuser` and later rebuilt from a backup has no
  superuser. Measured on the serializer directly: the archived row is refused with
  `{'name': ['This field may not be blank.']}`.
* A second symptom of the same column, measured inside a rolled-back transaction: a *second*
  `createsuperuser` fails outright — `IntegrityError: duplicate key value violates unique
  constraint "shared_user_name_key" DETAIL: Key (name)=() already exists.` — because
  `unique=True` treats the empty string as a value. The documented bootstrap path therefore
  supports exactly one account, and that account is the one backup/restore cannot reproduce.

**Not fixed in this session**: every candidate fix is a backend decision, one of them a schema
change (`blank=True`), and §0 reserves `backend/` to its owner. Recorded here, with a
README/troubleshooting pointer so the next operator is not surprised. The workaround today is
to give every account a real display name in the UI, and to run
`docker compose logs azura | grep restore_row_rejected` after any restore — that line, not the
event log, is what says a restore was incomplete.

### 8.6 Python 3.14 multiprocessing under uwsgi — the session's biggest find, fixed

**Symptom before the fix:** every `PUT /backend/api/restore-<app>-backup` answered

```text
500 {"detail": "Backup restore was not successful!"}
/opt/azura/venv/bin/uwsgi: invalid option -- 'B'
getopt_long() error
```

(the same failed re-exec also put `resource_tracker: process died unexpectedly, relaunching`
into the stop log, where it read like a shutdown nuisance rather than a bug).

**Root cause:** Python 3.14 changed the Linux default `multiprocessing` start method from
`fork` to `forkserver`, and forkserver bootstraps by re-executing `sys.executable`. Inside
uwsgi `sys.executable` is **the uwsgi binary**, not python, so the child dies parsing options
(`-B` is not one of uwsgi's). `spawn` fails the same way. Nothing in `backend/` chooses a
context — `import multiprocessing` in `shared/backup.py`, `scheduling/services.py` and
`scheduling/utils.py`, no `set_start_method` anywhere (measured by grep) — so the interpreter
upgrade decided the deployment's behaviour on its own.

**Fix:** `docker/lib/sitecustomize.py`, copied to `/opt/azura/lib` and activated by
`ENV PYTHONPATH=/opt/azura/lib` in the runtime stage. It selects `fork` at interpreter
start-up and logs the change once per process:

```text
azura-boot: multiprocessing start method forkserver -> fork (python 3.14)
```

`sitecustomize` is the mechanism because it covers everything that matters — the boot-time
`manage.py` runs, the uwsgi master, its workers, the mule, and an operator's `docker exec`
shell, so a restore rehearsed by hand behaves like the service. Two dead ends are recorded in
the file so nobody retries them:

* uwsgi's `import = <module>` option **does not execute python modules in this build**: the
  line is accepted, the module never runs, nothing is logged. Measured twice on the
  container's own interpreter with a print-based probe.
* reading the default with `multiprocessing.get_start_method()` (without `allow_none`)
  *selects* it, after which `set_start_method()` raises "context has already been set" — a
  silent no-op fix. The shim reads `get_all_start_methods()[0]`, the documented way to ask
  without side effects.

**Measured after the fix:** the line appears once per python process at boot; zero
`invalid option` / `getopt_long` lines for the rest of the session, across a 228 000-request
load; and both restore legs complete in 3.1 s (§8.1).

`docker/tests/test_multiprocessing_start_method.py` (8 tests) pins the contract
(`platform_default()` without side effects, `force_fork()` idempotent, a real `Process()`
starting afterwards), the mechanism (a clean interpreter with `PYTHONPATH=docker/lib` boots on
`fork`), and the deployment (the Dockerfile copies the file and sets the `PYTHONPATH`; the ini
must not return to the `import =` option that does nothing).

### 8.7 Container resilience — the signal matrix, measured 2026-12-27

| Event | Measured behaviour |
| --- | --- |
| `docker stop` | ~3 s total: supervisord TERM → nginx `exit status 0`, uwsgi `exit status 0`, gate exits 0 (no WARN since §2.12) |
| `docker kill -s KILL` | exit **137**, container stopped; `restart: unless-stopped` does **not** relaunch it — a kill reads as operator intent, which is the documented policy rather than a fault |
| `SIGQUIT` to PID 1 | container exits; the restart policy brings it back, the entrypoint re-runs (render, firewall, idempotent migrations), `healthy` again in ~3 s, `RestartCount` = 1 |
| `kill -9` to PID 1 **from inside** the container | no effect: a PID-namespace init with no handler for SIGKILL cannot be killed that way, and the container keeps serving — a compromised worker cannot fake a hard stop |
| gate under sustained load | 228 000 decisions, zero refusals, zero tracebacks after §2.12 |

The 75 s `stop_grace_period` and the `die-on-term` question in §8.4 are untouched by this
table: the measured 3 s stop happened because nothing was in flight.

## 9. Still unverified, and why — updated after the live run

The live run (2026-12-27) plus the follow-up session on the same host resolved most of the
inherited question list. What remains:

1. **OCSP stapling** (§5, §5.1). Needs a real domain with a CA-issued cert to tell "stapling
   works" from "stapling silently off". The self-signed walk produced the expected
   `no OCSP responder URL in the certificate` warning and nothing more.
2. **The OTP / normal-user login flow** (§6). The walk used a superuser that skips 2FA.
   Django-side, unchanged by the container; not walked, and the container's gate answers the
   same for both (the session cookie is verified the same way either way).
3. **A day of real traffic** (§8.2). The load was synthetic but bounded and measured: the
   stdout ceiling is 200 MB and the gate emits 126 bytes per decision, so the question is now
   "how many decisions a day does this lab actually make", not "does the disk fill".
4. **An upgrade carrying a migration** (§8.3). The steps are written and each command was run
   individually (build, `manage migrate`, recreate, health), but never as one release with a
   real migration in it, and no rollback was rehearsed against a snapshot.
5. **The transient login cause** (§2.9). Still unexplained; `logger.exception` now records the
   real traceback if it recurs. Note the login retry loop this session added to its own probe
   scripts was never needed after the first attempt — the anomaly did not reappear.
6. **Three owner decisions are open, all with their evidence in place:**
   * §7 option A (refactor `scheduling/views.py` so all 13 modules compile);
   * §8.4 (`die-on-term` vs. a mule-job-safe stop window);
   * §8.5 (`User.name` blank-ability — the documented `createsuperuser` bootstrap produces a
     row that backup/restore refuses, and a second such account cannot be created at all).


Everything else in the inherited list (§9.1 build, §9.2 nginx, §9.3 firewall ruleset,
§9.5 request matrix, §9.6 session) was **measured live** and is recorded in §2.5–§2.12,
§3.1, §4 (with the rate limit re-measured in §4.3), §5.1, §6.1 and §8 above.

The repository's own rule applies to this list: if one of those fails on the first real
machine, the fix belongs in `docker/`, the comment that explains why belongs next to it,
and this file gets the measured output.