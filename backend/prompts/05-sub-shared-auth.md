# 05 — Phase 3b: Authentication, tokens, sessions and email

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Prompts 01-04 must be done first: `docs/api/shared.md` exists and `tests/test_shared_contract.py`
captures today's unauthenticated status codes. **On the current Linux checkout none of that
exists yet** (fresh clone of v1.34, 2026-12-06 — `00-CONTEXT.md` §9): verify before starting;
if the earlier prompts have not been run here, run them first. **Keep that test green
throughout.**

## 0. Ground rules

- Shell is **bash** on Linux (POSIX conventions; no PowerShell). Where an exit code matters,
  append `; echo "exit=$?"` to the command and read it back. Non-zero means it failed, however
  tidy the output looks.
- The repo path is `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`). No spaces —
  paths do not need quoting. Activate the venv with `source .venv/bin/activate` if you prefer,
  but calling `.venv/bin/python` directly is equally fine.
- Output over ~40 lines: redirect with `> .tmp/X.log 2>&1` then read that file. Never dump whole
  logs. `mkdir -p .tmp` first; `rm -rf .tmp` last.
- **Ask me before:** `git push`/`reset`/`clean`; touching any non-scratch DB; any `rm -rf`
  outside `.tmp`; adding a runtime dependency; changing any URL path, HTTP verb, or response field.
- **The HTTP API contract is frozen.** In auth this is strictest of all: the frontend reads
  specific response keys and sets/reads specific cookies. Preserve every key name exactly.
- Read before you write. Plan, implement, verify with real output.

## 1. Scope

Everything in `shared/views.py` that is auth, the email machinery in `shared/services.py` and
`shared/assistant.py`, and `shared/utils.py`:

`RegisterView`, `AdminRegisterView`, `LoginView`, `AutoLoginView`, `LoginOTPView`, `LogoutView`,
`ActivateView`, `EmailVerificationView`, `PasswordResetRequestView`,
`AdminPasswordResetRequestView`, `PasswordResetView`, `ResendTokenView`, and the mail helpers
they call. Templates are in `shared/html/`: `activation.html`, `activated.html`,
`verification.html`, `reset.html`, `message.html`.

Out of scope: `tools.py` profile and picture views (prompt 07), backup (prompt 06).

## 2. Map the flows first — before changing anything

Write `docs/auth-flows.md`, step by step:

1. **Registration** — fields, validation, token generated, template used, which URL is embedded
   (`DOMAIN` / `RESET` settings), what `ActivateView` does on arrival.
2. **Email verification** — separate from activation? How do `verify` and `activate` differ?
3. **Password reset** — request, admin variant, and the `reset-password/<uidb64>/<token>` handler.
4. **Login** — credential check, session, and **every cookie set**.
5. **Auto-login** — `User.openid` UUID plus `AUTO_LOGIN_COOKIE`.
6. **OTP / 2FA** — `otp_base32`, `openid_2fa`, `Globals.enforce_2fa`, `LoginOTPView`.
7. **Logout** — what is cleared: session, both cookies, the `openid`?
8. **`resend-token`** — rate limited? Does it invalidate the previous token?

For every flow state the **token lifetime** and **whether a used token is invalidated**. Where
the answer is "it never expires" or "it can be replayed", say so in bold.

## 3. Defects to fix

### 3.0 CRITICAL — the 2FA handoff token is forgeable (`shared/views.py`)

Read `LoginView` L369-375 and `LoginOTPView` L456-465 verbatim before doing anything else:

```python
current_date = datetime.now(timezone.utc)
date_int = current_date.year + current_date.month + current_date.day
login_id_encryption_key = base64.b64encode(date_int.to_bytes(32, 'big'))
fernet = Fernet(login_id_encryption_key)
encrypted_id = bytes.decode(fernet.encrypt(str(user.id).encode()), 'utf-8')
```

and on the receiving side:

```python
decrypted_id = fernet.decrypt(convert_to_bytes).decode()
user = User.objects.filter(id=decrypted_id).first()
```

**The key is derived from the sum of year, month and day.** The entire keyspace is the set of
values that sum can take — on the order of **100 candidates**, and today's key is computable by
anyone who can read the source. The comment claims this is "in case user password was compromised
in the past"; it provides **no authentication of the caller whatsoever**. Anyone can mint a valid
`user_id` blob for any user UUID and drive `LoginOTPView`.

Consequences you must document precisely, with a proof-of-concept test that forges a blob for a
fixture user and reaches the OTP check:

1. `LoginOTPView` becomes a **pure OTP oracle**: the password check is bypassed entirely and the
   only remaining gate is `totp.verify(otp)` at L487.
2. `pyotp.TOTP.verify()` is called with **no `at` pinning, no attempt counter, no lockout, and no
   consumed-token record**. Default `valid_window` accepts a ±30s skew. Against a 6-digit code with
   unlimited attempts and no rate limiting, that is brute-forceable. This is a **full
   authentication bypass** when combined with finding 1.
3. `fernet.decrypt()` raises `InvalidToken` and is **not caught** → 500 on any malformed input.
4. `user` can be `None` after `.first()`; L469 `getattr(user, 'is_staff')` with no default raises
   `AttributeError` → 500. Same shape of bug in `AutoLoginView` L414-418.
5. The blob is bound to a single UTC day, so a 2FA flow started at 23:59 and finished after
   midnight fails. Real user-visible bug.

**Fix — implement it.** Replace the Fernet/date scheme with Django's signed-token machinery:
`django.core.signing.dumps({'uid': str(user.id)}, salt='azura.2fa-handoff')` and
`signing.loads(..., max_age=300)`. It is keyed by `SECRET_KEY`, tamper-evident, expiring, and
costs nothing. **The wire format of `request.data['user_id']` must stay a single opaque string
under the same key name** so the frontend is unaffected — the value contents are opaque to it, so
changing the encoding is contract-safe. Confirm by reading the frontend's request construction
from `docs/api/shared.md`; if you cannot prove the value is opaque, stop and report.

Additionally: enforce **one attempt per handoff token** (consume it via cache on use), and
**limit OTP attempts per user per hour** with a cache counter. Use `totp.verify(otp, at=...)`
deliberately and state the window you chose.

Also flag: `date_int.to_bytes(32, 'big')` would raise `OverflowError` if ever negative, and the
32 zero-padded bytes base64-encode to a string that only happens to be URL-safe alphabet-clean.
Both are latent traps; the rewrite removes them.

### 3.1 Token comparison and replay

- Every token check must be **constant-time**. Replace `token == expected` with `check_token`
  semantics or `constant_time_compare`.
- Used activation / verification / reset tokens must be **single-use**. If today's behaviour
  allows replay, fixing it is in scope **only if** you can prove the frontend does not reload the
  same link twice. If unsure, make it single-use but flag it as a **contract risk**, and gate the
  strictness behind a setting defaulting to today's behaviour.
- `PasswordResetTokenGenerator` embeds a timestamp with a 3-day default timeout. Check whether
  expiry is actually enforced at **each** `check_token` call site. Enforce where missing and
  state the timeout you settled on.

### 3.2 Account enumeration

`RegisterView`, `PasswordResetRequestView` and `ResendTokenView` almost certainly distinguish
"email exists" from "email does not exist" via body or status. That is an enumeration oracle for a
system whose usernames are 4-character codes.

Report exactly what each returns for existing vs non-existing email, then **propose but do not
implement** the uniform-response fix — it changes bodies the frontend may branch on. Put the
decision in the report and stop there.

### 3.3 Brute force

No rate limiting or lockout exists. Add a **logging-only** guard: log failed logins with user,
source IP and timestamp via the `azura` logger, and emit a structured event at a threshold.
Propose `django-axes`-style throttling **in writing only** — a new dependency and 429 behaviour
is my call.

### 3.4 Cookie flags

Cookie names come from settings (`COOKIE`, `COOKIE_VALUE`, `COOKIE_VALUE_STAFF`,
`COOKIE_VALUE_ADMIN`, `HTTP_ONLY_COOKIE`, `AUTO_LOGIN_COOKIE`) — **do not rename them**. The
attributes are fair game: set `httponly`, `secure` (off in dev, on in prod), `samesite` and an
explicit `max-age` deliberately on every cookie the app sets. `COOKIE_VALUE` and friends look
like shared static secrets used as cookie values — if so, state plainly what an attacker who
reads one cookie can do. That is a design decision for me.

### 3.5 Password handling

- `User.password` is `CharField(max_length=255)` overriding `AbstractUser`. Confirm passwords go
  through `user.set_password()` and are never stored or compared raw. Grep for `password ==`,
  `password =` and `check_password`; report every site.
- Confirm `AUTH_PASSWORD_VALIDATORS` apply on **register**, **admin-register** and
  **reset-password**. Usually only one of the three is covered.
- Confirm no reset response returns the new password in the body.

### 3.6 Email

- Production had no `EMAIL_*` settings before Phase 1. Verify every send site now uses a
  configured backend and handles `EmailNotSent` / `smtplib` errors without a 500. On the old
  Windows host, Phase 1 deliberately left the deprecated `EMAIL_*` family in place and assigned
  the `EMAIL_*` → `MAILERS` migration to this prompt (prompt 02's session-log addendum) — check
  what Phase 1 actually produced on this checkout and honour that hand-off if it applies.
- Sending mail inside the request thread blocks the worker. Report which flows send
  synchronously, and wrap them in `transaction.on_commit()` so a rolled-back registration cannot
  fire an email. That wrapping is contract-safe — implement it.
### 3.7 JWT session handling

`make_jwt` is at `shared/views.py:263`; tokens are HS256 signed with `settings.SECRET_KEY`
(L290 access token, L324 the auto-login token). Decode happens at L39 and L404.

- **No revocation list.** Logout does not invalidate an issued access token; it only clears
  cookies. A stolen token survives logout and survives a password change unless the payload
  binds to something mutable. Report what the payload contains and what invalidates it.
- `AutoLoginView` L404 decodes with `"verify_exp": False` and then compares `payload['exp']`
  manually — the comment says "turn off expiration check because it is incorrect". Find out
  *what was incorrect* (almost certainly a naive-vs-aware datetime comparison). Fix the real
  cause and re-enable `verify_exp`. Leaving it off is a defect, not a workaround.
- Every `jwt.decode` is wrapped in a bare `except:` — report what it currently hides
  (`ExpiredSignatureError`, `DecodeError`, `InvalidTokenError` are all being flattened into one
  `AuthenticationFailed`). Narrow them; keep the resulting status and body identical.
- Report the **access token lifetime** and the **auto-login token lifetime**, and whether either
  is configurable.
- `AutoLoginView` L414: `User.objects.filter(openid=payload['oid']).first()` returns `None` for an
  unknown `oid`, and the following `if user.is_active` raises `AttributeError` → 500. The `except`
  above it does not cover it. Fix with an explicit `if user is None` guard returning today's
  `AuthenticationFailed`.

### 3.8 Credential leakage into logs

There are **28 `print()` calls** in the codebase. `shared/views.py:397` is `print(request.data)`
inside `AutoLoginView`. Check every `print()` in an auth path: if any of them can print a
password, an OTP, a token, or a cookie value, that is credential leakage into uwsgi stdout.
Report each one, what it can leak, and what the logger replacement will and will not emit.
Never log secrets; log only the user code and an event name.

### 3.9 Fail-open in the 2FA gate

`LoginView` L377-389 wraps the `Globals.enforce_2fa` read in `try/except:` where the `except`
branch **skips straight to returning the 2FA-required response**. `AutoLoginView` L430-436 wraps
a `raise AuthenticationFailed` inside a `try` whose `except` re-raises the same error — so a
missing `Globals` row is fail-closed there, but the construct also swallows genuine errors.
Report both, make the intent explicit, and state clearly which way each one fails when
`Globals(pk=1)` does not exist. Create the `Globals` row in a fixture so tests cover it.

## 4. Tests

Add `tests/test_shared_auth.py` covering at minimum:

- register with duplicate `name`, duplicate `email`, and case-variant duplicates against the
  `UniqueConstraint(Lower('name'), Lower('email'))`;
- activation with a valid token, a **replayed** token, a token belonging to a different user, and
  an expired token;
- the same four cases for `verify` and for `reset-password`;
- login: correct, wrong password, inactive user, unverified user — each must return exactly
  today's status and body keys;
- auto-login with a valid `openid`, a revoked `openid`, and `openid_2fa` true while
  `Globals.enforce_2fa` is true;
- that `set_password` actually ran, asserted by checking the stored value is not the plaintext.

If a case is unwritable because today's behaviour is indeterminate, mark it `xfail` with a
reason rather than omitting it.

## 5. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_shared_contract.py -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q > .tmp/pytest.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rnE 'token\s*==|password\s*==' --include='*.py' shared; echo "exit=$?"

The contract test stays green. The last search returns **no matches**.

Additionally, the §3.0 proof-of-concept test must exist and must **fail against the old code and
pass against the new code** — paste both results. That test is the evidence the bypass is closed.

## 6. Report format

1. `docs/auth-flows.md` — the eight flows, condensed.
2. A table of every token: purpose, generator, lifetime, single-use yes/no, comparison method.
3. **Enumeration findings** — the exact differing responses, and your proposal.
4. Cookie findings: names preserved, attributes before/after, and the `COOKIE_VALUE` design risk.
5. Password findings — every grep hit and what you did with it.
6. Which mail flows were synchronous and which you moved to `on_commit`.
7. New tests, and every `xfail` with its reason.
8. `pytest` output and the result of the final `grep`.
9. **Contract risks you introduced or refused** — the list I must act on.
