# The backup subsystem, as of prompt 06 (Phase 3c)

Written 2026-12-10. The before-picture is `docs/backup-duplication.md` (prompt 04's survey:
nine tables, 24 view classes, three `BackupRestoreProcess` bodies, measured divergence). This
document describes what is there now, why, and what a restore costs.

`shared/backup.py` is the mechanism (978 lines); `shared/services.py`, `resources/services.py`
and `runsheets/services.py` each build one `BackupDescriptor` and mount the views. The
key-rotation runbook is a separate document, `docs/backup-rotation.md`.

## 1. Model layout: the nine tables were kept, and no data migration was needed

Prompt 06 §2 offered two designs: one set of backup models in `shared` with a `scope`
discriminator, **or** keep the per-app tables "if their file columns genuinely differ". The
second was chosen. Reasons, in the order they decide it:

* The FileField set of each `BackupInternal` *is* the domain contract. `shared` has one file
  column (`users`), `resources` five (`sampletypes`, `categories`, `recipes`, `tools`,
  `qualifications`), `runsheets` three (`headers`, `groups`, `steps`). A single merged table
  would need nine nullable file columns, and "which of them are used" would move from the
  schema into a Python list - a loss of the only place the domains are declared.
* Six live tables with rows and six migration histories (`0001_initial` per app) mean
  "merge them" is a **data migration over production data**, plus a decision about which
  `db_table` survives, plus a rollback plan. That is out of scope for a deduplication pass and
  was not asked for: prompt 06 says to prefer model-level sharing when it achieves the same
  dedup. It does: after this pass there is **one** implementation of every backup operation.
* The frontend reads each app's status endpoint with that app's field names
  (`docs/api/shared.md` §6 records the shape). Merging tables would have changed the response
  shape of `get-<domain>-backup-status` for at least one app - a wire change prompt 06 was
  told not to make.

So the layout is unchanged: `shared/models.py:56-66` (`BackupInternal`, `BackupExternal`,
`BackupEventLog`), `resources/models.py`, `runsheets/models.py` - nine tables, twelve
`upload_to='backups'` file columns, all under one shared `MEDIA_ROOT/backups/` directory.
`makemigrations --check --dry-run` reports "No changes detected".

What *was* deduplicated: 24 view classes → 8 verb mixins + `BackupAPIView`; three restore
workers → one `BackupRestoreProcess`; the crypto/serialization mechanism → one module,
parameterised by a `BackupDescriptor`.

## 2. One service, three descriptors, 24 unchanged routes

`shared/backup.py` provides:

| Piece | What it is |
|---|---|
| `BackupDomain`, `BackupDescriptor` | the per-table and per-app wiring (data, not code) |
| `_fernet_key_bytes`, `fernet_keys` | key material, and key versioning (§1.3) |
| `encrypt_file`, `decrypt_file` | write with the current key, read with any listed version |
| `write_payload`, `read_payload`, `legacy_pickle_loads` | JSON payloads; the one setting-gated pickle reader (§1.2) |
| `write_archive`, `extract_archive` | tar.gz out; member allow-list + `filter="data"` in (§1.1) |
| `_job_lock_key`, `advisory_job_slot`, `job_is_running` | one job slot per app, across processes (§3.3) |
| `BackupService` | status, internal, external, download, upload, event log, restore |
| `BackupRestoreProcess` | the single restore worker |
| `BackupAPIView` + 8 verb mixins | authentication, then one service call |

Each app's `services.py` builds one descriptor and subclasses the mixins
(`shared/services.py`, `resources/services.py`, `runsheets/services.py`);
`urls.py` in each app imports the eight class names it always did.

The 24 routes, all with the path, verb and response body they had:

| Route (per app `profiles` / `resources` / `runsheets`) | Verb | Body |
|---|---|---|
| `get-<domain>-backup-status` | GET | `{"internal": {"last_update": ...}, "external": {"last_update": ...}}` |
| `create-<domain>-internal-backup` | GET (writes) | `{"last_update": ...}` |
| `create-<domain>-external-backup` | GET (writes) | `{"last_update": ...}` |
| `download-<domain>-external-backup` | GET | the `ext_bu_<word>.tar.gz` bytes |
| `upload-<domain>-external-backup` | PUT | `{"last_update": ...}` |
| `restore-<domain>-backup` | PUT | empty; the body IS the `internal` boolean |
| `get-<domain>-backup-event-log-data` | GET | the list of event rows |
| `clear-<domain>-backup-event-log-data` | GET (deletes rows) | empty |

`ExternalBackupView` is still one class mounted on two paths, distinguished only by verb
(`shared/backup.py:953`), and the writing-GET quirks are unchanged: re-verbing them is not
prompt 06's to do, which is why the guards below are guards rather than verbs.

`tests/test_backup.py` measures all of this from the outside: 24 anonymous requests × 5 verbs
each against the frozen 401 body, then the verb set read back out of each mounted class
(`test_the_three_apps_mount_the_same_view_set_and_verb_set`).

The `resources` domain of that table is written out route-by-route — guard, request body and
response shape, with the verbs actually mounted — in `docs/api/resources.md` §2; the
`resources`-specific superuser guard is `check_authentication_superuser` (§1 there).

## 3. What a restore destroys, per app, in order

Prompt 06 §3.4 asked for the full inventory. `BackupService.destructive_steps()`
(`shared/backup.py:764`) generates it from the descriptor, so the document and the code
cannot drift: `test_the_destructive_step_inventory_is_the_order_a_restore_performs` compares
the three lists to the text below. Change a descriptor and that test fails until this section
is regenerated.

`profiles`:

```text
delete every row of shared.Message
overwrite rows of shared.User the archive carries
delete rows of shared.User the archive does not carry
```

`resources`:

```text
delete every row of scheduling.ToolItem
delete every row of scheduling.WaitItem
overwrite rows of resources.SampleType the archive carries
delete rows of resources.SampleType the archive does not carry
overwrite rows of resources.ProcessCategory the archive carries
delete rows of resources.ProcessCategory the archive does not carry
overwrite rows of resources.ProcessRecipe the archive carries
delete rows of resources.ProcessRecipe the archive does not carry
reset the id sequence of resources.ProcessRecipe
overwrite rows of resources.Tool the archive carries
delete rows of resources.Tool the archive does not carry
overwrite rows of resources.ToolQualification the archive carries
delete rows of resources.ToolQualification the archive does not carry
reset the id sequence of resources.ToolQualification
```

`runsheets`:

```text
delete every row of scheduling.SchedulingPriorityItem
delete every row of scheduling.ToolItem
delete every row of scheduling.WaitItem
overwrite rows of runsheets.Header the archive carries
delete rows of runsheets.Header the archive does not carry
overwrite rows of runsheets.Group the archive carries
delete rows of runsheets.Group the archive does not carry
reset the id sequence of runsheets.Group
overwrite rows of runsheets.Step the archive carries
delete rows of runsheets.Step the archive does not carry
reset the id sequence of runsheets.Step
```

What to read into it:

* **`profiles` discards every `Message` row on every restore** - the step prompt 06 §3.4
  flagged, kept exactly as the old workers had it because `Message.to_user_id` is a FK into
  `User` and their own comment said re-coupling "cannot be guaranteed". It is user-visible
  data loss; the subsystem does not pretend otherwise. Restoring users on a site that relies
  on message history is a decision for the operator, not a change to make here.
* "the archive does not carry" is a **delete**: a restore narrows each domain to the archive's
  contents. Rows created after the archive was taken disappear.
* Sequence resets apply to the int-pk domains only (`recipes`, `qualifications`, `groups`,
  `steps`); the UUID domains have none. `sequence_reset_sql` is not transactional in PostgreSQL,
  so a rolled-back restore can leave a sequence advanced - harmless: the next insert gets an
  unused id rather than a colliding one.
* A restore never deletes event-log rows; emptying `…backupeventlog` is the operator's own
  `clear-<domain>-backup-event-log-data` route.
* Everything from the first `delete every row` to the last `reset the id sequence` runs inside
  one `transaction.atomic()` (`perform_restore`, `shared/backup.py:780`). The payload of every
  domain is read and integrity-checked *before* that transaction opens, so a corrupt archive
  destroys nothing, and a failure halfway leaves the app exactly as it was
  (`test_a_restore_that_fails_after_the_first_table_rolls_it_all_back`).

The event-log messages a restore writes, in the order the workers always used:
`Backup restore from {internal,external} backup file started`, then per domain
`Backup restore of one table finished` - replaced by `Error: Save was unsuccessful for one or
more objects` when a row was rejected - then `Backup restore from … finished`. A worker that
found the job slot busy writes `Work on backup restore is already ongoing!` instead, and a
worker that failed writes `Error: <exception text>` next to the traceback in the log: a failed
restore is not silent (§3.3).

## 4. The job slot: one backup or restore per app, across processes

Prompt 06 §3.3 asked for mutual exclusion. The old guard was `backuprestoreworker.is_alive()`
on a module-level singleton created at *import* time and then re-`__init__`ed by the view:
invisible to the other uwsgi workers, and shared between the three apps, so two apps' restore
paths raced on one object.

Now it is a PostgreSQL advisory lock, one key per app:

* `_job_lock_key(scope)` (`shared/backup.py:307`) - a blake2b digest of `azura-backup-<scope>`
  reduced to 63 bits. Deliberately not `hash()`: that is salted per process, so three workers
  plus the restore child would each have guarded a *different* lock.
* `advisory_job_slot(scope)` (line 319) - `pg_try_advisory_lock` or `BackupBusy`; released in
  `finally` and, failing that, when the session ends - so a killed worker cannot leave a stale
  "busy" flag behind the way a cache key or a `multiprocessing` singleton can.
* `job_is_running(scope)` (line 348) - reads `pg_locks` rather than probing with a try-lock,
  because advisory locks **stack** inside the session that holds them and a probe would answer
  "free" in exactly the case that matters. PostgreSQL 16 and newer report the key as the
  unsigned pair `classid`/`objid` (verified on this host, PostgreSQL 18.6); a pre-16 deployment
  spells them `objid`/`objqry` as signed int4, and that predicate would have to be re-written.
* The slot is taken by every mutating operation: `create_internal`, `create_external`,
  `upload`, and the restore child. The parent's refusal (`start_restore`, line 804) and the
  child's (`BackupRestoreProcess.run`, line 868) read the same source of truth, so losing the
  parent's race still cannot let two restores interleave.
* The refusal is not a new status code: it is the 500 body the frozen matrix already recorded,
  `Work on backup restore is already ongoing!`.
* The status endpoint can report `state` (`idle` / `running`), but only behind
  `BACKUP_STATUS_INCLUDES_STATE` (default false, `backend/settings/base.py:111`): adding a
  response field is a wire change the frontend has to opt into.

## 5. Files on disk: names, locations, and the two write rules

All twelve backup `FileField`s use `upload_to='backups'`, relative to `MEDIA_ROOT`
(`backend/settings/base.py:118`), so the archives of the three apps share one directory and
the names are the only thing distinguishing them:

| Kind | Name written by this code | Where |
|---|---|---|
| internal payload, one per domain | `int_bu_<field>.json` | that app's `BackupInternal` FileField |
| encrypted domain file, one per domain | `ext_bu_<field>.encrypted` | inside the external archive |
| external archive, one per app | `ext_bu_<word>.tar.gz` - `users` / `resources` / `sheets` | that app's `BackupExternal.backup` |

The `.pickle` → `.json` rename of the internal payload is prompt 06 §1.2's. Old and new
readers recognise the payload **by its bytes**, not by the suffix - JSON starts with `[`/`{`,
a pickle frame with byte `0x80` (`read_payload`, `shared/backup.py:220`) - because the inner
member of an external archive is named `ext_bu_*.encrypted` in old and new archives alike,
so no suffix there can be trusted.

**The payload is a JSON array of serializer output** - `write_payload` runs
`json.dump(data, handle, default=str)`. The `default=str` fallback (prompt 21 §2, defect
F14) covers the one class of value `.data` does **not** hand back as a JSON primitive:
relational fields. DRF's `PrimaryKeyRelatedField` deliberately returns the model key object,
so a UUID foreign key (`Group.header_id`, `ProcessRecipe.category_id`) reaches the encoder as
a raw `uuid.UUID`, which the stdlib refuses with `TypeError: Object of type UUID is not JSON
serializable`. `str(UUID)` writes the canonical hyphenated form, and every consumer of the
payload parses that text back: `_check_integrity` and `_restore_domain` feed it to the same
DRF `Serializer`, and `domain.pk_type(...)` re-casts the integer pks. The backup serializers
stay `fields = "__all__"` - that is what makes the archive complete. Nothing about the
on-disk format changes: it was always intended to be JSON, and this makes it JSON.

Three rules the code now obeys and the old code did not:

* **Write first, then discard** (§3.1). `_replace_archive` (line 477) stores the new archive
  and updates the row inside one `transaction.atomic()`; the file it replaced is deleted
  only after the replacement is committed, and best-effort (`_discard`, line 467). The old
  order (`instance.<field>.delete()` before `serializer.save()`) left the operator with **no**
  archive after a disk error, a validation edge or an interrupted request.
  `test_a_failing_write_leaves_the_previous_archive_intact` injects an `OSError` from
  `FileSystemStorage.save` and asserts the previous file survives;
  `test_a_put_that_carries_no_archive_keeps_the_stored_one` is the same rule for `PUT`
  bodies that carry no archive at all.
* **Scratch files live in a `TemporaryDirectory`** (§3.2). Every extraction, encryption and
  tar build happens under a per-operation temp dir (`prefix="azura-backup-<scope>-…"`), never
  in the process CWD, and the old `glob.glob("temp*.pickle")` sweep is gone: with more than
  one uwsgi worker it deleted *another* request's files mid-flight, and it failed outright
  on a read-only CWD. `test_a_well_formed_archive_extracts_only_into_the_directory_it_is_given`
  and the CWD snapshots in the round-trip test pin it.
* **Serialise everything before replacing anything** (prompt 21 §3). `create_internal` dumps
  every domain into the temp directory first and only then replaces the archives - all the row
  updates inside one `transaction.atomic()` (each `_replace_archive` keeps its per-file
  `atomic()` as a savepoint). Serialisation is the part that can raise for *data* reasons;
  doing all of it before touching storage means such a failure replaces nothing and leaves the
  row unadvanced. Storage writes are not transactional and a file already written cannot be
  rolled back, so the invariant that can be held is the one that matters: the `BackupInternal`
  row never advances to describe a partially replaced set.
  `test_a_second_domain_failure_leaves_the_first_archive_and_the_row_untouched` injects a
  failure into the second domain's archive write and asserts the first archive, `last_update`
  and the error response all hold.

## 6. The error contract: "not allowed" is no longer "failed"

Prompt 06 §3.5 asked to separate the two while keeping what the frontend sees.

| Situation | Answer | Where |
|---|---|---|
| cookie missing, expired, undecodable, or `spr` false | 401 with the `authentication_failed` body (cookie clearing unchanged), or 403 from `check_authentication_superuser` | `BackupAPIView.authorize`, line 902 |
| the backup tables unreachable (`DatabaseError`, `InterfaceError`) | **500 as the failure it is** - it used to answer "Please log out and in again" | `authorize` re-raises, line 906 |
| archive missing / unreadable / member rejected / beyond the size limit / payload undecodable | 500 with the message the views already used: `No existing backup found!`, `Files are missing!`, `Backup archive member rejected! …`, `Backup archive expands beyond the configured limit!`, `File decryption failed!` | `BackupArchiveError` |
| payload fails the per-domain integrity check | 500 `Backup file integrity check failed! <item errors>` | `BackupIntegrityError` in `_check_integrity` |
| the job slot is held | 500 `Work on backup restore is already ongoing!` | `BackupBusy` / `start_restore` |
| `PUT restore-…` body is not a boolean | 500 `Backup type input error!` | unchanged |

The contract decision prompt 06 asked for is the second row: a database outage answers 500
rather than "log out and in again", because sending an operator to re-authenticate hid the
failure that mattered. Nothing a correctly authenticated superuser session saw before changed
shape, and `test_a_database_failure_is_not_answered_as_an_authentication_failure` pins it by
injecting an `InterfaceError` into `check_authentication`.

## 7. How to run each part, and which test guards it

* **Through the HTTP API**: the 24 routes in §2. `PUT restore-<domain>-backup` returns
  immediately and the work happens in a `BackupRestoreProcess` child - which is why a
  production restore is fire-and-forget and the event log is the only feedback the frontend
  has.
* **Synchronously**, for an operator or a test: `BackupService.perform_restore(internal=bool)`
  - `from shared.services import PROFILES_BACKUP` (or `RESOURCES_BACKUP` /
  `RUNSHEETS_BACKUP`) and call it. Same steps in the same order, in one transaction, with
  exceptions raised instead of logged. A management command wrapping this is the natural
  next step and does not exist yet.
* `destructive_steps()` prints §3's lists; `status()` returns the status endpoint's payload.

| Prompt 06 finding | Guard in `tests/test_backup.py` |
|---|---|
| §1.1 allow-list, `filter="data"`, temp dir | `test_hostile_member_names_are_refused_before_extraction`, `test_symlink_and_directory_members_are_refused`, `test_the_gated_reader_is_the_only_deserialiser_left` |
| §1.2 JSON payloads, gated legacy pickle | `test_a_payload_written_by_a_backup_is_json`, `test_a_legacy_pickle_payload_still_restores_and_says_so`, `test_the_legacy_switch_off_makes_a_pickle_archive_unreadable` |
| §1.3 url-safe key material, key versions | `test_a_full_32_byte_key_still_produces_a_usable_fernet_key`, `test_an_archive_written_with_a_previous_key_version_still_decrypts` |
| §2 consolidation, 24 routes | `test_all_24_backup_routes_keep_their_frozen_anonymous_answers`, `test_the_three_apps_mount_the_same_view_set_and_verb_set`, `test_the_per_app_descriptors_match_the_tables_they_replaced` |
| §3.1 write-first replacement | `test_a_failing_write_leaves_the_previous_archive_intact`, `test_a_put_that_carries_no_archive_keeps_the_stored_one`, `test_the_external_route_refuses_to_invent_an_archive` |
| §3.2 temp dirs, no CWD writes | `test_internal_backup_then_external_download_upload_restore`, `test_a_well_formed_archive_extracts_only_into_the_directory_it_is_given` |
| §3.3 job slot, real state | `test_the_job_slot_keys_are_stable_and_per_app`, `test_the_job_slot_is_visible_from_another_database_session`, `test_a_second_restore_is_refused_while_the_job_slot_is_held`, `test_the_status_endpoint_keeps_its_shape_and_can_report_the_job_state`, `test_the_restore_route_starts_one_worker_per_accepted_call` |
| §3.4 destructive inventory, atomicity | `test_the_destructive_step_inventory_is_the_order_a_restore_performs`, `test_a_restore_that_fails_after_the_first_table_rolls_it_all_back` |
| §3.5 error separation | `test_a_database_failure_is_not_answered_as_an_authentication_failure` |
| §4 event log routes | `test_the_event_log_routes_read_and_clear_this_app_s_rows` |

```bash
cd ~/git/Azura-ELN/backend
.venv/bin/python -m pytest tests/test_backup.py -q      # 56 tests
```

Related documents: `docs/backup-duplication.md` (the survey this pass acted on),
`docs/backup-rotation.md` (key rotation, retiring the pickle reader),
`docs/api/shared.md` §3/§6 (the measured request bodies),
`prompts/06-sub-shared-backup.md` (the findings and the definition of done).




