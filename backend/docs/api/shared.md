# `shared` — endpoint contract (Phase 3a / prompt 04)

Frozen reference for every route declared in `shared/urls.py`. All routes hang off the
`/api/` prefix (`backend/urls.py` → `path('api/', include('shared.urls'))`) — the four
apps share one flat `/api/` namespace, so `shared`, `runsheets`, `resources` and
`scheduling` routes are siblings, not sub-trees.

## 0. How this was established

Two measurements were taken **before any code change**, against the scratch test database
created by pytest-django (`tests/conftest.py` → `AZURA_TEST_DB_NAME=azura_scratch_test`,
never `localhostdb`):

1. **Unauthenticated matrix** — 35 routes × 5 verbs (GET/POST/PUT/PATCH/DELETE) × 2 body
   variants = **350 requests**, no cookies, `Client(raise_request_exception=False)`. Now
   pinned in `tests/test_shared_contract.py` over
   `tests/fixtures/shared_unauthenticated_matrix.json` (§5).
2. **Authored shapes** — a valid auth cookie minted exactly as `LoginView.make_jwt` does
   (HS256 JWT signed with `settings.SECRET_KEY`, carrying the seven claims
   `check_authentication()` requires: `id, tag, exp, stf, spr, res, acc`), replayed as a
   **superuser** (`spr=true`) and as an **ordinary user** (`spr=false`) against the
   read-only routes, plus six junk-body probes. Recorded in §3 and §4.

Re-verify: `cd ~/git/Azura-ELN/backend && python -m pytest tests/test_shared_contract.py -q`

The two body variants matter and are not a test artefact to dismiss:

* **no-body** — a body whose media type DRF has no parser for (`application/octet-stream`).
  DRF only consults a parser when the body is non-empty, so the replay sends one opaque
  byte; the point is the **media type**. DRF then raises `UnsupportedMediaType` → **415**
  *before the view's own handler can run*. Where a view's `except:` swallows that, the
  observed code is the handler's code, not 415 — that is precisely how an input error
  becomes a 500.
* **json-junk** — a real `application/json` body `{"junk": "junk"}` → the view runs and hits
  its missing-key handler.
* For **GET** there is no body in either variant: Django's test client turns `data` into a
  query string, which DRF never parses, so every GET row is variant-independent. Both
  variants are pinned anyway, so the cross-product itself is part of the contract.

## 1. Auth model (what "auth required" means here)

| Mechanism | Where | Notes |
|---|---|---|
| Auth cookie | `settings.HTTP_ONLY_COOKIE = "http-only-insecure"` | HS256 JWT, decoded in `shared/views.py:check_authentication` |
| Auto-login cookie | `settings.AUTO_LOGIN_COOKIE = "http-only-insecure-auto-login"` | Only `AutoLoginView`; carries `User.openid` (claims `{oid, exp}`), decoded with `verify_exp` **on** — the ledger's S14 `verify_exp=False` wording is stale; corrected here, the ledger rewrite is prompts/27's job. The decode call is `AutoLoginView` in `shared/views.py`, pinned by `tests/test_shared_auth.py`. Since prompts/23 (H2) `openid` is `unique=True` and rotated at logout / password reset / migration `shared/0003` — that rotation is how this cookie is revoked, and a revoked `oid` answers 403 `User not found!` (`docs/auth-flows.md` §5, §7) |
| Frontend signal cookies | `settings.COOKIE = "cookie-Zqj5YCJlIUxyKfq"` (+ values `COOKIE_VALUE` / `_STAFF` / `_ADMIN`), `new_message`, `expiration` | Written by login/logout, never read by the backend |
| Session / `request.user` | **unused** | No view in the four apps reads `request.user` (measured: zero occurrences) |
| Privilege | `check_authentication_superuser(payload)` → claim **`spr`**; `check_authentication_staff(payload)` → claim **`stf`** | Claims are **trusted from the token**, never re-read from the DB (the DB check is commented out inside both helpers in `shared/views.py`; `check_authentication_staff` starts at `views.py:48`). `check_authentication_staff` is used by `resources/views.py` only — **no `shared` route checks `stf`** |

Observed cookie claims: `id` (user UUID), `tag` (random uuid4, never validated), `exp`,
`stf`, `spr`, `res`, `acc`. `tag` is generated at login and ignored on decode: it provides
no invalidation, so a stolen token stays valid until `exp`.

Status-code vocabulary (measured, not assumed):

| Situation | Code | Producer |
|---|---|---|
| Cookie missing / invalid / expired | **401** | `authentication_failed()` hand-built `Response`; body `{"detail":["Login credentials expired or not accepted! Please log out and in again!"]}` and it **deletes every cookie except the auto-login cookie** |
| Cookie valid, privilege claim missing | **403** | DRF `AuthenticationFailed`; body `{"detail":"Current account is not superuser!"}` (a *string*, not the list form used by 401) |
| Verb not implemented | **405** | DRF; `{"detail":"Method \"X\" not allowed."}` |
| Body content type DRF cannot parse | **415** | DRF `UnsupportedMediaType` — unless an `except:` in the view swallows it (§4) |
| Any `APIException('…!')` | **500** | DRF's `APIException.status_code` is 500 and `APIException` is the app's generic error type, so most *bad input* answers are 500, not 400 |
| Unhandled Python exception in a view | **500 as `text/html`** | Django's plain `Server Error (500)` page — **not JSON**; the frontend cannot read a `detail` key |
## 2. Security list — views with **no** authentication check at all

Deliberately first: every route below is reachable by an anonymous client.

| Route | View | Guard | Consequence |
|---|---|---|---|
| `login-otp` | `LoginOTPView` | single-use handoff token + attempt cap (S9 closed, prompts/05) | S9 (**closed**): `user_id` is now a `django.core.signing` handoff token keyed on `SECRET_KEY` — the date-keyed Fernet blob is gone; `consume_handoff()` makes it single-use and `count_auth_attempt` caps OTP attempts at `AUTH_OTP_MAX_ATTEMPTS` per user per `AUTH_ATTEMPT_WINDOW`. Since prompts/22 (H1) those budgets are **per-deployment**: `prod` caches through `DatabaseCache`, so all four uwsgi workers (`uwsgi/uwsgi.ini:12`) share one marker and one counter; `dev`/`test` remain per-process `LocMemCache`. The counter is shared but not atomic — see `docs/ledger.md` §8 |
| `register` | `RegisterView` | **none** | Public account creation, gated only by password validators + uniqueness |
| `login` | `LoginView` | **none** (it *is* the credential check) | Unbounded password attempts; an unknown email 500s instead of 401 (`user.is_active` on `None`) |
| `logout` | `LogoutView` | **none** | Any POST clears another user's cookies; the view is CSRF-exempt from Django's session CSRF because auth is cookie-JWT, not session. Since prompts/23 (H2) it also **rotates `User.openid`** for whoever the presented credential resolves to (session cookie first, then the auto-login cookie itself) — revoking every outstanding auto-login cookie for that user, anonymously-inclusive 200 response unchanged, DB failures logged and swallowed. The nuisance-level CSRF consequence (a third party can force another user to re-login) is documented in `docs/auth-flows.md` §7 and flagged for prompts/27 |
| `auto-login` | `AutoLoginView` | auto-login cookie, decoded with `verify_exp` **on** | S14, corrected: the `verify_exp=False` wording was stale (the decode enforces expiry — see the auth-model table above). What S14 still owns — the 8 h **access token** surviving logout and password change — is unchanged and still open; the **auto-login cookie** no longer survives them, since prompts/23 (H2) rotates `openid` at both (§7 row, `docs/auth-flows.md` §5). The request body is no longer dumped whole (it used to be — prompts/05 §3.8): only field *names* and the media type are logged (`shared/views.py:508-512`); the read of `request.data` still happens before any `try:`, which is what keeps the frozen 415 for an unparseable body reachable (`docs/auth-flows.md` §5) |
| `activate/<uidb64>/<token>` · `verify/<uidb64>/<token>` | `ActivateView` · `EmailVerificationView` | URL-embedded token only | One giant `except:` wraps the whole handler, so **every** failure answers **200 + HTML** (measured) |
| `reset-request` | `PasswordResetRequestView` | **none** | Unbounded reset-link issuance for any known email |
| `reset-password/<uidb64>/<token>` | `PasswordResetView` | URL-embedded token only | Missing `password1`/`password2` → uncaught `KeyError` → **500 HTML** (measured). Since prompts/23 (H2) a completed reset also **rotates `User.openid`** at both `set_password` sites, revoking the user's outstanding auto-login cookies — the same rotation logout uses; a DB failure there is logged and swallowed, so a completed password change never becomes a 500 |
| `get-time` | `TimeView` | **none** | Benign |

Everything else in `shared` needs the auth cookie. The 8 backup routes plus
`admin-register`, `get-profiles`, `edit-profile`, `delete-profile`, `edit-globals`,
`admin-reset-request` and `resend-token` additionally need `spr=true` (**403** otherwise,
measured). `user_profile`, `get-active-profiles`, `get-globals`, `send-message`,
`get-messages`, `delete-message`, `edit-profile-picture`, `delete-profile-picture` and
`files/profile_pictures/<path>` need the cookie only — **no privilege check**, so any
## 3. The contract table

"Response shape" is the success-path body. Shapes tagged *(measured)* were captured
against the scratch DB; untagged ones are derived from the serializer and labelled in §6.

| Path | Verbs handled | Auth | Request body keys | Response shape | Status codes |
|---|---|---|---|---|---|
| `register` | PUT | **none** | `name`, `email`, `password` (`username` forced to `email`, `otp_base32` generated) | `{}` when `Globals.enforce_2fa` is false, else `{"otp_auth_url":"otpauth://totp/…"}`; **empty body** (`Response(status=200)`) when `enforce_2fa` is false | 200; 500 `Invalid input!` *(measured)* / `Not a valid email address!` / `Password does not meet the requirements!` / `str(serializer.errors)`; 405 |
| `admin-register` | PUT | cookie + `spr` | `name`, `email`, optional `locale` | `{}` (`PasswordResetRequestMixin.send_email` return value) | 200; 401; 403; 404 `User not found!`; 500 `Invalid input!` / `Email dispatch failed!`; 405 |
| `login` | PUT | **none** | `email`, `password`, `auto_login`(bool) | 2FA branch (Fernet blob): body is a **bare JSON string** `"<blob>"` with **no cookies set**; cookie branch: **empty body** + cookies `http-only-insecure`, `cookie-Zqj5YCJlIUxyKfq`, `new_message`, `expiration` (+ `http-only-insecure-auto-login` only when `auto_login` is a JSON `true`) | 200 for a superuser whose `otp_base32` is `null` *(measured, with `enforce_2fa` both true and false)*; **500 HTML for every other user** *(measured — `Fernet(login_id_encryption_key)` at `views.py:344` raises `ValueError: Fernet key must be 32 url-safe base64-encoded bytes`, because `b64encode(32 bytes)` is 44 chars; so `login` cannot authenticate any non-superuser and no user that already has `otp_base32`)*; 403 `Invalid input!` / `User account not found!` *(measured: an unknown email answers 403, so there is no user enumeration)* / `Account not activated!` / `Email address not verified!` / `Incorrect password!`; 500 `Invalid input!` *(measured, missing keys — DRF's parse error is raised at `request.data` and caught by the view's `except:`, so this route never answers 415)*; 405 |
| `auto-login` | PUT | auto-login cookie | *(none read)* | **empty body** + cookies `http-only-insecure`, `cookie-Zqj5YCJlIUxyKfq`, `new_message`, `expiration` — and **no** refreshed `http-only-insecure-auto-login` cookie, so the 4-week auto-login token decays with no sliding expiry *(measured)* | 200 when `enforce_2fa` is false *(measured, regardless of `openid_2fa` — the 2FA gate is skipped entirely)*; 200 when `enforce_2fa` is true **and** `openid_2fa` is true *(measured)*; 403 `Two-factor authentication not verified for automatic login!` when `enforce_2fa` is true and `openid_2fa` is false *(measured)*; 403 `Token not valid!` / `Token is expired!` / `User not found!` / `Account not activated!` / `Email address not verified!`; 500 `No token present!` *(measured)*; 415 on an unparsable body *(measured — `print(request.data)` runs before any `try:`, so DRF's `UnsupportedMediaType` escapes)*; 405 |
| `login-otp` | PUT | **none** | `user_id` (Fernet blob), `otp`, `auto_login` | `{}` + the four login cookies (+ auto-login cookie when `auto_login`) | 200; 403 `Invalid input!` / `Account not activated!` / `Email address not verified!` / `Please reset password! Two-factor authentication not set up fully!` / `Two-factor authentication not verified!` / `User not found!`; 500 `Invalid input!` *(measured, missing keys)*; **500 HTML** when the blob fails to decrypt (`fernet.decrypt(convert_to_bytes)` at `views.py:432`, which raises `cryptography.fernet.InvalidToken`) or when the decrypted UUID matches no user (`staff = getattr(user,'is_staff')` at `views.py:439` on `None`) — both outside any `try:`; 405 |
| `user_profile` | GET, PUT | cookie, no privilege check | GET: none · PUT: optional `first_name`, `last_name` | GET *(measured)* `{"name","first_name","last_name","last_login","profile_picture","is_staff","is_superuser","restrict_access","runsheet_access"}` · PUT `{}` | 200; 401; 500 `str(serializer.errors)`; 405 |
| `logout` | POST | **none** | body ignored | *(measured)* `{"message":"success"}`; deletes every cookie **except** the auto-login one; since prompts/23 (H2) also rotates the caller's `openid` (revoking the auto-login cookie — behaviour in §2, `docs/auth-flows.md` §7) | 200; 405 |
| `activate/<uidb64>/<token>` | GET | URL token only | none | `text/html`: `Account activation failed.` *(measured)* / `Account is already active.` / `Account activation token has already been used or is invalid.` / `Account has been activated. The user was informed by email.` | **200 on every failure path** (giant `except:` → `HttpResponse(html)`); 405 |
| `verify/<uidb64>/<token>` | GET | URL token only | none | `text/html` `Email confirmation failed.` *(measured)* / `Email confirmation token has already been used or is invalid.`, or **302 → `https://settings.HOME`** | 200, 302, 405 |
| `reset-request` | PUT | **none** | `email`, optional `locale` | `{}` | 200; 404 `Invalid input!` *(measured)* / `User not found!`; 403 `Password reset request not allowed for superuser!` / `… for controller! Contact admin for reset.`; 500 `Email dispatch failed!`; 405 |
| `admin-reset-request` | PUT | cookie + `spr` | `email`, optional `locale` | `{}` | 200; 401; 403; 404 `Invalid input!` *(measured)* / `User not found!`; 500 `Email dispatch failed!`; 405 |
| `reset-password/<uidb64>/<token>` | PUT | URL token only | `password1`, `password2` | `{}` when `enforce_2fa` is false, else `{"otp_auth_url":…}` | **500 HTML** when the two keys are missing *(measured)*; 500 `Passwords are not identical!` / `Could not read user information!` *(measured)* / `Invalid password reset credentials!` / `Password does not meet the requirements!`; 404 `User not found!`; 415 on an unparsable body; 405 |
| `get-profiles` | GET | cookie + `spr` | none | list of `UserSerializer` objects — 14 keys: `id,name,email,last_login,is_superuser,is_staff,is_active,date_joined,first_name,last_name,username,email_verified,restrict_access,runsheet_access` (`password`, `otp_base32` are write-only → never returned) *(measured)* | 200; 401; 403 *(measured)*; 405 |
| `get-active-profiles` | GET | cookie only | none | list of `{"name","first_name","last_name","date_joined","profile_picture"}` *(measured — returns **every** active user to any authenticated user, no privilege check)* | 200; 401; 405 |
| `edit-profile` | PUT | cookie + `spr` | `id` + any of `id,name,email,is_active,is_staff,is_superuser,email_verified,restrict_access,runsheet_access` | the saved `UserSerializer` object (same 14 keys) | 200; 401; 403; 404 `User not found!`; 400 `Action not allowed. One superuser needs to remain!`; 500 `No user id provided!` *(measured)*; 500 with a **hand-built** body `{"detail":["<errors>"]}` from `tools.py:130-136` — note the list-wrapped string, unlike every other error shape |
| `delete-profile` | PUT | cookie + `spr` | `id` | `{}` | 200; 401 `Not allowed to delete your own superuser account!`; 404 `User not found!`; **500 HTML** when `id` is missing *(measured — `user_id = request.data['id']` at `tools.py:148` has no `try:` at all)*; 405 |
| `get-globals` | GET | cookie only | none | `{"id","locale","globe_area","timezone","fileserver_path","enforce_2fa","time"}` *(measured)* — `ical_password` is write-only → never returned; `time` is appended as ISO-UTC with `Z` | 200; 401; 405 — and **a second 200 with an empty body** when the `pk=1` row is missing (`except:` → `Response(status=200)` at `tools.py:177-178`; not measured, needs the row deleted) |
| `edit-globals` | PUT | cookie + `spr` | any `Globals` field | `{}` | 200; 401; 403; 500 `str(serializer.errors)`; 405 |
| `test-email` | **POST** only | cookie + `spr` | `email` | `{"message":"success"}` | 200; 401; 403; 500 `Not a valid email address!` / `Email dispatch failed!`; **500 HTML when `email` is missing** *(measured — `tools.py:224` does `return ParseError(...)`, it never raises; DRF then fails to finalize the exception object and Django emits `Server Error (500)`)*; 405 for GET/PUT/DELETE |
| `send-message` | POST, GET, PUT | cookie only | POST: `to_user` (a 4-char user **name**, not the id), `message` | POST `{}` | 200; 401; 500 `Invalid input!` *(measured)* / `Message is empty!` / `str(serializer.errors)` / `Not recipient of message to be deleted!`; 404 `User not found!`; 405 for DELETE/PATCH |
| `get-messages` | POST, GET, PUT | cookie only | GET: none | GET list of `{"id","date","from_user","message","new_message","to_user_id"}` *(measured — `date` is `%Y-%m-%dT%H:%M`, `to_user_id` is the UUID string)*; the GET also **marks every message of the requesting user read** and sets the `new_message` cookie | 200; 401; 405 |
| `delete-message` | POST, GET, PUT | cookie only | PUT: the body **is** the message id — a bare JSON value, not a key (`message_id = request.data` at `tools.py:337`) | `{}` | 200; 401; 404; 500 `Invalid input!` / `Not recipient of message to be deleted!`; 405 |
| `get-time` | GET | **none** | none | `{"time":"<ISO-UTC with Z>"}` *(measured with and without a cookie)* | 200; 405 |
| `edit-profile-picture` | PUT | cookie only, no privilege check | `profile_picture` (multipart upload; ≤ `PROFILE_PICTURE_MAX_UPLOAD_BYTES`, 64 kb by default; the stored name is generated from the email plus the extension the **sniffed** format earns — Phase 3d §2, prompt 07) | `{}` | 200; 401; 500 `str(str(serializer.errors))` for a rejected upload; 500 `{"detail":"The picture could not be saved!"}` for a storage failure *(Phase 3d §2: before, a storage failure escaped DRF and answered Django's HTML 500)*; 405. See §10 |
| `delete-profile-picture` | **DELETE** only | cookie only | none | `{}` | 200; 401; 405 — the only `shared` route served by `delete()`, so GET/PUT/POST are all 405 |
| `files/profile_pictures/<str:path>` | GET | cookie only, no privilege check | path converter `str` = `[^/]+`, so `..` **is** admitted (S15) | `FileResponse` — the raw bytes of a file contained inside `MEDIA_ROOT/profile_pictures`, with `Content-Type` from the bytes, `Content-Disposition: inline`, `Cache-Control: private, max-age=…`, `X-Content-Type-Options: nosniff`; **this is a file-serving route, not an API route** | 200; 401; **404 `{"detail":"Not found."}` for every refusal** *(Phase 3d / prompt 07 §1 — measured: before it was 500 HTML for `..`, `.` `%2e%2e`, a NUL byte or any missing name, and 200 for a symlink pointing at `MEDIA_ROOT/backups/`)*; 405. See §9 |


## 4. One view, several routes — the verb is **not** tied to the path

The unauthenticated matrix proves verb liveness without touching any privileged path:
a route whose verb is missing answers **405**, so a verb that answers 401 *has a handler*.
Every cell quoted below is measured, not inferred.

**`MessageView`** (`shared/tools.py:258`) implements `post` (send), `get` (list) and
`put` (delete), and `shared/urls.py` mounts the same class on **three** paths. All three
verbs are therefore live on all three routes:

| Route | Verb the frontend uses | Also live today |
|---|---|---|
| `send-message` | POST (send) | **GET** lists messages, **PUT** deletes a message |
| `get-messages` | GET (list) | **POST** *sends* a message, **PUT** deletes one |
| `delete-message` | PUT (delete) | **POST** *sends* a message, **GET** lists them |

All 9 cells measured **401** unauthenticated, i.e. every combination reaches a handler.
Consequence for prompts 05-07: the fix cannot be "restrict the verb" — that changes the
contract. Either the view grows a verb guard (405 on the wrong pair = still a contract
change, which per `00-CONTEXT.md` §0 I must be asked about), or the frontend stops using
the wrong pairs. `delete-message`'s `put` also reads `request.data` as a **bare JSON
value** (the message id), which is why a body of `{"id": 3}` does not delete message 3.

**`ExternalBackupView`** (`shared/services.py`) implements `get` (download) and `put`
(upload) and is mounted on **two** paths; it tells them apart **only by verb**, so both
verbs are live on both paths — measured: `GET` **and** `PUT` on
`download-profiles-external-backup` → 401, and `GET` **and** `PUT` on
`upload-profiles-external-backup` → 401. So `PUT /api/download-profiles-external-backup`
**uploads**, and `GET /api/upload-profiles-external-backup` **downloads**.

**Three routes whose "safe" verb writes** (GET → 401/200 measured):
`create-profiles-internal-backup`, `create-profiles-external-backup` and
`clear-profiles-backup-event-log-data` (deletes every `BackupEventLog` row). A browser
prefetch or a crawler can trigger them; the contract forbids re-verbing, so a guard
must be added rather than a verb changed.

## 5. Pinned unauthenticated matrix — `tests/test_shared_contract.py`

The 350 measured requests are committed as data in
`tests/fixtures/shared_unauthenticated_matrix.json` (one row per route/verb/variant:
`route`, `verb`, `variant`, `cookies`, `status`, `ctype`, `body`), and
`tests/test_shared_contract.py::test_unauthenticated_contract` is parametrised over all 350
rows, asserting status code, content type and (except for `get-time`, whose body carries the
clock) the exact body. Two further tests guard the fixture itself: every route declared in
`shared/urls.py` has a row and no row points at a route that no longer exists, and the
cross-product is complete (35 × 5 verbs × 2 variants = 350).

Re-verify: `cd ~/git/Azura-ELN/backend && python -m pytest tests/test_shared_contract.py -q`

Status codes over the 350 cells, recounted from the fixture:

| Code | Cells | Which |
|---|---|---|
| 405 | 262 | no handler for that verb — **44 of the 175 route/verb pairs are implemented** (44 × 2 variants = 88 non-405 cells); `PATCH` is implemented on **none** of the 35 routes |
| 401 | 68 | `authentication_failed()` — auth cookie missing (body is the list-wrapped `detail` string) |
| 500 | 8 | `register`/`login`/`login-otp` PUT (both variants: the swallowed parse error → `APIException('Invalid input!')`) and `auto-login` PUT json-junk (`No token present!`) |
| 200 | 8 | `logout` POST, `activate` GET, `verify` GET (200 **plus an HTML failure page**), `get-time` GET — 2 variants each |
| 415 | 2 | `auto-login` PUT and `reset-password/<uidb64>/<token>` PUT, no-body |
| 404 | 2 | `reset-request` PUT — `NotFound` for the missing `email` key |

The two variants differ for exactly two routes, and the reason is a code fact:

| Case | Codes | Reason |
|---|---|---|
| `auto-login` PUT | 415 / 500 | `logger.info("auto-login request body: %s", request.data)` (`views.py:367`) runs **before** any `try:` → DRF's `UnsupportedMediaType` escapes on an unparsable body; with a JSON body the view raises `APIException('No token present!')` → 500. Phase 3a replaced the `print` that used to sit there with this logger call: the read of `request.data` still happens at the same point, and the 415 is unchanged *(measured again after the change)* |
| `reset-password/<uidb64>/<token>` PUT | 415 / 500 HTML | same shape: `password1`/`password2` are read before the first `try:`; with a JSON body the `KeyError` is uncaught, so the answer is Django's HTML `Server Error (500)` page, not the app's JSON |
| `register`, `login`, `login-otp`, `admin-register`, … PUT | 500 / 500 | `request.data` is read **inside** a `try:` → DRF's parse error is swallowed and re-raised as `APIException('Invalid input!')` → **500** |
| every GET | identical | Django's test client sends GET `data` as a query string, which DRF never parses; the variants coincide |

The `register` / `login` / `login-otp` row is the single most important mechanical finding:
**the bare `except:` blocks are what turn DRF's 415/400 parse errors into 500
`Invalid input!`.** Narrowing such a block without changing the handler changes the
answer the frontend receives, so those sites are refused in §8 rather than narrowed
silently — and `tests/test_shared_contract.py` is the net that catches any such slip.

## 6. Shapes that could **not** be determined without running

Per the prompt's "do not guess" rule — each row states what is measured and what still
needs a state change:

| Route | What was needed | Status |
|---|---|---|
| `login` success body | a user that survives the Fernet branch | **measured** — only a superuser with `otp_base32 = null` reaches the cookie branch; every other user gets 500 HTML |
| `auto-login` success body/cookies | the Django test client refuses to replay `secure=True` cookies, so the auto-login cookie was **minted directly** with claims `{'oid','exp'}` | **measured** |
| `get-messages`, `get-profiles`, `get-active-profiles`, `get-globals`, `get-time`, `get-profiles-backup-status`, `get-profiles-backup-event-log-data`, `user_profile` | seeded rows + a minted cookie | **measured** |
| `get-globals` when the `pk=1` row is missing | deleting the `Globals` row | **not measured** — code says `except:` → `Response(status=200)` at `tools.py:177-178`, i.e. a **second 200 with an empty body**; flagged because the frontend must tolerate "200 with no body" |
| `edit-profile-picture` / `delete-profile-picture` success | a real multipart upload plus a file under `MEDIA_ROOT` | **`edit-profile-picture`: measured in Phase 3d §2** (200, empty body, one file under `MEDIA_ROOT/profile_pictures`, see §10 and the multipart-PUT trap that made this cell unmeasurable before: `Client.put(..., data={...}, content_type=MULTIPART_CONTENT)` stringifies the dict, `request.data == {}`, and the route answers **200 without writing anything**). **`delete-profile-picture`: still not measured** — its `{}` body is read from `Response(status=…)` at `tools.py` |
| `create-profiles-internal-backup`, `create-profiles-external-backup`, `restore-profiles-backup` success | pickle archives, a spawned `multiprocessing` child that **restores a database** | **not measured** — deliberately not run: those paths write files into the CWD and can drop tables in the database they point at |
| `upload-profiles-external-backup` success | an uploaded archive | **partly measured** — `PUT {"junk":1}` → 200 `{"last_update":"…"}` was captured, which also proves the archive deletion described in §3 |
| `download-profiles-external-backup` success | an existing external backup file | **not measured** — measured path is the failure: 500 `No existing backup found!` |
| `activate` / `verify` / `reset-password` success flows | a live token minted by the three generators in `shared/utils.py` | **not measured** — the failure branches were measured (`Account activation failed.`, `Email confirmation failed.`, `Could not read user information!`); the HTML strings are literals inside those two handlers — the failure literals sit at `views.py:485` and `views.py:522` — so no guessing is involved, but they were not exercised end-to-end |
| `edit-profile` success body | a superuser editing another user (write path) | **not measured** — `serializer.data`, the same 14 keys as `get-profiles` |
| `resend-token` | GET | cookie + `spr` | none | **empty body** *(measured)* with 5 cookies re-set; the auth token is re-signed with the **original** `exp` from the payload (`make_jwt(…, payload['exp'])`), so the window does not extend | 200; 401; 403; 405 |
| `get-profiles-backup-status` | GET | cookie + `spr` | none | `{"internal":{"last_update":"<%Y-%m-%dT%H:%M>"},"external":{"last_update":""}}` *(measured — a missing row yields `""`, it does not 404)* | 200; 401; 403 *(measured)*; 405 |
| `create-profiles-internal-backup` | **GET** | cookie + `spr` | none | `{"last_update":"…"}` | 200; 401; 403; 405 — **a GET that writes**: pickle temp files in the CWD plus a `BackupInternal` row |
| `create-profiles-external-backup` | **GET** | cookie + `spr` | none | `{"last_update":"…"}` | 200; 401; 403; 500 `No existing backup found to copy!`; 405 — also a writing GET |
| `download-profiles-external-backup` | GET **and PUT** (see §4) | cookie + `spr` | GET: none | `FileResponse` of `MEDIA_ROOT/<backup name>` | 200; 401; 403; 500 `No existing backup found!` *(measured)*; 405 |
| `upload-profiles-external-backup` | PUT **and GET** (see §4) | cookie + `spr` | `backup` (uploaded file; ≤50 Mb here) | `{"last_update":"…"}` | 200 — and **`PUT {"junk":1}` also returns 200** *(measured)*: every field is optional so `is_valid()` passes, `ext_instance.backup.delete()` removes the stored archive, then `save()` succeeds; 401; 403; 500 `str(serializer.errors)`; 405 |
| `restore-profiles-backup` | PUT | cookie + `spr` | the body **is** a JSON bool (`internal`?), not a key | `{}` | 200; 401; 403; 500 `Work on backup restore is already ongoing!` / `Backup type input error!` / `Backup restore initialization was not successful!` / `Backup restore was not successful!`; 405 |
| `get-profiles-backup-event-log-data` | GET | cookie + `spr` | none | list of `{"id","last_event","message"}` *(measured)* | 200; 401; 403; 405 |
| `clear-profiles-backup-event-log-data` | **GET** | cookie + `spr` | none | `{}` | 200; 401; 403; 405 — **a GET that deletes every `BackupEventLog` row** |

## 7. The helper layer — `shared/utils.py`

Phase 3a consolidated the duplicated helpers into `shared/utils.py`. The other apps already
import from `shared` (`resources/services.py:12` → `from shared.views import check_authentication…`,
`resources/assistant.py:14` → `from shared.assistant import RestoreBackupMixin, BackupEncryptionMixin`),
so `shared` is the repo's utility home; the helpers were the only thing missing there.

| Helper | Definition | Callers after the move |
|---|---|---|
| `get_globals()` | `shared/utils.py:49` | `views.py` (register, auto-login, login, reset paths) and `tools.py` (`GetGlobalsView`, `EditGlobalsView`) — it wraps the `Globals.objects.get(pk=1)` singleton read that was inline in seven places |
| `isvalidEmail(email)` | `shared/utils.py:58` | `views.RegisterView`, `tools.TestEmailView` — regex unchanged, the function only moved |
| `html_body` · `send_html_email` | `shared/utils.py:78` / `:93` | the reset-request, activation, verification, admin-register and test-email email paths, previously copy-pasted around `EmailMessage` |
| `logger = logging.getLogger("azura")` | `shared/utils.py:23`, and module-level in `views.py` / `assistant.py` | replaced the two `print()` calls; `grep -rnE '^\s*print\(' shared` now returns **0** |

Template paths inside `html_body`/`send_html_email` stay **relative to the current working
directory**, exactly as before: making them absolute would change which deployment
layouts work, which is out of scope for a mechanical pass. Recorded here and listed in
`docs/backup-duplication.md` as a deployment coupling.

### 7.1 Token generators — measured against the installed Django 6.1.4

`shared/utils.py` defines three subclasses of Django's `PasswordResetTokenGenerator`, each
overriding only `_make_hash_value`, exposed as three module singletons
(`token_generator`, `email_token_generator`, `password_token_generator`). The call sites
are `views.py:495` (activation), `:528` (verification), `:621` (password reset).

| Method | Signature in 6.1.4 | Consequence |
|---|---|---|
| `_make_hash_value` | `(self, user, timestamp)`; Django's own body ends in `f"{user.pk}{user.password}{login_timestamp}{timestamp}{email}"` → a **`str`** | the `str` these overrides return is still the shape the installed API expects: no drift |
| `make_token` | `(self, user)` → `_make_token_with_timestamp(user, self._num_seconds(self._now()), self.secret)` | stamps *now*, so a captured token can never be re-minted through `make_token` |
| `_make_token_with_timestamp` | `(self, user, timestamp, secret)` — 6.x passes the secret in explicitly | the overrides never touch it, so they stay valid across the 6.x API change |
| `check_token` | `(self, user, token)`; compares with `constant_time_compare`, walks `SECRET_KEY_FALLBACKS`, then enforces `settings.PASSWORD_RESET_TIMEOUT` | all three call sites go through it, and **no `==` on tokens exists anywhere** — asserted by `tests/test_shared_tokens.py` |

`PasswordResetTokenGenerator.__mro__` in 6.1.4 is `(PasswordResetTokenGenerator, object)`
— there is no `BaseTokenGenerator` in this version — which the same test pins.

### 7.2 `six` → `str`, and the goldens that prove it (prompt 04 §3.1)

`six.text_type` **is** `str` on Python 3, so the swap can only matter through the bytes
that reach `salted_hmac` — i.e. the hash input. `tests/test_shared_tokens.py` pins the
three hash inputs captured *before* the swap, for a user with
`pk = 11111111-2222-3333-4444-555555555555`, both flags false,
`email = someone@example.com`, at timestamp offset `726141211` (base36 `c0bq57`):

| Generator | Frozen hash input |
|---|---|
| `token_generator` | `"False"` + pk + `"726141211"` |
| `email_token_generator` | `"False"` + pk + `"726141211"` |
| `password_token_generator` | email + pk + `"726141211"` |

They match today's output byte-for-byte, which is the proof prompt 04 demands before
`six` may be dropped. `six==1.17.0` is therefore gone from `requirements.in` and
`requirements.txt`, and `tests/test_dependencies.py` now asserts
`"six" not in roots` so a re-introduction has to be a decision. Nothing else in the
repo imported `six`, and the pinned `python-dateutil==4.0.0` no longer depends on it.

The **token strings** the probe captured
(`c0bq57-9451666599b92c56dbdc584a7981efff`, `c0bq57-9451666599b92c56dbdc584a7981efff`,
`c0bq57-020d88e17b430c3c689c9fcc36f46e56`) are provenance only: `SECRET_KEY` is
deployment-local (`env("AZURA_SECRET_KEY", "")` at `backend/settings/base.py:63`,
overridden by the gitignored `backend/settings_local.py`), so a digest is
machine-specific. What the test pins instead is the deterministic mapping for an
explicitly supplied secret, the token shape
`base36(timestamp) + "-" + hexdigest()[::2]` (6 + 1 + 32 characters), and the two
`salted_hmac` inputs — `key_salt = django.contrib.auth.tokens.PasswordResetTokenGenerator`
and `algorithm = sha256`. A Django upgrade that changes either changes every
outstanding activation / verification / reset link, and the test fails loudly.

### 7.3 Findings handed to prompt 05 (reported, not changed)

* **Invalidation is a side effect of whichever field is hashed.** `TokenGenerator` hashes
  `is_active` — activating an account invalidates its own activation token, which is
  desirable; `EmailTokenGenerator` hashes `email_verified`; `PasswordTokenGenerator` hashes
  **`email`, a user-mutable field**, so editing someone's email invalidates the password-reset
  link already sitting in their inbox. Pinned by the test, deliberately not fixed here.
* **Activation and verification tokens coincide** while `is_active == email_verified`: both
  hash `"False" + pk + ts`, so both generators emit the same token for that user state.
  Pinned; the decision belongs to prompt 05.
* **The "valid up to three days" comments** (`views.py:118`, `views.py:620`) are true
  today **only because Django 6.1.4's default is `PASSWORD_RESET_TIMEOUT = 60 * 60 * 24 * 3`**
  (`global_settings.py:546`). No file under `backend/settings/` sets it, so the lifetime of
  activation, verification **and** reset links follows whatever a Django upgrade decides.
  If a fixed lifetime is wanted, it must become a project setting — a prompt-05 change.

## 8. Phase 3a mechanical ledger — applied and refused

The rule applied here is the one in `00-CONTEXT.md`: a mechanical change is allowed only if it
cannot move any response in §3 or the 350 cells of §5. Every applied site was re-measured with
`tests/test_shared_contract.py` afterwards; the full suite is green (419 tests) and
`python manage.py check` exits 0.

### Applied

| Change | Where | Why it cannot move a response |
|---|---|---|
| `six.text_type(...)` → `str(...)` | `shared/utils.py`, three `_make_hash_value` overrides | the hash inputs are pinned byte-for-byte in `tests/test_shared_tokens.py`; `six.text_type is str` on Python 3 |
| helper layer moved out of `views.py` / `tools.py` | `get_globals()` (`utils.py:49`) at 6 call sites (`views.py:177,348,401,631`, `tools.py:169,191`), `isvalidEmail` (`utils.py:58`), `html_body`/`send_html_email` (`utils.py:78`/`:93`) at 3 call sites (`views.py:132`, `views.py:504`, `tools.py:229`) | same statements, one definition; those routes' rows in §3/§5 are unchanged |
| `print(request.data)` → `logger.info("auto-login request body: %s", request.data)` | `views.AutoLoginView`, `views.py:367` | stdout vs the `azura` logger; `request.data` is still read at the same point, so the 415/500 pair for `auto-login` PUT is unchanged *(re-measured)* |
| `print(str(event_serializer.errors))` → `logger.warning(...)` | `shared/assistant.py` | a worker-process stdout line; no HTTP path touches it |
| bare `except:` → `except Globals.DoesNotExist:` | `views.py:181`, `tools.py:176`, `tools.py:192` | the `Globals` lookup is the only statement in those blocks that can raise, and the handler body is untouched |
| bare `except:` → `except (Globals.DoesNotExist, AuthenticationFailed):` | `views.AutoLoginView`, `views.py:405` | the two failure sources of that branch; it re-raises the same `AuthenticationFailed('Two-factor authentication not verified for automatic login!')` *(403 unchanged)* |
| duplicated `EmailMessage` blocks → `send_html_email(...)` | `views.py:132`, `views.py:504`, `tools.py:229` | reached only behind auth, so §5's 401/403 rows cannot be affected; subject and HTML body literals unchanged |
| unused imports removed (`ast.Pass`, `EmailMessage`, `re`) | `views.py`, `tools.py` | ruff-reported with zero remaining references; `ruff check shared` went from **65 → 61** findings, all pre-existing |

### Refused — would change a measured response

| Site | Measured behaviour a "cleanup" would change |
|---|---|
| every `except:` wrapping a `request.data` read | it is what converts DRF's 415/400 into **500 `Invalid input!`** (§5); narrowing it changes the status the frontend reads |
| `ActivateView` / `EmailVerificationView` giant `try:` | every failure answers **200 + HTML** (4 cells measured); narrowing turns them into 500s |
| `PasswordResetView` missing `password1`/`password2` | uncaught `KeyError` → **500 HTML** *(measured)* |
| `tools.TestEmailView` `return ParseError(...)` (returned, never raised) | **500 HTML** *(measured, `tools.py:224`)*; "fixing" it to `raise` answers 500 JSON instead |
| `tools.DeleteProfileView` `user_id = request.data['id']` with no `try:` | **500 HTML** *(measured, `tools.py:148`)* |
| `tools.ProfilePicturesView` `FileResponse(open(...))` | **500 HTML** on a missing file *(measured, `tools.py:410`)* — **superseded by prompts/07 §1**: the 500s became one 404 refusal, see §9 |
| re-verbing the writing GETs, or trimming `MessageView` / `ExternalBackupView` verbs | §4: the verb **is** the contract; only an explicit prompt-05/06/07 decision may change it |
| relative template paths in `html_body`, `tempNN.pickle` in the CWD, `MEDIA_ROOT` joins | deployment-coupled behaviour, not mechanical — see `docs/backup-duplication.md` |
| token field choices (§7.3), `PASSWORD_RESET_TIMEOUT`, `stf` never checked in `shared` | behavioural; prompt 05 owns them |

### 8.2 Inventory of every handler in `shared/`

Prompt 04 §5.2 asks for a report per site. Measured in this working tree: **74** bare
`except:` handlers — `views.py` 26, `tools.py` 22, `services.py` 17, `assistant.py` 4,
`serializers.py` 4, `utils.py` 1 — plus **four** narrowed ones (`views.py:181`,
`views.py:405`, `tools.py:176`, `tools.py:192`) and exactly **one** `except Exception …:`
(`assistant.py:183`). The `try:` body of all 74 was read; they fall into the groups below.

| Group | Sites | What can actually be raised | Response today | Verdict |
|---|---|---|---|---|
| **auth guard** — the `try:` wraps only `check_authentication*` | `views` 193, 575, 653 · `tools` 24, 35, 66, 81, 93, 142, 165, 185, 216, 247, 304, 333, 366, 387, 402 · `services` 29, 66, 117, 177, 199, 232, 263, 277 (26) | `AuthenticationFailed` from the helper, **and** anything the cookie/claim handling raises | `authentication_failed()` → **401** + cookie wipe (68 measured cells) | **refused**: today *any* exception answers 401; `except AuthenticationFailed:` would turn the others into 500 HTML |
| **user lookup** | `views` 226, 319, 385, 436, 558, 592, 617 · `tools` 103 (8) | `User.DoesNotExist` from `.get`, but also `AttributeError` where `.first()` yielded `None` and is used further down the same block | 404 `User not found!` / 403 / 500 per handler | **refused** — the bare handler is what catches the `None` dereference |
| **`Globals` singleton** | narrowed at `views` 181, 405 · `tools` 176, 192 · still bare at `views` 356, 638 (6) | narrowed sites: only `Globals.DoesNotExist` is reachable | empty-body 200 (`tools.py:177`) or fall-through that creates the row | **narrowed** where the lookup was alone; `views.py:356`/`:638` refused because those blocks also call `user.save()` / `set_password()` |
| **auto-login 2FA branch** | `views.py:405` | `Globals.DoesNotExist` and `AuthenticationFailed` | 403 `Two-factor authentication not verified for automatic login!` | **narrowed** to both — same response *(re-measured: 401 unauthenticated cell unchanged)* |
| **`request.data` read guard** | `views` 152, 163, 203, 309, 420, 548, 582, 626 · `tools` 43, 48, 223, 255, 338 (13) | DRF `ParseError` / `UnsupportedMediaType`, `KeyError`, `TypeError`, plus the password validators and serializers in the same block | **500 `Invalid input!`** *(measured)* or 500 HTML | **refused** — this handler *is* the contract (§5); narrowing changes the code the frontend reads |
| **URL token decode** | `views.py:612` | `force_str` / `urlsafe_base64_decode` failures on a malformed `uidb64` | 500 `Could not read user information!` *(measured)* | **refused** |
| **email dispatch** | `serializers` 81, 100, 142, 163 · `utils.py:117` (5) | `smtplib` / socket / `EmailMessage` errors | 500 `Email dispatch failed!` | **kept bare deliberately**; the consolidated one carries the comment `# REFUSED narrowing - see docs/api/shared.md §8` |
| **giant handlers** | `views` 376 (29 lines), 514 (27), 537 (13), 660 (9) · `tools` 268 (16) | everything the handler does: token check, user lookup, email send, redirect, save | **200 + HTML** for activate/verify, otherwise 500/403 | **refused** — narrowing splits one measured response into several |
| **cookie decode** | `views.py:39` (inside `check_authentication`) | `jwt.PyJWTError` variants | `raise AuthenticationFailed(...)` → 401 | **refused** here; prompt 05 owns the JWT error taxonomy |
| **backup services** | `services` 41, 48, 73, 124, 129, 185, 206 (object lookups), 248, 253 (`backuprestoreworker.__init__` / `.start`) | `DoesNotExist`, `multiprocessing` errors, serializer failures | 500 `No existing backup found…!` / pk=1 creation | **untouched** — `services.py` is prompt 06's file (`docs/backup-duplication.md` §7) |
| **worker internals** | `assistant` 149, 206, 221, 251 · `assistant.py:183` `except Exception as error_message:` | restore/decrypt/`multiprocessing` failures | the message is written into `BackupEventLog` as `Error: <str(error_message)>` and shown by `get-*-backup-event-log-data` | **refused** — narrowing changes what the event log, and therefore the frontend, can see |

## 9. Phase 3d (prompt 07 §1) — the profile-picture read

`shared/urls.py:34` mounts `GetProfilePictureView` on `files/profile_pictures/<str:path>`.
It **does** authenticate: the first statement of the handler is
`check_authentication(request)` (a `try:` whose handler returns
`authentication_failed(request)` — HTTP 401, the frozen body of §5, all cookies deleted
except the auto-login one). What it did not have was any **containment**: the supplied
segment went straight into `os.path.join(settings.MEDIA_ROOT, 'profile_pictures')` and
then into `open()`.

Measured against v1.34, authenticated, with a `MEDIA_ROOT` holding
`backups/int_bu_users.json` and a symlink `profile_pictures/link.png` aimed at it:

| supplied | v1.34 answer | now |
|---|---|---|
| `..`, `.`, `%2e%2e`, `...`, `..;` | **500 HTML** — uncaught `IsADirectoryError` / `FileNotFoundError` | 404 `{"detail":"Not found."}` |
| `x%00.png` (NUL byte) | **500** — uncaught `ValueError` | 404, same body |
| `..\backups\int_bu_users.json`, `..%252f…` | **500** | 404, same body |
| `link.png` (symlink inside the base) | **200**, body = the internal user backup | 404, same body |
| `svg-as-png.png` (SVG bytes), `page.png` | **200 `image/png`** — type taken from the name | 404 (the sniff rejects it) |
| `big.png` (2 Mb) | 200, no cap, no `Cache-Control` | 404 (over `PROFILE_PICTURE_MAX_SERVE_BYTES`) |
| `..%2f…`, `/etc/passwd`, `....//…` | 404 — **by the URL matcher**, not the view | 404 |
| no cookie at all, any name | 401 | 401, byte-identical body |

So the escape that actually read data needed no `..` at all: one segment naming a
symlink. Percent-decoded `..` arrives at the view (`%2e%2e` → `..`), while percent-encoded
slashes decode **before** the URL match, which is why `<str:path>` — not the view — was
the only thing standing between a client and `MEDIA_ROOT/backups/`.

The three belts now (`shared/utils.py`, used by `tools.GetProfilePictureView`):

1. `resolve_profile_picture_path()` — rejects NUL bytes, absolute/drive/UNC paths and any
   separator outright, then compares `os.path.realpath` results with
   `os.path.commonpath([base, target]) != base`, requires a regular file and applies
   `settings.PROFILE_PICTURE_MAX_SERVE_BYTES`.
2. `profile_picture_content_type()` — Pillow reads the magic bytes; only BMP/GIF/JPEG/PNG/WEBP
   are servable, so SVG, HTML and unknown types are refused instead of rendered in-origin.
3. `inline_content_disposition()`, plus `Cache-Control: private, max-age=N` where
   `N` is `settings.PROFILE_PICTURE_CACHE_MAX_AGE`, plus
   `X-Content-Type-Options: nosniff`.

Every refusal is the **same** HTTP 404 with the same body, so the route cannot be used
as an oracle for what exists outside `profile_pictures/`. Guards: `tests/test_shared_files.py`
(19 tests of §9's own; the file now also holds prompt 07 **§2**'s 23 — see §10; 10 of the 19 fail
against v1.34, including the symlink and the 200-for-SVG cells).

**Proposed, not done** (prompts/07 §1.5, and a contract change per §0/§4 — the frontend
is frozen and `00-CONTEXT.md` §4 freezes paths, verbs and status codes):

* serve `MEDIA_ROOT` statically (uwsgi `--static-maps` / nginx) and drop the route, or
* keep the route but make it answer a **signed** URL (`django.core.signing`) that
  carries the user id, so the URL itself is the authorisation;
* per-user enforcement is **not** available without a contract change either:
  `get-active-profiles` returns `profile_picture` for every active user to any
  authenticated user (§3), so the client must be able to fetch any user's picture.
  The enforcement that was made real is therefore containment, type and size —
  not ownership.




## 10. Phase 3d (prompt 07 §2) — the profile-picture **write**

`shared/urls.py` mounts `EditProfilePictureView` on `PUT edit-profile-picture` and
`DeleteProfilePictureView` on `DELETE delete-profile-picture`. Nothing about their
paths, verbs, status codes or bodies changed; what changed is what a request is
allowed to make the server write.

**Before** (`shared/serializers.py:228-239`, `shared/tools.py:373-376`, measured
2026-12-10 with a correctly encoded multipart body):

```python
if value.size > 64 * 1024:
    raise serializers.ValidationError("File size is too large! Max 64 kb!")
filename = str(self.instance).replace("@", "-at-")
value.name = filename + "." + value.name.rsplit(".", maxsplit=1)[1]  # ← the client's extension
```
```python
if serializer.is_valid():
    user.profile_picture.delete()  # the picture is gone from here on
    serializer.save()
```

Measured acceptance of that code: `x.ps` (PostScript), `x.eps` (EPS with an `exec`
payload) and `x.tif` were **accepted and written** — DRF's `ImageField` admits every
extension Pillow has a decoder for, and the serializer then used the client's own
extension verbatim. A PNG with an appended `<html>…</html>` payload was stored **verbatim**
(113 bytes, `<html` still inside it). A JPEG with EXIF was stored **byte for byte**
(699 in, 699 out) and tag `0x0131 = 'Azura-ELN camera'` read back out of `MEDIA_ROOT`
— the same file the §9 route can serve to any authenticated user. Only `evil.svg`,
`page.html` and an extension-less name were refused, and that was DRF's own check,
not this project's. `FILE_UPLOAD_MAX_MEMORY_SIZE` / `DATA_UPLOAD_MAX_MEMORY_SIZE`
appeared in **no** settings module, so Django's `2 621 440` default governed every
request body. A storage failure (`OSError`) escaped DRF's dispatch → Django's HTML 500,
after the old picture had already been deleted.

**The multipart trap that made this whole route hard to test**: a PUT with
`data={"profile_picture": <file>}, content_type=MULTIPART_CONTENT` is parsed, the
body is parsed, and *no file is in `request.data`* — Django builds `POST`/`FILES`
only for `POST` (`HttpRequest._load_post_and_files` returns empty dicts for other
verbs), and the test client identity-checks the sentinel so the dict is stringified.
Measured: a 67-byte body, `request.data == {}`, HTTP **200**, nothing written. Every
upload in `tests/test_shared_files.py` §10 is therefore encoded with
`encode_multipart(BOUNDARY, {...})` and passed as bytes (219 bytes for the same picture).

**What is enforced now** (`shared/utils.py`, `ProfilePictureSerializer.validate_profile_picture`,
`EditProfilePictureView.put`), in this order:

1. **Bytes before pixels.** `settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES` (64 kb by
   default; the wording of the frozen message is kept) before anything is decoded, and
   `settings.PROFILE_PICTURE_MAX_IMAGE_PIXELS` (4 Mb of pixels) before the full decode —
   a solid `4000×4000` PNG is 24 354 bytes on disk and 16 million pixels, and Pillow's
   own bomb detection only *warns* below 22 369 621 pixels. The re-encoded bytes are
   capped again, so what sits in `MEDIA_ROOT` can be smaller than the upload but never
   bigger than the ceiling.
2. **Format from the bytes.** `reencode_profile_picture()` opens the upload with Pillow
   and requires the sniffed format to be one of `PROFILE_PICTURE_UPLOAD_EXTENSIONS`
   (BMP/GIF/JPEG/PNG/WEBP) — the same key set `PROFILE_PICTURE_MIME_TYPES` in §9 serves,
   so upload and serving agree for the first time. `x.ps`, `x.eps`, `x.tif`, `evil.svg`,
   `page.html` and a truncated header all land in one refusal. **The extension is not
   part of the trust decision at all**: nothing in the write path reads it, so DRF's
   Pillow-wide extension list can neither admit a format the sniff refuses nor block
   one it accepts — a `.bmp` name carrying PNG bytes is stored as `.png`, and a `.tif`
   name carrying TIFF bytes is refused.
3. **Re-encoded, not copied.** `image.load()` decodes fully, so an appended payload
   is never read; the `save()` is what drops it, and `image.info.clear()` before the
   save is what leaves EXIF — including the GPS sub-IFD — out of the file. Measured
   after: the stored JPEG carries no `Azura-ELN camera`, `getexif()` is empty, and the
   polyglot PNG has no `<html` in it. A polyglot is *sanitised* rather than refused:
   its header is a genuine PNG, §9 already chose to serve such a file as
   `image/png` + `nosniff`, and after this step the artefact is strictly smaller than
   the upload. Multi-frame GIF/WEBP keep only their first frame.
4. **The name is generated, never read.** `profile_picture_upload_name()` derives it
   from the row (`boss@example.com` → `boss-at-example.com`, the measured convention §9's
   tests and the rows already on disk use), scrubbed to `[A-Za-z0-9._-]`, no leading
   dot, cut below the `ImageField`'s 100-character column, plus the extension the sniffed
   format earns. The upload's own filename reaches **no** path: `../../escape.png`,
   `a/b/c.png`, `x.png.png`, `C:\x.png` all collapse onto the one generated name, and a
   hostile email (`"../backups/x"@example.com`, `"a/b"@example.com`, `..@evil".example.com`,
   a 120-character local part) cannot steer it out of `profile_pictures/`. §9's read
   route serves exactly those generated names, which is the proof they are single
   segments.
5. **Replacement, not deletion.** `previous_name` is captured, `serializer.save()` runs
   first, then `finalize_profile_picture_write()` retires the file that was replaced:
   same format → one atomic `os.replace` into the deterministic name, so Django's
   `get_available_name` random suffix (`boss-at-example_jUY28BD.com.png`, measured before)
   never reaches the frontend and exactly one file per user exists throughout;
   format change → the name moves with the extension and the old file is deleted.
   `(OSError, SuspiciousFileOperation, ValueError)` from the save is answered with
   `500 {"detail":"The picture could not be saved!"}` and logged to the `azura` logger;
   the previous picture, its file and the column pointing at it are untouched.
   `delete-profile-picture` is unchanged: it has no replacement to protect, and it
   takes no body at all.
6. **Request-body ceilings pinned**: `FILE_UPLOAD_MAX_MEMORY_SIZE` (1 Mb) and
   `DATA_UPLOAD_MAX_MEMORY_SIZE` (2 Mb), each with an `AZURA_*` name in
   `tests/test_settings.py`'s `ENV_VAR_DOC` and in `backend/settings_local.example.py`.

A **JSON body carrying a storage path instead of an upload** is refused by DRF
(`The submitted data was not a file. Check the encoding type on the form.`) inside
the frozen `500 str(str(serializer.errors))` envelope, for `backups/int_bu_users.json`,
`../backups/int_bu_users.json`, a real stored picture name and `/etc/passwd` alike, and
nothing is written. Combined with the §9 audit, the file reads in `shared` remain
exactly two: `FieldFile.open()` on the row's own name, and the contained
`files/profile_pictures/<str:path>` route — no upload path reads storage by name, and
`os.path.join` never receives a value out of `request.data` (pinned by
`test_the_upload_path_never_builds_a_path_from_the_client`).

**Proposed, not done** (each is a contract change per §0/§4):

* `PUT {}` — an empty or key-missing body — is a silent **no-op 200** today (measured
  before and after); returning 400 would add a status the 350-row matrix does not hold.
* `413`/`415` would be the honest status pair for an oversized or non-picture upload,
  but this route's frozen error family is `500 str(str(serializer.errors))` and the
  frontend parses that string, so only the *wording* inside it changed.
* Refusing a polyglot outright (comparing the decoder's consumed length with the upload
  length) is available for PNG/GIF, but JPEGs legitimately carry trailing bytes, so it
  would reject real pictures; sanitising was chosen instead.
* Making the stored name opaque (`profile_pictures/<user-id>.png`) would decouple the
  URL from the email entirely; §9's contract rows and the rows already on disk use the
  email-derived convention, so that decision belongs to the frontend owner.
* Narrowing DRF's own extension gate — declaring
  `profile_picture = serializers.ImageField(required=False, allow_null=True,
  allowed_extensions=('.bmp', '.gif', '.jpg', '.jpeg', '.png', '.webp'))` on
  `ProfilePictureSerializer` — would only change the *wording* of a refusal that the
  magic-byte sniff already makes, and it re-derives the field's `required`/`allow_null`
  semantics by hand (the model field is `blank=True, null=True`), which is a way to
  introduce a contract change while pretending to harden. Not done; the sniff is
  load-bearing, the extension is not.

## 11. Phase 3d (prompt 07 §5) — `MessageView`: one class, three routes

`shared/urls.py:28-30` mounts **the same class** on `send-message`, `get-messages` and
`delete-message`, and `MessageView` implements `post` (send), `get` (list) and `put`
(delete). The verb decides the job, not the path — which is why "restrict the verb"
is not a lever here, and why prompts/07 §5.1's "what happens when the wrong verb
arrives" question has an uncomfortable answer: **the right job runs**.

### The verb × route matrix (authenticated; measured 2026-12-10)

| | `send-message` | `get-messages` | `delete-message` |
|---|---|---|---|
| `POST` | **sends** (the intended job) | sends | **sends** — a message, not a delete |
| `GET` | **lists** the caller's messages | **lists** (the intended job) | lists |
| `PUT` | **deletes** the message whose bare id is the body | deletes | **deletes** (the intended job) |
| `PATCH` / `DELETE` | 405 `Method "…" not allowed.` | 405 | 405 |

Six of the nine live cells are the wrong job for the path they arrived on. Fixing that
would add or remove a status on a route the frontend calls, so it is recorded here and
left alone — `tests/test_shared_files.py::test_the_three_message_routes_are_the_same_class_and_only_two_verbs_are_405`
pins the matrix so a later "clean up the verbs" cannot pass unnoticed. Anonymous
requests are 401 on all three (the §5 matrix).

### Where the ownership scoping actually sits

| Action | Enforcement | Can user A touch user B's rows? |
|---|---|---|
| read (`get`) | `Message.objects.filter(to_user_id__exact=payload['id'])` (`tools.py:392`) | **No** — and the read-marking `messages.update(new_message=False)` (`:398`) is *that same filtered queryset*, so listing your own messages cannot clear another user's unread flag |
| delete (`put`) | `get_object_or_404(Message, id=message_id)` (`:426`) **then** `if not str(message.to_user_id.id) == payload['id']: raise APIException('Not recipient of message to be deleted!')` (`:428-429`) | **No** — but the check runs *after* the fetch, so a cross-user delete answers **500** with that detail and the row survives, where an honest answer would be 404. Being a superuser does not reach the check. |
| send — recipient | `to_user` is a 4-character **name**, resolved with `User.objects.get(name=…)` (`:343`); the FK is then written from that row | **No** — an injected `to_user_id` in the body is ignored; the name match is exact, so `"BOSS"` is 404 `User not found!` |
| send — sender | `form['from_user'] = payload['tag']` (`:338`), i.e. the sender's own signed-cookie claim | **No over the API** — a body carrying `"from_user": "<someone else>"` stores the sender's own name. The column's real weakness is that it is not *bound to a row* at all. |

### Proposed, not done

* **Fold the delete's recipient check into the lookup** (`filter(id=…, to_user_id=payload['id'])`)
  — it would remove the fetch-before-check and turn the 500 into a 404, but §3 row 114 records
  the 500 as measured behaviour.
* **Make `from_user` a second `ForeignKey` to `User`.** It is `CharField(max_length=4)`
  today (prompts/07 §5.3), so a deleted user's 4-character name can be reused by a later
  account and a historical message then points at the wrong human. The conversion is a model
  change: a second FK needs a `related_name`, existing rows need a name lookup that may no
  longer resolve, and an `on_delete` would start deleting messages that today survive.
  The same argument is in the `Message` model docstring.
* **Paginate `get-messages`** if it is ever expected to grow (§5.5): the response is a bare
  JSON array plus the `new_message` cookie, so any envelope would change the shape.
* **Validate `message` before stripping HTML tags.** Order at `:334-355` is empty check →
  `re.sub(CLEANHTML, '', …)` → serializer → the model's `max_length=255`. Because stripping
  happens first, a tag-wrapped 280-character message is accepted and stored stripped: tags
  are a way to smuggle content past the cap, and the user's text is silently rewritten.

### What did change

The broadcast branch (`to_user` empty → superuser only → one row per active user) used to
alias the same dict into every iteration (`form_copy = form`) and to leave the rows it had
already inserted behind when a later recipient was rejected — a partial write of the same
class prompt 06 §3.1 fixed for backups. It is now `dict(form)` inside
`transaction.atomic()`; the response of both paths is unchanged (200, or the same 500).

## 12. Phase 3d (prompt 07 §4) — the `Globals` singleton

`Globals` (`shared/models.py`) is one row, `pk=1`. Nothing in the project used to
insert it — not `0001_initial`, not `createsuperuser`, not a fixture — and **every**
read of it is wrapped in a handler, so on an install where the row was never created
the failure is silent: the timezone helpers fall back to `Europe/Amsterdam`, the iCal
feed answers as if it had an empty credential, and `globals_enforce_2fa()` decides 2FA
by whichever handler happens to run. A fresh deployment therefore had a database whose
global settings did not exist, and `GET get-globals` answered **HTTP 200 with an empty
body** (§3 row 109; §6 lists it as the one shape the frontend has to tolerate).

| prompts/07 §4 | Done | Why, or why not |
|---|---|---|
| "create the singleton if missing" | ✅ `shared/migrations/0002_globals_singleton.py` — a `RunPython` `get_or_create(pk=1)` on the historical model (`apps.get_model`), reverse `RunPython.noop` | Creating it at `migrate` fixes every deployment this project migrates into, with no contract in the loop. `noop` in reverse because `unmigrate` must not delete a row an operator configured since (it holds `ical_password` and `enforce_2fa`) — that would take the feed down. The model's defaults are the fail-closed ones: `enforce_2fa = True`, empty credential. |
| "add `get_or_create(pk=1)` to `shared/utils.py`" | ✅ `ensure_globals_row()` | The helper exists for a caller that **wants** the row — a management command, a test, a repair script. |
| "**use it everywhere**" | ❌ refused for the read path | Every read site's existing handler is itself a measured answer of the frozen contract: `get-globals`'s empty 200 (§3 row 109), `globals_enforce_2fa()`'s fail-closed answer pinned by `tests/test_shared_auth.py::test_missing_Globals_row_enforces_2FA_instead_of_opening_the_gate`, and the `Europe/Amsterdam` fallbacks at `scheduling/utils.py:157` / `runsheets/utils.py:133`. A row created on first read is indistinguishable from a row an operator configured — worse than the bug for 2FA. `get_globals()` therefore keeps raising `Globals.DoesNotExist`, and `test_no_handler_on_the_read_path_silently_creates_the_row` counts the four strict `Globals.objects.get(pk=1)` idioms and asserts zero helper calls from application code. |
| "confirm `EditGlobalsView` is superuser-guarded" | ✅ confirmed | All six writable fields answer 403 `Current account is not superuser!` and change nothing. The token that decides is the **`spr` claim in the signed cookie** (`views.py:66`); its database re-read is commented out (`views.py:71-77`), so a demoted account keeps its privileged cookie until it expires — that staleness is prompt 05's, recorded here only. |
| "confirm `ical_password` is write-only" | ✅ confirmed, with the sharp edge | `write_only` is **response-side only**: `PUT {"ical_password": "written"}` as a superuser → 200 and *is stored* (that is how the credential is set at all), while `get-globals` never returns it. A superuser who forgets it can only reset it. |
| "`ical_password` arrives as a query parameter" | ✅ reported, not changed | `scheduling/views.py::get_feed_password()` reads and caches it, and `EventFeed` compares it **with `==`** against `urlparse(request.get_full_path()).query` — a shared static secret in a URL, so it lands in access logs and `Referer` headers. Prompt 18 owns that contract. |
| "`fileserver_path` is joined into a path" | ❌ the premise does not hold, and it is now a guard test | An AST scan of the four apps finds **no attribute read of `fileserver_path` anywhere**: the value is a display string. What *is* live — a superuser may store any string (`"../../etc/aliases"` accepted verbatim) and **every authenticated user reads it back** from `get-globals`. So the traversal/UNC risk is latent, not live; `test_nothing_in_the_tree_consumes_fileserver_path_yet` fails if a future feature wires the value into `os.path.join` / `open()` / an SMB client without a decision written down, and the containment helper to copy is `shared/utils.py::resolve_profile_picture_path`. A write-time validator would turn this 200 into the route's 500 envelope → proposed, not done. |
| "unknown keys / wrong-typed values" | ✅ measured | `PUT {"zzz": 1}` → **200**, nothing changes (`partial=True`), so a typo in an operator script is silent; a wrong-typed value for a real field is the route's own family, `500 str(serializer.errors)` (§3 row 113). Refusing unknown keys would add a status the route has never answered → proposed, not done. |

**Side effect worth knowing.** The seeding row is a **write** in a data migration, so
anything that inserts a `Globals` row itself now collides: `tests/test_migrations_baseline.py`'s
`baseline` fixture used `Globals.objects.create()` and the `BigAutoField` sequence also
yields pk 1 — measured as `UniqueViolation … shared_globals_pkey Key (id)=(1) already
exists`. It now claims the row the migration created, which additionally proves the
seeding is applied at `migrate` time. Same trap for any fixture or management command:
use `get_or_create`.

## 13. Phase 3d (prompt 07 §3) — serializer field exposure, per route

Prompts/07 §3 is a *verify, do not assume* task, and the reason it is per route is
mechanical: `shared/serializers.py` declares **six** `User` serializers
(`UserSerializer`, `UserBackupSerializer`, `ActiveUserSerializer`,
`SingleUserSerializer`, `ProfilePictureSerializer` — plus the three backup-model
serializers) and only one of them carries the `write_only` markers. "The override is
there" is meaningless unless the route is named. Measured key sets, authenticated,
2026-12-10:

| Route | Serializer | Keys |
|---|---|---|
| `get-profiles` (superuser-guarded) | `UserSerializer` | 14 — `date_joined, email, email_verified, first_name, id, is_active, is_staff, is_superuser, last_login, last_name, name, restrict_access, runsheet_access, username` |
| `edit-profile` (success body) | `UserSerializer(partial=True)` | the same 14 (the matrix left this body unmeasured; §6 row 212 now measured) |
| `user_profile` | `SingleUserSerializer` | 9 — adds `profile_picture`, drops `email`, `username`, `email_verified` |
| `get-active-profiles` | `ActiveUserSerializer` | 5 — `date_joined, first_name, last_name, name, profile_picture` |
| `get-messages` | `MessageSerializer` | 6 — `date, from_user, id, message, new_message, to_user_id` (the recipient's **UUID**) |
| `get-globals` | `GlobalsSerializer` | 6 + `time`, `ical_password` absent |
| `edit-profile-picture` / `delete-profile-picture` | `ProfilePictureSerializer` | `profile_picture` only |

**None of them returns `password`, `otp_base32`, `openid` or `openid_2fa`.** On the
*write* side the enforcement is not `write_only` either: `edit-profile` copies nine
named keys out of `request.data` (`tools.py:111-115`), so a body carrying
`otp_base32` / `password` / `openid` cannot write them (measured: the row is unchanged).

### The `UserBackupSerializer` verdict (prompt 07 §3.1)

The prompt's hypothesis is **literally true and diagnostically wrong**:

* **Found.** `UserBackupSerializer` (`shared/serializers.py:185-189`) is a different
  class from `UserSerializer`, declared `fields = '__all__'` with **no `extra_kwargs`**,
  so the two `write_only` markers (`'password'` `:32`, `'otp_base32'` `:44`, both inside
  `UserSerializer.Meta`) do not apply to it. `fields='__all__'` also drags in
  `AbstractUser`'s two M2M relations: its payload has 22 keys including
  `otp_base32`, `password`, `openid`, `openid_2fa`, `groups`, `user_permissions`.
* **No route leaks it.** It is reached only from `shared/services.py:36` (the backup
  descriptor) and `shared/backup.py:516`; no view serialises it, so no HTTP response
  can carry a seed. The seeds sit in the **backup files** — plaintext in the internal
  archive, Fernet-encrypted in the external one — deliberately: `shared/backup.py:654`
  feeds `payload[index]['otp_base32']` back through the same serializer on restore, so
  making the field `write_only` would silently un-enrol every user's 2FA at the moment
  of restore. `test_the_backup_payload_is_the_only_channel_and_a_restore_needs_it` pins
  both halves, including that the restore's integrity check needs its documented
  `integrity_ignore=("name","email","username")` because re-validating those uniqueness
  constraints against existing rows always errors.
* **What makes that payload dangerous is prompt 06's finding, not this one**: the seed
  is only as safe as `BACKUP_ENCRYPTION_KEY` (S11) and the archive's location under
  `MEDIA_ROOT/backups/`, which §9's containment check is what keeps unreadable. Mitigation
  is key rotation and file placement, documented in `docs/backup-rotation.md` and
  `docs/backup-subsystem.md`.

Proposed, not done: omit `otp_base32` from the **external** archive while the internal
one keeps it, so an operator's export does not carry seeds — that changes the archive
format (prompt 06's contract) and would need its own format version.



