# 23 — Phase 8c: the auto-login credential is never revoked (`H2`)

You are working on the Azura-ELN Django backend at `/home/ronald/git/Azura-ELN/backend`
(`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2
for the environment facts. This is prompt `23` of the Phase 8 wave (`20-phase-8-hardening.md`);
read §0, §4 and §5 of that file first — **read it, do not implement it**.

**Preflight.** Must hold, or stop and tell me:

    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q tests/test_shared_auth.py > /tmp/auth.log 2>&1; echo "exit=$?"   # exit=0
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"                    # exit=0

## 0. Ground rules

- bash on Linux; append `; echo "exit=$?"` where an exit code matters and read it back.
- The `.venv` is already active — never `source .venv/bin/activate`.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first.
- **Ask me before:** `git push`/`reset`/`clean`; a non-scratch DB; `rm -rf` outside `.tmp`; a new
  runtime dependency; changing any URL path, verb, or response field.
- **The HTTP contract is frozen.** `logout` must keep answering `200 {"message": "success"}` for every
  caller, anonymous included. You change what logout *does*, not what it says.
- Read before you write.

## 1. The finding — measured, including what the ledger gets wrong

Auto-login is a JWT in a cookie:

    # shared/views.py:341-355 (make_jwt, when auto_login was requested)
    auto_payload = {"oid": str(user.openid), "exp": auto_expiration.timestamp()}
    ...
    max_age=settings.AUTH_AUTO_LOGIN_COOKIE_MAX_AGE      # 4 weeks (backend/settings/base.py:340)

and `AutoLoginView` (`shared/views.py:440-485`) accepts it by looking the user up **by that value**:

    payload = jwt.decode(token, settings.SECRET_KEY, algorithms="HS256", options={"require": ["oid", "exp"]})
    user = User.objects.filter(openid=payload["oid"]).first()      # :457

Three consequences, all verified:

1. **`verify_exp` is enforced.** `shared/views.py:446-449` uses PyJWT's default expiry check and
   handles `ExpiredSignatureError`. The ledger's S14 wording says otherwise; that wording is **stale**
   — do not re-propagate it. Correcting the ledger is prompt `27`'s job.
2. **Nothing rotates `openid`, so a copied cookie is good for four weeks and survives everything the
   user can do about it.** `LogoutView` (`shared/views.py:558-569`) only calls
   `response.delete_cookie()` for cookies the *client* presents — a thief who kept a copy is
   unaffected. A password reset (`PasswordResetView`, `shared/views.py:727` and `:735`) does not touch
   it either. The only way to revoke an auto-login credential today is editing the row by hand.
3. **`User.openid` (`shared/models.py:24`) has no index and no unique constraint**
   (`shared/migrations/0001_initial.py:97` agrees:
   `("openid", models.UUIDField(default=uuid.uuid4, editable=False))`), so every auto-login — the
   hottest authenticated path — is a **sequential scan of `User`**, and nothing stops two users holding
   the same `openid`, in which case `.first()` picks arbitrarily.

There is also a test that **pins the weakness**:
`tests/test_shared_auth.py:854` `test_logout_clears_the_session_cookies_and_needs_no_credentials` ends
with `assert users["boss"].openid is not None, "logout does not revoke the openid"`. §2 inverts it.

## 2. Task 1 — rotate `openid` where revocation is expected

Rotating `openid` invalidates every outstanding auto-login cookie for that user, because the cookie
carries the old value and the lookup at `:457` no longer matches. That is the mechanism; the log line
`auth event=auto_login_unknown_openid` (`:463`) already exists and is what you will see.

Rotate on, at minimum:

1. **`logout`** (`shared/views.py:558-569`). The view has no auth guard and answers 200 anonymously —
   keep both. So resolve the user **best-effort**: try the normal session credential
   (`check_authentication(request)` → `payload["id"]`), and if that fails try the auto-login cookie
   itself (`settings.AUTO_LOGIN_COOKIE`, decoded exactly as `AutoLoginView` does) → `payload["oid"]`.
   If neither yields a user, do nothing beyond today's cookie deletion. The view must stay **incapable
   of returning anything but 200**, as `tests/test_shared_auth.py:875-878` pins for an anonymous caller.
   Put the security consequence in a comment: a third party can already wipe another user's cookies
   (the existing docstring says so); after your change they can also force that user to log in again.
   Nuisance-level CSRF, not account takeover, and strictly better than the status quo — but say it, and
   flag it for `27`.
2. **Password reset confirm** (`PasswordResetView`, both `set_password` sites at `:727` and `:735`) —
   the standard expectation that changing a password ends existing sessions.
3. **Any admin-side password change you find reachable:** `grep -rn 'set_password' --include='*.py' .`
   and cover what that turns up.

Implementation constraints:

- Use `User.objects.filter(pk=...).update(openid=uuid.uuid4(), openid_2fa=False)` rather than
  read-modify-write, so two concurrent requests cannot resurrect a value. Explain in a comment that
  `update()` also sidesteps the `editable=False` question.
- **Reset `openid_2fa = False` together with it.** The flag means "2FA has been passed for automatic
  login" (`shared/models.py:25`) and gates `shared/views.py:478`; leaving it set keeps a second factor
  earned by the credential you just destroyed. Prove the gate still behaves by running
  `tests/test_shared_auth.py::test_auto_login_openid_2fa_against_enforce_2fa`.
- Keep the rotation inside the view's existing error posture: a DB failure must not turn logout into a
  500. Catch narrowly and log `logger.info("auth event=…", …)` in the file's established style.
## 3. Task 2 — make `openid` unique, indexed, and migrated honestly

Change `shared/models.py:24` to `unique=True` (in Django that both constrains and indexes; adding
`db_index=True` as well is redundant and may be flagged by the system checks — verify, and report
which you chose and why). Then write the migration (`shared/migrations/` holds `0001_initial.py` and
`0002_globals_singleton.py`, so yours is `0003_…`).

The migration is the part needing care: `unique=True` on an existing table **fails** if any duplicates
exist, and a failed migration during a deploy is an outage.

1. Add a `RunPython` **before** the `AlterField` that finds duplicate `openid`s and re-assigns a fresh
   `uuid.uuid4()` to every row except the one with the smallest primary key. Say in the migration's
   docstring that this **logs those users out of auto-login** — the correct outcome, and an operator
   reading the deploy log deserves to know.
2. `NULL` handling: read the model and `shared/migrations/0001_initial.py:97` first — non-nullable with
   a default, so `unique=True` is safe from that angle, but prove it rather than assume it.
3. `reverse` must be `migrations.RunPython.noop`, with a one-line reason: you cannot un-rotate a value
   you did not record.
4. **Test the migration forward *and* backward on data containing a duplicate.** Follow the conventions
   already in `tests/test_migrations_baseline.py`.

Then check the one place that writes `openid` from outside: the restore path. `UserBackupSerializer`
carries `openid` and `openid_2fa` (`tests/test_shared_files.py:1102-1103` documents that) and
`shared/backup.py::_restore_domain` upserts users at their original pks — under a uniqueness constraint,
restoring a profile archive into a database that already holds a *different* user with that `openid` now
raises. Determine what happens today, add a test for the post-constraint behaviour, and confirm the
answer is a logged, survivable failure rather than an unhandled 500. If the answer requires a contract
change, stop and ask me.

## 4. Task 3 — tests

`tests/test_shared_auth.py` is where the auth behaviour is pinned; its helpers (the `users` fixture,
`put()`, `cookie_header()`, the auto-login cookie builder around `:183`) already do what you need. Add:

1. **Invert the pinned weakness.** In `test_logout_clears_the_session_cookies_and_needs_no_credentials`
   (`:854`), replace `assert users["boss"].openid is not None, "logout does not revoke the openid"`
   with an assertion that `openid` **changed** and `openid_2fa` is now `False`, and rewrite the
   docstring paragraph that explains why the openid is kept.
2. **End-to-end revocation:** log in with `auto_login: True`, capture the auto-login cookie, log out,
   call `auto-login` with that same cookie → it must fail with `AuthenticationFailed` ("User not
   found!"), and must not be a 500.
3. **Rotation on password reset:** complete a reset through `reset-password/<uidb64>/<token>` and
   assert the outstanding auto-login cookie stops working.
4. **Anonymous logout still answers 200** and rotates nothing (it cannot know whose to rotate).
5. **Uniqueness:** two users with the same explicit `openid` raise `IntegrityError`; plus the
   migration-with-duplicates test from §3.
6. **The scan is gone.** At minimum assert the column carries a unique index by introspecting the
   schema (`connection.introspection.get_indexes(...)`, or an `Index Scan` in `EXPLAIN`). Be honest: at
   fixture scale the planner may prefer a sequential scan on a three-row table, and an `EXPLAIN` test
   that passes by accident is worse than an introspection-based one. Say which you used and why.

## 5. Task 4 — documentation

- `docs/auth-flows.md` — the authoritative description: what the auto-login cookie contains, that it is
  revoked by rotating `openid`, which events rotate it, that a revoked cookie produces
  `AuthenticationFailed` and therefore an ordinary login, and the third-party-nuisance caveat from §2.
- `docs/api/shared.md` — `logout`, `reset-password/*`, `auto-login`: behaviour, not wire shape. If the
  file documents S14 (missing `verify_exp`), mark that claim corrected and point at the decode call.
- `docs/ledger.md` — add an `H2` row (`fixed`, tests named) and note that S14's description is stale and
  will be rewritten by `27`. Do not restructure the ledger here.

## 6. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && mkdir -p .tmp && .venv/bin/python -m pytest -q tests/test_shared_auth.py tests/test_migrations_baseline.py tests/test_backup.py > .tmp/rot.log 2>&1; echo "exit=$?"; tail -3 .tmp/rot.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q > .tmp/all.log 2>&1; echo "exit=$?"; tail -3 .tmp/all.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py migrate --plan | tail -5; echo "exit=$?"

No test may be deleted. Two assertions are *replaced*, and each replacement must be justified in the
diff by a comment naming this prompt.

## 7. Report format

1. The §1 facts, re-measured — including your own reading of whether `verify_exp` is enforced.
2. The final `LogoutView` and the rotation helper, verbatim.
3. The migration, verbatim, plus the forward/backward/duplicate test output.
4. What happens to a user holding a valid cookie at the moment of rotation (status, body, log line) —
   measured, not reasoned.
5. The `openid` uniqueness interaction with profile restore, and the test that proves it.
6. Exactly which assertions you inverted, and why the new ones are stronger.
7. `git diff --stat`.

## Session log

*(fill this in when the prompt is finished)*

