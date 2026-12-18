# Auth flows as they run on this checkout (Phase 3b, prompts/05)

Measured first, then asserted: `tests/test_shared_auth.py` (28 tests) plus the 353
anonymous cells in `tests/test_shared_contract.py`. Everything below is the code as it is
*now*, with the Phase 3b fixes in place; where behaviour was deliberately left alone, that
is said in bold.

Numbers live in settings (`backend/settings/base.py`, overridable with the `AZURA_*`
names documented in `backend/settings_local.example.py`):
`AUTH_HANDOFF_SALT`, `AUTH_HANDOFF_MAX_AGE`, `AUTH_OTP_MAX_ATTEMPTS`,
`AUTH_LOGIN_FAILURE_LIMIT`, `AUTH_ATTEMPT_WINDOW`,
`AUTH_LOGIN_COOKIE_MAX_AGE`, `AUTH_AUTO_LOGIN_COOKIE_MAX_AGE`,
`AUTH_COOKIE_SECURE`, `AUTH_SINGLE_USE_RESET_TOKEN`.

## 1. Registration — `PUT /api/register`

Form: `name`, `email`, `username`, `password`. `UserSerializer` validates with
`isvalidEmail`, `validate_password` against `AUTH_PASSWORD_VALIDATORS`, and the model's
`UniqueConstraint(Lower('name'), Lower('email'))`. `create()` saves the row **inactive**,
generates `otp_base32`, then sends two "test" emails (synchronous, so a broken backend still
answers 500 `Email dispatch failed!!!` before the row exists), the **activation link** to
every superuser and the **verification link** to the registrant — the latter two are wrapped
in `transaction.on_commit` (prompts/05 §3.6) so a rolled-back registration cannot announce
an account that does not exist.

Response: `{"otp_auth_url": "otpauth://totp/..."}` — no cookies, no session. Embedded
URLs come from `DOMAIN` (activate) and `HOME` (verify).

Validation failures are HTTP 500 with the detail strings the frontend already parses
(`Password does not meet the requirements!`, `Not a valid email address!`, `Invalid input!`).
A duplicate on the *exact* email/name answers 500 whose body embeds
`user with this email already exists.`; a **case-variant** duplicate crashes inside
`validate_email`/`validate_name` (`self.initial_data['id']` is not sent by a register form)
and returns an HTML 500. **Not fixed**: prompts/05 §3.2 says report and propose only.

## 2. Activation versus email verification — two flags, two tokens

`GET /api/activate/<uidb64>/<token>` sets `is_active`;
`GET /api/verify/<uidb64>/<token>` sets `email_verified` and answers 302 to `DOMAIN`.
A user can be active-but-unverified or verified-but-inactive; the tokens come from
`token_generator` and `email_token_generator` (`shared/utils.py`).

Both views look at the **flag** before the token, so replay is masked rather than refused:
a replayed activation answers `Account is already active.`, a replayed verification
answers `Email confirmation token has already been used or is invalid.`. A token belonging
to another user answers the same invalid-token page, and an expired one
(`PASSWORD_RESET_TIMEOUT`, 3 days by default) likewise. Garbage uid/token answers
`Account activation failed.` / `Email confirmation failed.` — all of these HTTP 200 HTML,
which is the frozen shape of those two endpoints.

## 3. Password reset — request, admin variant, handler

`PUT /api/reset-request` `{email, locale}`: 200 plus one mail for a normal user, 404
`User not found!` for a missing one, 403 `...for superuser!` and 403
`...for controller! Contact admin for reset.` by role. **That difference is an
account-enumeration oracle** for a system whose usernames are 4-character codes —
reported, pinned in a test, **not fixed**. `PUT /api/admin-reset-request` requires a
superuser access token and skips the role refusals.

`PUT /api/reset-password/<uidb64>/<token>` `{password1, password2}` runs, in order:
equality (500 `Passwords are not identical!`), uid decode (500 `Could not read user
information!`), `password_token_generator.check_token` (500 `Invalid password reset
credentials!`), `validate_password`, `set_password`, a fresh `otp_base32` when 2FA is
enforced, then `{"otp_auth_url": ...}`. Missing password keys crash into an HTML 500.

**The reset token is replayable**: `PasswordTokenGenerator._make_hash_value` in
`shared/utils.py` hashes `email`, which a reset does not change, so nothing consumes the
link; it stays usable until `PASSWORD_RESET_TIMEOUT` expires it. Single-use is implemented
behind `AUTH_SINGLE_USE_RESET_TOKEN`, **default false = today's behaviour**: a client that
reloads its reset link would lose it, so it is a flagged contract risk.

## 4. Login — `PUT /api/login` `{email, password, auto_login}`

Email is matched **exactly** (`filter(email=email)`, no `iexact`), so a case-variant email
is `User account not found!`. Then `is_active` → `Account not activated!`, `email_verified`
→ `Email address not verified!`, `check_password` → `Incorrect password!` — every one HTTP
403 `{"detail": ...}` with no cookie. An absent body is 500 `Invalid input!`; an explicit
`null` field is 403 `Invalid input!`.

When 2FA applies (`not superuser or otp_base32 is not None`, and `Globals.enforce_2fa`
read through `globals_enforce_2fa()`, which **fails closed** when `Globals(pk=1)` is missing
or unreadable), the body is one opaque string: the `django.core.signing` handoff token
`login-otp` consumes. Otherwise `make_jwt` sets every cookie below.

| cookie (name comes from settings, never renamed) | holds | attributes now set deliberately |
|---|---|---|
| `HTTP_ONLY_COOKIE` | HS256 JWT access token | `httponly`, `samesite=Strict`, `secure=AUTH_COOKIE_SECURE`, `max-age=AUTH_LOGIN_COOKIE_MAX_AGE` (8 h) |
| `COOKIE`, `new_message`, `expiration` | frontend signals | `httponly` **off** (the frontend reads them), `samesite=Strict`, `secure`, same 8 h |
| `AUTO_LOGIN_COOKIE` | auto-login JWT (`oid` + `exp`) | `httponly`, `samesite=Strict`, `secure`, `max-age=AUTH_AUTO_LOGIN_COOKIE_MAX_AGE` (4 weeks) |

Access-token claims: `id`, `tag` (the 4-character code), `exp`, `stf`, `spr`, `res`, `acc`.
**There is no revocation list for the access token**: logout clears cookies only, so an
issued access token keeps working until it expires, and the payload does not bind to the
password, so a password change does not invalidate it either (ledger S14 — still open).
The **auto-login credential** is the exception since prompts/23 (finding H2): logout and
password reset rotate `User.openid`, and the auto-login cookie carries nothing but that
value, so rotation revokes every outstanding auto-login cookie for the user (§5, §7).
`COOKIE_VALUE` / `COOKIE_VALUE_STAFF` / `COOKIE_VALUE_ADMIN` are static shared secrets
used as *cookie values*: anyone who reads that cookie can present as logged-in to the
frontend, though nothing in the backend authorises on it. Left as an operator decision
(prompts/05 §3.4).

## 5. Auto-login — `PUT /api/auto-login`, cookie `AUTO_LOGIN_COOKIE`

`{oid, exp}` is decoded with `verify_exp` **on** (prompts/05 §3.7: the hand-rolled
"expiration check is incorrect" comparison is gone); an expired token raises
`ExpiredSignatureError` and answers `Token is expired!`, the same body as before. An
undecodable token answers `Token not valid!`; no cookie answers 500 `No token present!`
(frozen). `oid` is `User.openid`, a UUID. An **unknown** `oid` used to raise
`AttributeError` on `None` (HTML 500); it now answers 403 `User not found!`.

Then `openid_2fa` versus `Globals.enforce_2fa`: enforced and false → 403
`Two-factor authentication not verified for automatic login!`; enforced and true → session
cookies; not enforced → session cookies; **missing `Globals` row → enforced**. The
request body is no longer logged whole (it used to be — prompts/05 §3.8); only field
*names* and the media type are, which is also what keeps the frozen 415 for an unparseable
body reachable.

**Revocation (prompts/23, finding H2).** The cookie is the credential: `oid` is
`User.openid`, looked up with `User.objects.filter(openid=...).first()`, and nothing else
is checked. Rotating that column therefore revokes every cookie carrying the old value —
which is what `LogoutView` and `PasswordResetView` now do (`shared/views.py::rotate_openid`:
`User.objects.filter(pk=...).update(openid=uuid.uuid4(), openid_2fa=False)`; the 2FA flag
is reset with it, because the factor was earned by the credential being destroyed). A
revoked cookie then produces `AuthenticationFailed` — the ordinary 403 `User not found!`
and the log line `auth event=auto_login_unknown_openid` — which the frontend reads as
"not logged in" and answers with a normal login. The events that rotate: **logout** (any
caller whose session or auto-login cookie resolves), **password reset** (both
`set_password` paths), and **migration `shared/0003`** for pre-existing duplicate
openids (every re-assigned user is logged out of auto-login and logged as
`auth event=openid_duplicate_reassigned`). `openid` is also `unique=True` since that
migration, so the lookup is index-backed and cannot resolve to two users. What rotation
does **not** do: delete the cookie (the frozen response keeps it) or revoke an issued
access token (ledger S14 — still open for those).

## 6. OTP / 2FA — `PUT /api/login-otp` `{user_id, otp, auto_login}`

`user_id` is the handoff string from `login`, resolved by
`signing.loads(blob, salt=AUTH_HANDOFF_SALT, max_age=AUTH_HANDOFF_MAX_AGE)`; any failure
(forged, tampered, expired, wrong salt, unknown user) answers 403 `User not found!` with no
cookie, never a 500. The old key was `base64.b64encode((year+month+day).to_bytes(32,'big'))`
— about 100 possible keys, published in the source — and was not even Fernet-legal, so
**every** `login-otp` request answered HTTP 500 while the design was forgeable.

Two budgets close the oracle: `consume_handoff()` makes a handoff usable **once** (a wrong
OTP burns it, so another try requires a fresh `login`, i.e. the password check again), and
`count_auth_attempt('otp', uid)` caps attempts at `AUTH_OTP_MAX_ATTEMPTS` per user per
`AUTH_ATTEMPT_WINDOW`, cache-backed. Since prompts/22 (finding H1) the `prod` flavour uses
`DatabaseCache`, so both budgets are **per-deployment**: all four uwsgi workers
(`uwsgi/uwsgi.ini:12`) share one handoff marker and one counter. Before that the cache was
`LocMemCache` — per-process — so under uwsgi each budget was per-worker, quadrupling the
cap and letting a spent token replay against the other workers; `dev`/`test` still use
`LocMemCache`. The shared counter is shared but not atomic (`BaseCache.incr` is a
read-then-write; measured in prompts/22 §2.4) — it can under-count under concurrent
attempts against the same subject, never fabricate attempts; see `docs/ledger.md` §8. The
TOTP check pins the clock:
`totp.verify(otp, for_time=now, valid_window=1)` = **±30 s**, chosen over pyotp's default
window of 0 because real clocks drift; the budgets, not the window, bound brute force.
A user with no `otp_base32` still answers `Please reset password! Two-factor
authentication not set up fully!`.


## 7. Logout — `POST /api/logout`

Always 200 `{"message": "success"}`, for anonymous callers too, and it expires the session
cookie and the signal cookies. Since prompts/23 (finding H2) it also **rotates
`User.openid`** — revoking every outstanding auto-login cookie for the user whose
credential the request presents (§5). The user is resolved best-effort: the session cookie
first (`check_authentication` → `payload["id"]`), then the auto-login cookie itself
(decoded exactly as `AutoLoginView` decodes it → `payload["oid"]`). When neither resolves
(anonymous callers), nothing is rotated — the view cannot know whose it would be — and the
response is unchanged. The view stays incapable of answering anything but 200, and a
database failure during rotation is logged and swallowed, never raised: changing what
logout *does* was the point, changing what it *says* would be a contract change.

It does **not** expire `AUTO_LOGIN_COOKIE` itself (the frozen response deletes every
cookie except that one) and does not invalidate an issued access token: a stolen access
token keeps working until it expires (ledger S14 — still open for those). A third party
can therefore wipe another user's cookies — and, since H2, also force that user to log in
again, because the rotation lands on whoever the presented credential belongs to, not on
the caller. Nuisance-level CSRF, not account takeover: nothing is read and nothing is
granted, and it is strictly better than the status quo, where a copied auto-login cookie
survived logout for its full four weeks. Requiring credentials would be a contract
change, so it is reported, not done — flagged for prompts/27 (the ledger reconciliation),
as prompts/23 §2.1 asks.

## 8. `resend-token` — `GET /api/resend-token`

Superuser-only: JWT required, then `is_superuser` re-checked against the database. It
re-mints the access token **reusing `payload['exp']`**, so the lifetime is neither rotated
nor shortened, and it is not rate limited. Throttling it belongs with the §3.3 discussion
(shared cache backend or `django-axes`), which is an operator decision.

## Token table

| token | purpose | generator | lifetime | single-use? | comparison |
|---|---|---|---|---|---|
| activate | activation link | `shared/utils.token_generator` | `PASSWORD_RESET_TIMEOUT` (3 d) | effectively — the `is_active` flag flips first | `check_token` → `constant_time_compare` |
| verify | email-confirmation link | `email_token_generator` | `PASSWORD_RESET_TIMEOUT` | effectively — the `email_verified` flag flips first | `check_token` |
| reset-password | reset link | `password_token_generator`, hashes **email** | `PASSWORD_RESET_TIMEOUT` | **no by default** — replayable; yes behind `AUTH_SINGLE_USE_RESET_TOKEN` | `check_token`, plus a cache marker when strict |
| 2FA handoff | `login` → `login-otp` | `signing.dumps({"uid": ...}, salt=AUTH_HANDOFF_SALT)` | `AUTH_HANDOFF_MAX_AGE` (300 s) | **yes** — `consume_handoff` | signature, then cache marker |
| access JWT | session credential | `jwt.encode(..., SECRET_KEY, HS256)` | `AUTH_LOGIN_COOKIE_MAX_AGE` (8 h) | no — **no revocation list** | `jwt.decode`, `verify_exp` on, claims `require`d |
| auto-login JWT | `openid` session | same, claims `{oid, exp}` | `AUTH_AUTO_LOGIN_COOKIE_MAX_AGE` (4 weeks) | **yes since prompts/23 (H2)** — `openid` is rotated at logout and password reset (and at migration `shared/0003` for duplicates), with `openid_2fa` reset together; a revoked cookie answers 403 `User not found!` | `jwt.decode`, `verify_exp` on |

## Contract risks taken, and refusals

* **Taken:** `login` 500 → 200 + handoff for 2FA users; `login-otp` 500 → 403 (bad token)
  or 200 (valid); `auto-login` unknown `oid` 500 → 403 `User not found!`; the `Globals`
  read made explicit with the same answers as the old `except:` branches; cookie
  `expires=` replaced by explicit `max-age` plus settings-driven `secure`; the
  activation/verification emails moved to `transaction.on_commit`.
* **Refused (needs the user's decision):** uniform responses for `register` /
  `reset-request` enumeration; `AUTH_SINGLE_USE_RESET_TOKEN` on by default; requiring
  credentials at `logout`; a 429/throttle in place of the logging-only login-failure
  guard; renaming the `COOKIE_VALUE*` secrets; `django-axes`. (The "shared cache backend"
  formerly on this list was delivered by prompts/22: the `prod` flavour now runs
  `DatabaseCache`, so the auth budgets are per-deployment — see §6 and
  `docs/deployment.md` §5.2.)

