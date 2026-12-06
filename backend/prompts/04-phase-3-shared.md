# 04 — Phase 3a: `shared` survey, endpoint contract, cross-cutting cleanup

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Phases 0-2 must be complete first: manifests, working settings, migration baseline, green pytest.
**On the current Linux checkout none of that exists yet** (fresh clone of v1.34, 2026-12-06 —
`00-CONTEXT.md` §9): verify before starting; if prompts 01-03 have not been run here, run them
first. Do only this. Auth logic, backup logic and file handling are **later prompts — do not
touch them.**

## 0. Ground rules

- Shell is **bash** on Linux (POSIX conventions; no PowerShell). Where an exit code matters,
  append `; echo "exit=$?"` to the command and read it back. Non-zero means it failed, however
  tidy the output looks.
- The repo path is `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`). No spaces —
  paths do not need quoting. Activate the venv with `source .venv/bin/activate` if you prefer,
  but calling `.venv/bin/python` directly is equally fine.
- Anything printing more than ~40 lines: redirect with `> .tmp/X.log 2>&1` then read that file
  with the file-reader tool. Never dump whole logs. `mkdir -p .tmp` first; `rm -rf .tmp` last.
- **Ask me before:** `git push`/`reset`/`clean`; touching any non-scratch DB; any `rm -rf`
  outside `.tmp`; adding a runtime dependency; changing any URL path, HTTP verb, or response field.
- **The HTTP API contract is frozen** — paths, verbs, JSON key names and nesting, cookie names,
  status codes.
- Read before you write. State your plan, then implement, then verify with real output.

## 1. What `shared` contains

| File | Lines | Contents |
|---|---|---|
| `views.py` | 712 | `RegisterView`, `AdminRegisterView`, `LoginView`, `AutoLoginView`, `LoginOTPView`, `LogoutView`, `ActivateView`, `EmailVerificationView`, `PasswordResetRequestView`, `AdminPasswordResetRequestView`, `PasswordResetView`, `ResendTokenView` |
| `tools.py` | 428 | `ProfileView`, `GetProfilesView`, `EditProfileView`, `DeleteProfileView`, `GetGlobalsView`, `EditGlobalsView`, `TestEmailView`, `MessageView`, `TimeView`, `GetActiveProfilesView`, `EditProfilePictureView`, `DeleteProfilePictureView`, `GetProfilePictureView` |
| `services.py` | 285 | backup views: `CreateInternalBackupView`, `BackupStatusView`, `RestoreBackupView`, `CreateExternalBackupView`, `ExternalBackupView`, `GetBackupEventLog`, `ClearBackupEventLog` |
| `assistant.py` | 296 | helper functions |
| `serializers.py` | 275 | serializers |
| `models.py` | 66 | see below |
| `utils.py` | 18 | three token generators (§3) |
| `urls.py` | 45 | 35 routes |

### Models

- **`User(AbstractUser)`** — UUID pk; `name` CharField(max_length=4, unique) is the user code;
  `email` unique; `username` unique(255); `password` CharField(255); `email_verified` bool;
  `profile_picture` ImageField(`upload_to='profile_pictures'`); `restrict_access` bool;
  **`runsheet_access` PositiveIntegerField** — a bitmask of prefix ids; `otp_base32` (2FA);
  `openid` UUID (auto-login); `openid_2fa` bool. `USERNAME_FIELD = 'email'`,
  `REQUIRED_FIELDS = ['name','username']`. Constraint `UniqueConstraint(Lower('name'), Lower('email'))`.
- **`Globals`** — `locale`, `globe_area`, `timezone` (PositiveSmallInt), `fileserver_path`,
  `enforce_2fa`, `ical_password`.
- **`Message`** — `date`, `from_user` CharField(4), `to_user_id` FK(User), `message` CharField(255),
  `new_message` bool.
- **`BackupInternal`**, **`BackupExternal`**, **`BackupEventLog`** — see §4.

## 2. Task 1 — Produce the endpoint contract table

The highest-value deliverable here, and the reference for every later prompt.

Read `shared/urls.py` and every view it points at. Write `docs/api/shared.md`, one row per route:

| Path | Verbs handled | Auth required? | Request body keys | Response shape | Status codes |

Capture explicitly:
- **`MessageView` is mounted on three routes** — `send-message`, `get-messages`,
  `delete-message` — dispatching on verb. Record which verb each route actually uses.
- **`ExternalBackupView` is mounted on two routes** — `download-profiles-external-backup` and
  `upload-profiles-external-backup`. Record how it tells them apart.
- `activate/<uidb64>/<token>`, `verify/<uidb64>/<token>`, `reset-password/<uidb64>/<token>`
  are URL-embedded token flows.
- `files/profile_pictures/<str:path>` is a **file-serving route**, not an API route. Flag it.
- For each view, state whether it authenticates at all, and *how* — the settings cookie
  constants, `request.user`, a session, or nothing.

Report any route whose response shape you cannot determine without running it. **Do not guess.**
## 3. Task 2 — `shared/utils.py` token generators

All 18 lines of it:

```python
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from six import text_type

class TokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return (text_type(user.is_active)+text_type(user.pk)+text_type(timestamp))
```

plus `EmailTokenGenerator` (mixes in `user.email_verified`) and `PasswordTokenGenerator`
(mixes in `user.email`), and three module-level singletons.

Report and act on:

1. **`six` is a runtime dependency.** Confirm it reached `requirements.txt` in Phase 0.
   Replace `text_type` with `str` and drop `six` **only after** proving the generated hash is
   byte-for-byte unchanged — on Python 3 `text_type is str`, so it should be, but prove it with
   a test. **Changing the hash value invalidates every outstanding activation and reset link.**
2. Check the **current signature of `_make_hash_value`, `make_token` and `check_token`** in the
   installed Django 6.1 `PasswordResetTokenGenerator` and confirm these overrides still match.
   Report what you find.
3. `TokenGenerator` hashes `is_active`, so activating a user self-invalidates its token — good.
   `PasswordTokenGenerator` hashes `email`, which is user-mutable. Assess whether that widens a
   reset-link hijack window. **Report; do not change behaviour in this prompt.**
4. State whether tokens are compared with `==` or `constant_time_compare` at each call site.
   **Report; fix in prompt 05.**

## 4. Task 3 — Document the backup duplication (do not fix it)

`BackupInternal`, `BackupExternal` and `BackupEventLog` are declared **twice** — in
`shared/models.py` and `resources/models.py` (check `runsheets/models.py` for a third). Each app
defines the same seven backup view class names, imported from its own `services.py`, mounted
under different prefixes (`get-profiles-backup-status` vs `get-resources-backup-status`, …).

Write `docs/backup-duplication.md`: side-by-side of the model definitions and the `services.py`
implementations, plus a precise list of where they have **already diverged**. That list is the
input to prompt 06. Refactor nothing here.

## 5. Task 4 — Mechanical cross-cutting cleanup, `shared` only

Contract-preserving only:

1. **Replace every `print()` with the `azura` logger** from Phase 1. Preserve strings that are
   also user-facing messages.
2. **Narrow every bare `except:` and `except Exception:` in `shared/`.** For each, report:
   what can actually be raised there, what you narrowed it to, and what the response becomes.
   **If narrowing would change the response the frontend receives on that error path, leave it
   alone and list it as a contract decision for me.** Never silently change a status code.
3. Make `shared/utils.py` genuinely the helper location: move anything currently copy-pasted
   between `views.py`, `tools.py` and `assistant.py`, and report the moves.
4. Add `tests/test_shared_contract.py`: for **every** route in `shared/urls.py`, an
   unauthenticated request must return exactly the status code it returns today. Capture today's
   codes against the scratch DB first, then assert them. This is the regression net for 05-07.

## 6. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q > .tmp/pytest.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check shared > .tmp/ruff.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rnE '^\s*print\(' --include='*.py' shared | wc -l; echo "exit=$?"

`check` exits 0, pytest green, `print(` count must be **0**.

## 7. Report format

1. **Every view with no authentication check at all.** Put this first; it is a security list.
2. `docs/api/shared.md` — paste the table, do not just name the file.
3. Every route whose response shape you could not determine.
4. The `six` / `text_type` decision, with the evidence the hash is unchanged.
5. Django 6.1 `PasswordResetTokenGenerator` signature findings.
6. `docs/backup-duplication.md` divergence list.
7. `print()` removals and `except:` narrowings, with refusals listed separately.
8. pytest and ruff output.
