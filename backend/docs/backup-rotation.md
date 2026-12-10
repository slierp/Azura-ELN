# Backing up and rotating the backup encryption key (prompt 06 §1.3, §1.2)

Written 2026-12-10. The runbook for what prompt 06 changed under §1.3 (Fernet key handling)
and §1.2 (the `pickle` payload switch). Read it before touching `AZURA_BACKUP_ENCRYPTION_KEY`
in production.

**Nothing here is done for you.** No code in this repository rotates the key, no command
re-encrypts existing archives automatically, and §3 is a manual procedure you run when you
have a maintenance window.

## 0. What the old key is, and why it must be replaced

`BACKUP_ENCRYPTION_KEY` was a ~50-bit integer, `670019062215440`, hard-coded in
`settings_local.example.py` - a file that was in version control. Fernet itself is fine; the
key material was not. Anyone with a copy of an external archive and a copy of this repository
can decrypt it offline, essentially instantly - including anyone who ever cloned the repo or
kept a backup of it. Treat every archive written with that key as **already public**.

Two consequences:

1. The key must be replaced, and the replacement must not break the running site - which is
   what §1-§3 are about.
2. Replacing the key does not make the old archives private. They become private only once
   they have been rewritten under the new key (§3).

The deployment settings enforce the first half: `backend/settings/prod.py:47` refuses to boot
while `BACKUP_ENCRYPTION_KEY` is still `0`, with a message naming this document;
`backend/settings/base.py:82` reads it from `AZURA_BACKUP_ENCRYPTION_KEY`, so the value lives
in the environment from now on (`settings_local.example.py:35` is the template and carries `0`,
and `settings_local.py` is git-ignored).

## 1. Do not derive the key by hand; put an integer in the environment

A Fernet key is 32 bytes, **url-safe** base64 encoded. The settings hold an *integer*, and
`shared/backup.py::_fernet_key_bytes` (line 141) does the encoding:

```python
base64.urlsafe_b64encode(int(value).to_bytes(32, "big"))
```

The pre-prompt-06 derivation - and the one an operator is likely to repeat - was
`base64.b64encode(...)`, the *standard* alphabet. That is not cosmetic. Measured on this host
(Python 3.14.4, `cryptography` 48.1), a large key value base64-encodes to something containing
`+` and `/`, and `Fernet()` rejects it:

```
ValueError: Fernet key must be 32 url-safe base64-encoded bytes
```

`+` and `/` appear as soon as the value is large, and a *rotated* key is large by construction.
The old code worked only because the historical value is small: for a ~50-bit integer the two
encodings coincide, which is why moving to `urlsafe_b64encode` invalidates no archive that
exists today - and why the naive rotation would have failed on the day of the rotation, in
production, rather than at deploy time.
`tests/test_backup.py::test_a_full_32_byte_key_still_produces_a_usable_fernet_key` pins both
halves of that claim.

Generate a new key as a plain integer and put it in the environment:

```bash
python -c 'import secrets; print(int.from_bytes(secrets.token_bytes(32), "big"))'
```

Do not paste a base64 form into the settings - the settings take the integer, and the code
encodes it. Never write the value into a file that goes to git.

## 2. Publish the new key with the old one still readable

`fernet_keys()` (`shared/backup.py:144`) returns the candidate list, current first:

* `AZURA_BACKUP_ENCRYPTION_KEY` - the key used for **writing**;
* `AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS` - older keys tried on **reading** only,
  comma-separated integers (`env_list` in `backend/settings/base.py:94`).

Rotation is two lines in the deployment environment:

```bash
export AZURA_BACKUP_ENCRYPTION_KEY=8127364509112233445566778899001122334455667788990011223344556678
export AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS=670019062215440
```

Behaviour inside that window:

* New archives are encrypted with the current key only. There is no "encrypt with every
  version" mode - that would make the list grow forever and buy nothing (§3 shrinks it).
* Reading tries each candidate in order and stops at the first that works
  (`decrypt_file`, `shared/backup.py:171`). It logs
  `backup event=archive_decrypted_with_previous_key index=N` - the *index*, never key
  material, keeping the no-credentials-in-logs rule from prompts/05 §3.8. That line is how
  §3's progress is measured: while it appears, archives still need rewriting.
* If no candidate works, the answer is the frozen 500 `File decryption failed!` - the same
  body the frontend got before. Rotating *without* listing the old key is what makes existing
  archives unreadable, and there is no way back: the old key remains in this repository's
  history, so those archives were never secret anyway.
* A restore that hits such an archive fails before touching a row: payloads are read and
  integrity-checked first, and the writes are one transaction (`perform_restore`; the
  destructive step list is `docs/backup-subsystem.md` §3).

`tests/test_backup.py::test_an_archive_written_with_a_previous_key_version_still_decrypts`
is this section as an executable: write with v1, make v2 current with v1 listed, read (index
1), re-encrypt, read (index 0), drop v1 from the list, read → `File decryption failed!`.

## 3. Re-encrypt the archives, then shrink the list back to one key

The version list is a bridge, not a steady state: every read walks it, and a key that stays
listed stays acceptable forever. To retire the old key:

1. **Work one app at a time** - `profiles`, then `resources`, then `runsheets`. The job
   slot (`docs/backup-subsystem.md` §4) serialises each app's backup and restore, so a
   concurrent admin cannot interleave with the re-write.
2. For one app: `GET /api/create-<domain>-internal-backup` (rewrites the JSON payload
   files), then `GET /api/create-<domain>-external-backup` (encrypts them with the **current**
   key and replaces `ext_bu_<word>.tar.gz`). Both are GETs that write, as
   `docs/api/shared.md` §4 records - which is also why they must not be run from a browser
   prefetch or a crawler.
3. Verify by reading: `GET /api/download-<domain>-external-backup` answers 200, and a
   restore **drill against a copy of the database** completes and the app's event log says
   `Backup restore from external backup file finished`. Never drill against the live
   database: see the destructive step list, `docs/backup-subsystem.md` §3. During the drill
   the log must not contain `archive_decrypted_with_previous_key`.
4. Repeat for the other two apps.
5. Only then set `AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS=` (empty). If you cannot be sure that
   every archive an operator may still hold - an exported `ext_bu_*.tar.gz` on someone's
   desk - has been replaced, keep the old version listed and revisit later. Leaving it
   listed costs a little; removing it early costs an archive nobody can read.

Rolling back mid-procedure is safe in one direction only: re-add the old key to the list and
recreate the archives. Archives written under the new key are not readable with the old key
alone, so do not un-rotate the current key while new archives exist.

## 4. Turning the legacy `pickle` reader off (§1.2)

Prompt 06 §1.2 moved payloads from `pickle` to JSON. `pickle` survives in exactly one
function, `shared/backup.py::legacy_pickle_loads` (line 209), reachable only from
`read_payload`, only after the archive passed the member allow-list, and only while
`BACKUP_ALLOW_LEGACY_PICKLE` is true - the default, because an upgrade must not orphan the
archives a running site already has.

Unpickling executes code, which is why the switch exists at all: an archive written by the
old code is an RCE primitive for anyone who can get a payload into one - and per §0 that bar
is not hypothetical. Off is the end state.

1. Recreate the archives of **all three apps** exactly as in §3 - internal, then external.
   The internal payload has been JSON since prompt 06, so `create-*-internal-backup` converts
   the inner format; `create-*-external-backup` re-wraps it.
2. Watch for `backup event=legacy_pickle_payload_read source=<name>`
   (`shared/backup.py:236`, a warning on every legacy read). One appearance means one archive
   is still on the old format, and `source=` names it.
3. When no such warning appears across a full expected cycle, and every app's event log shows
   a clean restore drill, set `AZURA_BACKUP_ALLOW_LEGACY_PICKLE=false`
   (env `AZURA_BACKUP_ALLOW_LEGACY_PICKLE=false`; `backend/settings/base.py:100`).
4. If an operator then restores an old archive, the answer is
   `Backup payload is not JSON and legacy pickle archives are disabled!`. That is the
   intended, explicit refusal; the remedy is to re-enable the setting briefly (accepting the
   risk) or to discard that archive and take a new one.

`tests/test_backup.py::test_a_legacy_pickle_payload_still_restores_and_says_so` and
`test_the_legacy_switch_off_makes_a_pickle_archive_unreadable` pin both halves, and
`test_the_gated_reader_is_the_only_deserialiser_left` fails if a `pickle.load*` call ever
appears outside `legacy_pickle_loads`, or if an `extractall` ever loses its explicit
`filter="data"`.

## 5. What rotation does not fix

* The key is still one static secret, with no salt or stretching - Fernet is symmetric, so
  per-record derivation is not available. The mitigation is that the value never enters
  version control and can be rotated on a schedule (§1-§3).
* Archives written under the historical key stay decryptable by anyone holding this repository,
  however strong the new key is. §3 is what removes them.
* `BACKUP_ENCRYPTION_KEY` protects nothing at rest: `MEDIA_ROOT/backups/` is readable by the
  uwsgi user, and `download-*-external-backup` hands the archive to any superuser-claimed
  session. The encryption is a transport convenience, not an access control.

Reproduce the §1 measurement with:

```bash
cd ~/git/Azura-ELN/backend
.venv/bin/python -c 'import base64; from cryptography.fernet import Fernet; \
v = int.from_bytes(b"\xfb\xff\xfe\xfd" + b"\x00" * 28, "big"); \
print(base64.b64encode(v.to_bytes(32, "big"))); \
Fernet(base64.b64encode(v.to_bytes(32, "big")))'
# ValueError: Fernet key must be 32 url-safe base64-encoded bytes
.venv/bin/python -m pytest tests/test_backup.py -q -k "32_byte or previous_key"
```


