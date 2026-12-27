# Azura ELN container — validation record

Dated **2026-12-27**. This file replaces the README's old "What has been checked, and what
has not" section, per `prompts/prompt-2-validation.md` §9.1. Everything here is either
**measured** (command + observed output, on the date given) or **reasoned** (and labelled
as such). Nothing in here is an assumption dressed up as a result.

## 0. The one thing this host could not do

`prompt-2-validation.md` §1–§6 need a Docker daemon. The validation host has none, and
installing one needs interactive sudo, which an unattended session does not have:

```text
$ command -v docker podman nerdctl     # -> nothing
$ systemctl is-active docker           # inactive
$ ls /var/run/docker.sock              # No such file or directory
$ sudo -n true                         # sudo: interactive authentication is required
```

What the host does have, measured 2026-12-27: CPython 3.14.4 (plus `backend/.venv` with
the pinned dependencies), Cython 3.3.2, PyJWT 2.15.1, nftables v1.1.6, OpenSSL 3.5.5,
network access, git HEAD `21bccd73` on `upgrade/frontend-angular`. So §1–§6 of the prompt
are delivered as: everything verifiable without a daemon **measured below** (§1–§2), and
the rest kept as an exact, runnable checklist with expected values (§3–§6, §9).

## 1. Measured 2026-12-27 (no daemon required)

| Check | Command | Observed |
| --- | --- | --- |
| Gate tests | `python3 docker/tests/test_auth_gate.py` | `17/17 passed` |
| Gate tests, venv | `backend/.venv/bin/python docker/tests/test_auth_gate.py` | `17/17 passed` |
| Renderer tests | `python3 docker/tests/test_nginx_renderer.py` | `11/11 passed` (was 8; the +3 pin today's fixes, §2) |
| Cython guard | `python3 docker/tests/test_cython_guard.py` | `3/3 passed`; the drift check self-skips (system python3 has no numpy) |
| Cython guard, venv | `backend/.venv/bin/python docker/tests/test_cython_guard.py` | `3/3 passed`; the drift check **ran**: guard and `setup_scheduling.cython_blockers()` agree on all 13 modules |
| Firewall modes | `python3 docker/tests/test_firewall_modes.py` | `5/5 passed`, including the real capability path: uid 1000, `nft list ruleset` exits 1, `firewall.sh auto` exits 3 |
| Whole suite | `backend/.venv/bin/python -m pytest docker/tests -q` | `36 passed in 1.10s` |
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

## 3. The request matrix (prompt §3) — pending a daemon; one expectation corrected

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
| `GET /backend/healthz` | 200 public, `no-store` |
| `GET /backend/api/ical-feed/<token>` | 200 on its own token, no session |
| `GET /.git/config`, `GET /some/dotfile` | 403 |
| A prerendered deep link / a client-route deep link | 200 from its `index.html` / fallback to `/<locale>/index.html` |
| A `POST` above `client_max_body_size` (100m, `nginx.conf:44`) | 413 from nginx, not a worker timeout |
| `HEAD`/`OPTIONS` on the API | whatever DRF does, and not a 500 from the proxy |

Plus the four behavioural checks, each with its command:

1. **Fail closed, observably**: `docker compose exec azura supervisorctl -c /etc/azura/supervisord.conf stop gate`, then a gated path → record the status nginx chooses (the config's intent is 500; nginx's actual choice for a refused auth subrequest is the thing to write down), public paths still work; restart the gate, confirm recovery.
2. **The rewrite**: `location ^~ /backend/ { proxy_pass http://azura_backend/; }` strips `/backend`; prove Django receives `/api/...` with a route that answers distinctly, and check absolute-URL generation (activation e-mails use `AZURA_DOMAIN`).
3. **No header twice**: the check the §2.2 fix made concrete (one XFO, one HSTS-over-TLS, `Vary: Cookie` present exactly once on session responses).
4. **Nothing leaks**: `server_tokens off` is in `nginx.conf:54`; confirm on an nginx 404 and a Django 500 that no version or path appears, and that the debug page is impossible (`DEBUG=False` in the prod flavour).

## 4. The firewall (prompt §4) — mode semantics measured today; the ruleset is pending

**Measured 2026-12-27** (`docker/tests/test_firewall_modes.py`, 5/5): `off` refuses
without `AZURA_ALLOW_NO_FIREWALL=yes` and accepts with it; `auto` exits 3 when
`nft list ruleset` fails (real, on this host: uid 1000, nftables v1.1.6); unknown mode is
an error; the entrypoint's refuse/warn mapping is pinned.

**Pending a daemon** (`docker compose exec azura nft list ruleset`):

* ruleset contains default drop on input (inet family — note the script builds one `inet`
  table, so IPv4 and IPv6 share the rules by construction, which is the prompt's "IPv6
  behaves like IPv4" satisfied structurally), loopback accepted, established/related
  accepted, `AZURA_LISTEN_PORTS` accepted with `limit rate 200/second burst 100`, and the
  `iif != "lo" ip daddr 127.0.0.0/8 drop` rule;
* the loopback rule is not decorative: from a second container sharing the network
  namespace (or the host, with the published ports mapped), `nc -z 127.0.0.1 8000` and
  `nc -z 127.0.0.1 8124` must be unreachable while the health check (an inside probe)
  still passes;
* unpublished ports refused from outside; the rate limit engages under a connection flood
  (`ab -c 200` or an `nc` loop) without breaking a normal session — record the number that
  triggered it;
* capability behaviour inside compose: remove `NET_ADMIN` from `cap_add`, expect the
  container to **refuse to start** with `AZURA_FIREWALL=auto` (measured shape of that
  refusal: `firewall.sh` exit 3 → entrypoint `die`, §2.4).

**Egress is untouched by design** (`firewall.sh` header comment): the container must reach
the database, an SMTP relay and the scheduler's integrations. If the host policy is where
egress belongs, that is the README's firewall section's advice, stated there already: do
it in the host's rules, on a dedicated Docker network, where the destination list lives.

## 5. Certificates (prompt §5) — pending; volume names reasoned, and they match

Not run: no daemon, no domain, no Let's Encrypt reachable from here.

* **Volume names (reasoned, high confidence):** `docker-compose.yml` declares
  `name: azura` and the volumes `letsencrypt` / `certbot-webroot`, so compose v2 names them
  `azura_letsencrypt` and `azura_certbot-webroot` — exactly what the README's certbot
  recipe prints. The full list once `docker compose up -d` has run: `azura_azura-files`,
  `azura_azura-logs`, `azura_letsencrypt`, `azura_certbot-webroot` (+ `azura_azura-db`
  under the `local-db` profile). The first live run confirms with `docker volume ls |
  grep azura_`; if compose ever prefixes differently, the README recipe is wrong until it
  is corrected — the prompt is right that renewal instructions naming a missing volume are
  worse than none.
* **The `auto` → `on` walk** (boot with nothing → issue → recreate with `AZURA_TLS=on`,
  confirm `20-azura-tls.conf` in `/run/nginx` and the port-80 server's
  `location / { return 308 ... }`): the renderer side of this is tested
  (`test_tls_on_writes_https_and_keeps_the_probe_on_port_80`, `test_nginx_live_is_defined_exactly_once_per_server`);
  the file-arrival side needs the daemon.
* **OCSP stapling:** `azura-tls.conf` sets `ssl_stapling on` with **no `resolver`**. On
  networks where nginx cannot reach the responder through the default route's resolver,
  stapling is silently off — the prompt §5 instruction stands: measure with
  `openssl s_client -connect <host>:443 -servername <host> -status </dev/null`, and either
  add a `resolver` with the measured reason or turn `ssl_stapling` off. Not done blind:
  shipping a directive that does nothing, or adding one that is not needed, are both
  guesses, and this host cannot tell them apart.
* **HSTS over https / absent over plain http, and the 308 keeping the method on a POST
  through port 80:** reasoned from the `$ssl_protocol` map (`azura.conf:40-43`) and the
  308 in the renderer; measured on the live run.

## 6. The authenticated session (prompt §6) — pending; over https, no shortcuts

Not run: needs a daemon, a database and a user. The plan of record is the prompt's, with
two notes from today's review:

* The https-only requirement is real and unchanged: `settings/prod.py:61-62` sets
  `SESSION_COOKIE_SECURE`/`CSRF_COOKIE_SECURE` unconditionally (read today), so a
  plain-HTTP login appears to succeed and then bounces. §0 forbids working around it in
  nginx or editing `backend/` — the container's answer is the README's troubleshooting row
  for exactly this symptom.
* **Which gate configuration this deployment runs:** the shipped default is the
  signed-session-only gate — `AZURA_ACCESS_COOKIE_VALUES` empty, `conf/azura.env.example`
  leaves `AZURA_COOKIE_VALUE*` empty. Reason: the access cookie travels in the clear, so
  the signed JWT is the stronger signal, and Django still enforces privilege levels itself;
  the old Apache parity (a request carrying the session but not the access cookie is
  refused) is one env line away when a site asks for it. This is a statement about the
  shipped default, not a measured run of both configurations — §6.6 of the prompt (both
  gate configurations, forged and expired cookies, gate load) remains for the live run.
* Cross-check of `backend/docs/auth-flows.md` (prompt §6's last paragraph): that document
  describes what Django does; the container adds a gate in front of `/backend/` and does
  not change any Django-level claim in it. If the live run finds the gate refusing
  something `auth-flows.md` says should work, the document is right about Django and the
  gate is the outlier — record it there, not here.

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

## 8. Operations (prompt §8) — recipes written, drills pending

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
* **Restore drill**: pending — needs a daemon and a scratch volume. The procedure to run
  and time: stop the app container, `docker run --rm -v azura_azura-files:/files ...` to
  extract an archive (or use the API's restore route against a recreated stack), load the
  `pg_dump`, restart, verify with `manage showmigrations` + a handful of API reads. Write
  the timings down; a backup nobody has restored is a hope (prompt §8, agreed).

### 8.2 Log growth

* `azura.log`: Django's `RotatingFileHandler`, 5 MiB × 5 (`backend/docs/deployment.md` §7,
  read today) inside the `azura-logs` volume — bounded by construction, ~30 MiB ceiling.
* stdout: compose's `json-file` with `max-size: 20m`, `max-file: 10`
  (`docker-compose.yml`) — `docker compose logs` retains at most 200 MB per container.
* "Neither grows without bound over a day of real traffic": **unverified** (no traffic, no
  daemon); the bounds above are the claim, and a day of real traffic is what confirms or
  breaks them.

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
* `restart: unless-stopped` + `kill -9` of supervisord: PID 1 dies, the restart policy
  brings the container back, the entrypoint re-runs (render, firewall, idempotent
  migrations). Reasoned from compose's policy; confirm on the live run.

## 9. Still unverified, and why — the inherited question list

Everything below is blocked by the same root cause (no Docker daemon on the validation
host, §0) unless another reason is given. Each item is an exact question for the next
person, not a vague worry.

1. **The image has never been built.** The node builds (budgets: `angular.json` warns at
   1.4 MB / errors at 1.7 MB initial), the pip resolve on CPython 3.14 (no source build
   other than `uwsgi`), the Cython pass end-to-end (`.so` count line = 12), collectstatic
   and the runtime image's contents (no `build-essential`, no node, no `.c` files:
   `docker run --rm azura-eln:local ls /opt/azura/backend/scheduling`) are all reasoned
   from the Dockerfile and the 2026-12-27 PyPI wheel survey, never executed. Also record
   `docker image inspect` size and `docker history azura-eln:local | head -20` — a
   surprisingly large layer is a cache that should have been removed in the same layer.
2. **`nginx -t` has never seen the rendered configs.** No nginx binary on this host. The
   renderer is tested for structure (both TLS modes, the `/nginx-live` once-per-server
   rule, placeholder handling, and today's three fixes), but only `entrypoint check` /
   `nginx -t` can say the configuration is *valid*. Also `nginx -V` must list
   `--with-http_auth_request_module`, and the Debian nginx must be ≥ 1.25.1 for
   `http2 on;` (azura-tls.conf) — if it is older, fix `azura-tls.conf`, not the base.
3. **The firewall ruleset has never been installed.** Mode semantics are measured (§4);
   the ruleset contents, the loopback-destination negative case, the rate-limit trigger
   number and the IPv6 behaviour need a netns with `CAP_NET_ADMIN`.
4. **No certificate has been issued or renewed.** Volume names reasoned (§5); OCSP
   stapling, HSTS-over-https and the 308-method-preserving redirect need a domain and
   Let's Encrypt (staging first: `--test-cert`).
5. **No request has ever crossed the proxy.** The whole §3 matrix, both TLS modes, the
   fail-closed behaviour with the gate stopped, the `/backend` rewrite proof, the
   header-duplication check and the leak check.
6. **No authenticated session has been completed** (§6): login, the cookie flags, the OTP
   step, CSRF through the proxy, both gate configurations, forged/expired cookies, gate
   load. Over https only — `SESSION_COOKIE_SECURE` is unconditional.
7. **The restore drill has not been run** (§8.1) and **a day of real traffic has not been
   observed** (§8.2). Both are written up as procedures with their timings left blank on
   purpose.
8. **Two owner decisions are open**: §7 option A (refactor `scheduling/views.py` so all
   13 modules compile — the guard fails loudly until the records are updated either way)
   and §8.4 (`die-on-term` vs. a mule-job-safe stop). Neither is a deployment fix; both
   are recorded with their evidence so the decision is about the trade-off, not the
   unknown.

The repository's own rule applies to this list: if one of those fails on the first real
machine, the fix belongs in `docker/`, the comment that explains why belongs next to it,
and this file gets the measured output.