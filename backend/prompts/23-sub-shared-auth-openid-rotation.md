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

### Prompt 23 — the auto-login credential is revoked (H2) — done

**Defect (§1 re-measured before writing).** The auto-login cookie carries `User.openid`
(`make_jwt`, `shared/views.py:418-423`, claims `{oid, exp}`; cookie max-age 4 weeks,
`base.py:352`) and `AutoLoginView` resolves it with `User.objects.filter(openid=...).first()`
(`shared/views.py:534`) — nothing else is checked, and nothing ever rotated the value, so a
copied cookie survived logout AND password reset for its full four weeks. `openid` was
unindexed and non-unique (`shared/migrations/0001_initial.py:97`), so every auto-login was a
sequential scan of `shared_user` and two rows could hold one openid (`.first()` then picks
arbitrarily). `verify_exp`: **enforced** — the decode at `shared/views.py:523-524` passes no
`verify_exp` override, PyJWT's default checks expiry, and `ExpiredSignatureError` answers
403 `Token is expired!` (`:526-528`); the ledger's S14 `verify_exp=False` wording is stale,
not re-propagated. The weakness-pinning assertion existed exactly where §1 said:
`test_logout_clears_the_session_cookies_and_needs_no_credentials` ended with
`assert users["boss"].openid is not None, "logout does not revoke the openid"`.

**Fix.**
- §2: `shared/views.py` gained `rotate_openid(user_pk, reason)` —
  `User.objects.filter(pk=...).update(openid=uuid.uuid4(), openid_2fa=False)`, narrow
  `except DatabaseError` → logged (`auth event=openid_rotation_failed`), never raised — and
  `_logout_credential_user_pk(request)` (session cookie via `check_authentication` first,
  then the auto-login cookie decoded exactly as `AutoLoginView` decodes it; `None` for
  anonymous callers). `LogoutView` rotates best-effort and keeps answering 200 for every
  caller; the nuisance-level CSRF consequence is in the view's comment and
  `docs/auth-flows.md` §7, flagged for 27. `PasswordResetView` rotates at **both**
  `set_password` sites (the `enforce_2fa=False` early path and the main path). The third
  `set_password` site (`shared/serializers.py:121`, registration) got a comment instead of
  rotation: a brand-new row cannot carry an outstanding credential. No admin-side password
  path exists in the four apps (grep re-run; `edit-profile` never writes `password`).
- §3: `shared/models.py:31` → `unique=True`, **no** `db_index=True` (PostgreSQL UNIQUE is a
  unique index; the combination is redundant — `manage.py check` passes either way, the
  choice is recorded in `test_user_openid_is_unique_not_null_and_indexed`). Hand-written
  `shared/migrations/0003_user_openid_unique.py` (the auto-generated
  `0003_alter_user_openid.py` was deleted): `RunPython(reassign_duplicate_openids,
  RunPython.noop)` **before** the `AlterField` — the lowest-pk row per duplicated openid
  keeps the value, the rest get `uuid.uuid4()` + `openid_2fa=False`, each reassignment
  logged `auth event=openid_duplicate_reassigned user=<name> migration=shared.0003` (the
  migration docstring states this logs those users out of auto-login). NULL handling proven,
  not assumed: NOT NULL in model, `0001_initial`, and the live column
  (`test_user_openid_is_unique_not_null_and_indexed` pins all three layers); even a NULL
  would be safe (PostgreSQL treats NULLs as distinct). Reverse is `RunPython.noop` with the
  one-line reason (you cannot un-rotate a value you did not record).
- §3 restore path: **measured, and no failure exists.** `UserBackupSerializer`
  (`fields = "__all__"`) exposes `openid` with `read_only=True, validators=[],
  required=False` (DRF's `editable=False` handling; probe `.tmp/probe_drf.py`, deleted with
  `.tmp`) — the archive *carries* openid but never *writes* it: an overwritten row keeps its
  own value, a new row takes the fresh default. A restore therefore cannot raise
  IntegrityError on openid; for the failures that do exist the HTTP route's shape is
  unchanged (`BackupRestoreProcess.run` catches everything → `logger.exception` + event-log
  `"Error: ..."`, a logged survivable failure, never an unhandled 500). No contract change
  needed, so no stop-and-ask. Two tests prove it end to end.

**Deviations from the prompt text.**
- §4.6 suggests `connection.introspection.get_indexes(...)` — that API no longer exists in
  Django 6.1. Used `connection.introspection.get_constraints(cursor, table)` instead (dict
  keyed by constraint name with `columns`/`unique`/`index`/`primary_key`), and introspection
  rather than `EXPLAIN` as §4.6 prefers — at fixture scale the planner may pick a sequential
  scan on a handful-row table, so an EXPLAIN assertion can pass by accident. Recorded in
  `prompts/90-session-log.md`.
- §6 counts "two assertions … replaced". The only weakness-pinning assertion in the suite
  was the logout test's single `openid is not None`; it is replaced by **two** stronger
  assertions (`openid != old_openid`, `openid_2fa is False`), each justified in the diff by
  a comment naming prompts/23 §4.1, and the docstring paragraph that explained why the
  openid is kept is rewritten. No test deleted anywhere.
- `ruff format` (Python 3.14, PEP 758) rewrote `except (jwt.PyJWTError, RuntimeError):` to
  the paren-less `except jwt.PyJWTError, RuntimeError:` — valid 3.14 syntax, left as the
  formatter's output (`ruff format --check` enforces it).

**Tests: 1149 → 1158 (+9), none deleted.** `tests/test_shared_auth.py` 31 → 36: the inverted
logout test, plus `test_H2_logout_revokes_the_auto_login_cookie_end_to_end` (login → capture
cookie → prove it works → logout → same cookie answers 403 `User not found!`, never a 500,
with both log events asserted), `test_H2_password_reset_revokes_the_auto_login_cookie`,
`test_H2_anonymous_logout_rotates_nothing` (200, no row moves),
`test_H2_two_users_cannot_hold_the_same_openid` (IntegrityError),
`test_H2_openid_column_carries_a_unique_index` (introspection).
`tests/test_migrations_baseline.py` 10 → 12:
`test_user_openid_is_unique_not_null_and_indexed` (model flags + live nullability + unique
index) and `test_openid_unique_migration_repairs_duplicates_forward_and_backward` (un-apply
0003, create 3 duplicates sharing one openid, apply: keeper keeps the value and its
`openid_2fa`, the other two are re-assigned with the flag reset and logged by name, index
lands; un-apply again: index gone, duplicates insertable; re-apply to leave the schema as
the suite expects). `tests/test_backup.py` 60 → 62:
`test_H2_restore_of_a_duplicate_openid_archive_resolves_the_duplicates` (a fabricated
pre-migration archive whose two rows share one openid restores cleanly, each restored user
ending with a distinct credential) and
`test_H2_restore_into_a_database_holding_another_user_with_the_archived_openid` (the
prompt's collision, constructed for real: archived user deleted, a different-pk user created
holding the archived openid; restore finishes, the restored row takes a fresh default, the
squatter is pruned, no `"Error:"` in the event log).

**Docs.** `docs/auth-flows.md`: §4's no-revocation note now scopes itself to the access
token and names the auto-login exception; §5 gained the revocation paragraph (mechanism,
rotating events, the revoked-cookie answer, what rotation does *not* do); §7 rewritten
(best-effort resolution, 200-always posture, the CSRF caveat, flagged for 27); the token
table's auto-login row now reads "yes since prompts/23 (H2)". `docs/api/shared.md`: the
auto-login cookie row (verify_exp corrected, uniqueness + rotation), the §2 `logout` /
`auto-login` / `reset-password` behaviour rows, and the §3 `logout` contract row; the
auto-login row's stale body-dump claim was also corrected (prompts/05 §3.8 already fixed
it — the code logs field *names* only, `shared/views.py:505-514`). `docs/ledger.md`: §8
gained the H2 row (`fixed`, guards named, residual noted); the S14 row gained a
**stale-parts** note (verify_exp wording, auto-login now revoked) pointing at 27 for the
rewrite — the row itself is untouched, per §5.

**Gates (all exit=0).** `manage.py check` · `makemigrations --check --dry-run` → "No
changes detected" · `tests/test_shared_auth.py::test_auto_login_openid_2fa_against_enforce_2fa`
passed (§2's gate proof) · trio (`test_shared_auth` + `test_migrations_baseline` +
`test_backup`) **110 passed** · full suite **1158 passed** (116 s) · `ruff check .` → All
checks passed! · `ruff format --check .` → 159 files already formatted · `migrate --plan`
shows `shared.0003` (Raw Python operation + Alter field). Not committed — awaiting the
user's go-ahead.

