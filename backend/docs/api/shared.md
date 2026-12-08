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
| Auto-login cookie | `settings.AUTO_LOGIN_COOKIE = "http-only-insecure-auto-login"` | Only `AutoLoginView`; decoded with `verify_exp=False`, expiry re-checked by hand |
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
| `login-otp` | `LoginOTPView` | **none** | S9: `user_id` is a Fernet blob keyed on `year+month+day` (≈100 keys, computable from source), so anyone can mint a blob for any user UUID → the route is a **pure TOTP oracle**, no attempt limit, no lockout, no consumed-token tracking |
| `register` | `RegisterView` | **none** | Public account creation, gated only by password validators + uniqueness |
| `login` | `LoginView` | **none** (it *is* the credential check) | Unbounded password attempts; an unknown email 500s instead of 401 (`user.is_active` on `None`) |
| `logout` | `LogoutView` | **none** | Any POST clears another user's cookies; the view is CSRF-exempt from Django's session CSRF because auth is cookie-JWT, not session |
| `auto-login` | `AutoLoginView` | auto-login cookie, decoded `verify_exp=False` | S14: token survives logout and password change until `exp`; the request body is dumped for every anonymous probe at `views.py:367` (`logger.info("auto-login request body: %s", request.data)`) — Phase 3a replaced the `print` with this call, and the read of `request.data` still happens before any `try:` |
| `activate/<uidb64>/<token>` · `verify/<uidb64>/<token>` | `ActivateView` · `EmailVerificationView` | URL-embedded token only | One giant `except:` wraps the whole handler, so **every** failure answers **200 + HTML** (measured) |
| `reset-request` | `PasswordResetRequestView` | **none** | Unbounded reset-link issuance for any known email |
| `reset-password/<uidb64>/<token>` | `PasswordResetView` | URL-embedded token only | Missing `password1`/`password2` → uncaught `KeyError` → **500 HTML** (measured) |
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
| `logout` | POST | **none** | body ignored | *(measured)* `{"message":"success"}`; deletes every cookie **except** the auto-login one | 200; 405 |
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
| `edit-profile-picture` | PUT | cookie only, no privilege check | `profile_picture` (multipart upload; ≤64 kb; filename rewritten from the email) | `{}` | 200; 401; 500 `str(str(serializer.errors))`; 405 |
| `delete-profile-picture` | **DELETE** only | cookie only | none | `{}` | 200; 401; 405 — the only `shared` route served by `delete()`, so GET/PUT/POST are all 405 |
| `files/profile_pictures/<str:path>` | GET | cookie only, no privilege check | path converter `str` = `[^/]+`, so `..` **is** admitted (S15) | `FileResponse` — the raw bytes under `MEDIA_ROOT/profile_pictures/<path>`; **this is a file-serving route, not an API route** | 200; 401; **500 HTML when the file does not exist** *(measured — `FileResponse(open(joined_request_path,'rb'))` at `tools.py:410` raises `FileNotFoundError`)*; 405 |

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
| `edit-profile-picture` / `delete-profile-picture` success | a real multipart upload plus a file under `MEDIA_ROOT` | **not measured** — the `{}` body is read from `Response(status=…)`; the ≤64 kb limit and the filename rewrite are code-derived |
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
| `tools.ProfilePicturesView` `FileResponse(open(...))` | **500 HTML** on a missing file *(measured, `tools.py:410`)* |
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


