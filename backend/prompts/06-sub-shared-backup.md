# 06 — Phase 3c: Backup subsystem — deduplication, crypto, deserialisation

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Read `docs/backup-duplication.md` (from prompt 04) first. **On the current Linux checkout that
document does not exist yet** (fresh clone of v1.34, 2026-12-06 — `00-CONTEXT.md` §9): verify
before starting; if prompts 01-05 have not been run here, run them first.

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
  outside `.tmp`; adding a runtime dependency; changing any URL path, verb, or response field.
- **The HTTP API contract is frozen.** 24 backup routes exist — 8 each under `profiles`, `resources` and
  `runsheets` — paths and verbs are fixed.
- Read before you write. Plan, implement, verify with real output.

## 1. Three findings more urgent than the refactor

Verify each against the installed interpreter and Django before writing it up. Report each with a
severity.

### 1.1 `tar.extractall()` on an uploaded archive — arbitrary file write

`shared/assistant.py:234`, `resources/assistant.py:97`, `runsheets/assistant.py:97`:

```python
tar = tarfile.open(ext_instance.backup.path)
tar.extractall()
tar.close()
```

That archive originates from **`upload-*-external-backup`**, i.e. a client-supplied file.

On Python 3.12 the default `filter` was **`fully_trusted`** — the safe `'data'` default only
became default in 3.14, and **this host runs Python 3.14.4** (00-CONTEXT §2), so confirm what the
default actually is on your interpreter; production may still run an older one. Under
`fully_trusted`, `..` traversal, absolute member names and symlink members let the archive write
**anywhere the uwsgi user can write, including the source tree**. Drop a Python module uwsgi
imports and you have code execution.

Fix, in all three places:
- `tar.extractall(filter='data')` explicitly, so behaviour does not depend on interpreter default;
- validate every member **before** extracting: reject absolute paths, any `..` segment, symlink /
  hardlink members, and device/fifo types; require names to be in an allow-list (`ext_bu_*.encrypted`);
- extract into `tempfile.mkdtemp()`, never the CWD;
- **confirm whether the upload routes authenticate.** `ExternalBackupView` is mounted on both
  `download-*` and `upload-*`; read it and state which verbs it accepts and what
  `check_authentication*` guards run on each. If upload is not superuser-guarded, make that the
  first line of your report — it turns this from admin-only into unauthenticated RCE.

### 1.2 `pickle.load()` on decrypted backup content

`shared/assistant.py:257` and `resources/assistant.py:120,130,140,150,160,177,187,197,213,223`:

```python
serializer = UserBackupSerializer(data=pickle.load(f), many=True)
```

What is pickled is **`serializer.data`** — already pure JSON-compatible data. Pickle buys nothing
and costs an **RCE primitive**: anyone who recovers the key (1.3) can craft a pickle that executes
as the uwsgi user. The `mp.Process` restore worker is not a sandbox.

Replace `pickle` with `json` for write and read. **New backups then become unreadable by old code
and old backups unreadable by new code**, so:
- write JSON under new file names (`int_bu_users.json`, `ext_bu_users.encrypted`),
- on read, detect format by suffix/magic and fall back to `pickle.load` **behind
  `BACKUP_ALLOW_LEGACY_PICKLE`, defaulting to `True`**,
- log a warning whenever the legacy path is taken,
- document how I turn it off once no legacy archives remain.

### 1.3 The encryption key is weak, static and committed

`shared/assistant.py:24` and `:38`:

```python
backup_encryption_key = base64.b64encode(settings.BACKUP_ENCRYPTION_KEY.to_bytes(32, 'big'))
fernet = Fernet(backup_encryption_key)
```

`BACKUP_ENCRYPTION_KEY = 670019062215440` — a **~50-bit static integer, hard-coded in a file that
was in version control**, no salt, no stretching. Fernet is fine; the key material is not. Anyone
with an archive and this repo can decrypt it offline essentially instantly.

Two operational traps to handle and call out:

1. **Do not "fix" this by dropping in a normal 32-byte random key.** `to_bytes(32,'big')` of a
   large value can base64 to a string containing `+` or `/`, and `Fernet()` requires the
   **url-safe** alphabet — so a naive rotation raises `ValueError` on first use, in production.
   Use `base64.urlsafe_b64encode` over exactly 32 raw bytes and test it.
2. **Rotation makes every existing backup undecryptable.** So implement key **versioning**: accept
   `BACKUP_ENCRYPTION_KEY_VERSIONS` (list of candidates), try each on decrypt, always encrypt with
   the current one. That gives a zero-downtime rotation path.

Write the rotation runbook to `docs/backup-rotation.md`. **Do not rotate the key yourself.**
## 2. Refactor — remove the triplication

`BackupInternal` / `BackupExternal` / `BackupEventLog` are declared in `shared/models.py:56-66`
**and** `resources/models.py:63-77` (check `runsheets/models.py` for a third), and each app
re-implements the same seven views in its own `services.py` plus a `BackupRestoreProcess` in its own
`assistant.py`. They have already diverged; `docs/backup-duplication.md` lists where.

Target design:
- one set of backup models in `shared` with a `scope` discriminator, **or** keep the per-app tables
  if their file columns genuinely differ — justify the choice;
- one `BackupService` in `shared/backup.py`, parameterised by an app descriptor listing the models
  to dump and their serializers;
- per-app `services.py` views become thin wrappers passing that descriptor, so **all existing routes
  keep their exact paths, verbs and response shapes**;
- one `BackupRestoreProcess`.

Consolidating tables needs a **data migration**. If the same dedup is achievable with model-level
sharing and no schema change, prefer that. State which you did and why.

## 3. Reliability defects to fix

### 3.1 Delete-before-save destroys the previous backup on failure

`shared/services.py:94-96`, same shape at `:155-157` and in the other apps:

```python
if serializer.is_valid():
    instance.users.delete()
    serializer.save()
```

The old archive is deleted **before** the new one is written. If `save()` fails — disk full,
validation edge, interrupted request — the user has **no backup at all** and no warning. Wrap the
pair in `transaction.atomic()` **and** only delete the old file once the new one is confirmed
written. This silently defeats the whole feature; treat it as correctness-critical.

### 3.2 Temp files live in the process CWD and collide across requests

`open('temp01.pickle','wb')`, `backup_file = "temp_users_backup.tar.gz"`, cleanup via
`glob.glob("temp*.pickle")` + `os.remove`.

With more than one uwsgi worker, or two admins at once, these **collide**: one request deletes
another's temp files mid-flight, producing corrupt or cross-contaminated backups. It also fails
outright if CWD is read-only. Move everything into `tempfile.TemporaryDirectory()` — per request,
auto-cleaned — derive all names from that directory, and delete the `glob` sweep entirely. Same for
the `assistant.py` extraction paths.

### 3.3 Restore is a fire-and-forget `mp.Process`

`BackupRestoreProcess(mp.Process, …)` is started from the view. Report: how does the caller learn it
finished, failed, or died? How does `BackupStatusView` decide? What happens if two restores start at
once — §3.2 currently makes that catastrophic. Add a **mutual-exclusion lock** (`select_for_update()`
on the backup row, or the cache) so only one backup or restore runs at a time, and make the status
endpoint report a real state machine rather than a bare timestamp.

### 3.4 Restore is destructive and partially silent

`shared/assistant.py:268` runs `Message.objects.all().delete()` before writing users, with a comment
saying re-coupling "cannot be guaranteed". That discards user data on every restore. Confirm it, and
list **every** destructive step a restore performs, in order. Then make the whole restore atomic per
app with `transaction.atomic()`, so a failure halfway cannot leave a half-restored database.

### 3.5 Error handling

Backup views wrap work in `try/except: return authentication_failed(request)` or
`raise APIException(...)`. Several of those clauses will catch a **database** error and report it as
an **authentication failure**, sending an operator down the wrong path. Separate "not allowed" from
"failed" while keeping the response the frontend sees today; where the correct response would
differ, list it as a contract decision for me.
## 4. Tests

`tests/test_backup.py`:
- create internal backup → `last_update` changes and the file exists;
- **failure injection**: make the save raise, assert the previous backup file still exists. This is
  the §3.1 regression test — it must fail before the fix and pass after;
- build a tar containing a `../evil` member, a `..` symlink and an absolute-path member; assert
  extraction refuses them and writes nothing outside the temp dir;
- round-trip: external create → download → upload → restore, in `azura_scratch`;
- a legacy pickle archive still restores with `BACKUP_ALLOW_LEGACY_PICKLE=True` and is rejected
  when `False`;
- two concurrent restore calls: the second is refused or queued, never interleaved;
- key rotation: an archive encrypted with v1 still decrypts after v2 becomes current.

## 5. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_backup.py -q > .tmp/pytest-bu.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rnE 'extractall\(\)|pickle\.load' --include='*.py' --exclude-dir=.venv .; echo "exit=$?"

`extractall()` with no explicit filter must be gone everywhere. Any remaining `pickle.load` must sit
inside the explicitly-labelled, setting-gated legacy path — show me those lines and justify them.

## 6. Report format

1. **Findings 1.1 / 1.2 / 1.3 with severities, and whether the upload route authenticates.**
2. What you fixed, and what you left for me to decide.
3. `docs/backup-rotation.md` contents.
4. Final model layout, and whether a data migration was needed.
5. Confirmation that all 24 backup routes keep path, verb and response shape — list them.
6. The §3.1 and §1.1 tests with before-fix / after-fix results.
7. Every remaining `pickle.load` and why it is acceptable.
8. pytest output.

