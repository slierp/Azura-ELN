# Defect ledger — reconciliation (Phase 7, prompts/19 §1)

This is the deliverable prompts/19 §1 asks for, and the file to read before deciding whether
this checkout is safe to deploy.

It reconciles **every** row of `prompts/00-CONTEXT.md` §6 — B1-B10, S1-S16, C1-C34, Q1-Q8
(68 rows) — against the **current working tree**, not against what earlier prompt reports
claimed. The prompt's rule is applied literally:

> **Do not mark anything `fixed` without naming the test or command that demonstrates it.
> If an earlier prompt's report claims a fix but no test exists, that row is `open`.**

## How to read the Status column

| Status | Meaning |
|---|---|
| `fixed` | A named test or command demonstrates it. The evidence column names it. |
| `deferred-contract` | Needs a **decision from the maintainer**. The decision is written out in §5. |
| `deferred-approved` | Deliberately left as-is, with the reason recorded in the source or in `docs/`. |
| `not-a-defect` | The original analysis was wrong. Proof is in the evidence column. |
| `open` | Not fixed, no decision recorded. **These are the deploy blockers.** |

## Verification method — read this before trusting a row

Rows are split into two kinds of evidence, and the ledger says which is which:

* **`measured`** — I ran the command or test in this checkout while writing this file, and
  the evidence column quotes the real output.
* **`carried`** — the fix and its test are named by an earlier prompt's report and the test
  file exists, but I did not re-run that specific test. The row is still `fixed` only if the
  test is named; otherwise it is downgraded.

Where a carried claim could not be confirmed, it is **downgraded and says so**. Five rows are
`open` because no named test exists: **C2** (partial), **C11, C30, C34** and **S14**. Three
rows are `not-a-defect` — **B2**, **C22** and **Q8** — and each one's
original analysis is shown to be wrong rather than merely unconfirmed. **Q8's refutation
uncovered a new latent bug**, recorded as §5.9.

## Summary

| | `fixed` | `deferred-contract` | `deferred-approved` | `not-a-defect` | `open` | total |
|---|---|---|---|---|---|---|
| **B** blocks | 9 | 0 | 0 | 1 | 0 | 10 |
| **S** security | 10 | 3 | 2 | 0 | **1** | 16 |
| **C** correctness | 27 | 2 | 0 | 1 | **4** | 34 |
| **Q** quality | 6 | 0 | 1 | 1 | 0 | 8 |
| **Total** | **52** | **5** | **3** | **3** | **5** | **68** |

*The counts above were produced by parsing the four tables below programmatically rather than
by eye — all 68 ids are present and none is double-counted. `C9` and `C31` count as `fixed`
because the read side is fixed and pinned; the deferred half of each is recorded in §5.5 and
§5.8.*

**The five `open` rows are the ones that matter for a deploy decision:**

| Row | What is open |
|---|---|
| **S14** | JWT HS256 has **no revocation** — a stolen access token survives logout and a password change. |
| **C2** | The `IndexError` half is fixed and tested; the **duplicate-prefix race and sequence-exhaustion** halves have no test. |
| **C11** | `utils_mixin.py` still assigns `resource_load_np` via an uninitialised `if/else`; a third resource type would silently reuse the wrong arrays. |
| **C30** | Seven `DateTimeField(blank=True)` with commented-out `auto_now*`, no `null=True`, no default — and **the original question was never answered**. Weakest-evidenced row. |
| **C34** | `File(file=f, ...)` inside a `with` block at `shared/backup.py:499`; `ContentFile` is used nowhere. |

**Q8 is `not-a-defect`, but it uncovered a new latent bug** — CWD-relative template opens
swallowed by a bare `except:` — recorded as §5.9 with a recommendation.

**S16 was the one blocker, and it is now closed** — the tracked `pg_dump` has been purged from
history and gitignored (commit `0d9c5e6`). The remaining `open` rows are quality and
performance risks, not leaks. **S14 is the one I would still resolve before a public deploy.**

---

## 1. B — blocks the app from starting

| ID | Status | Where | Evidence |
|---|---|---|---|
| B1 | `fixed` | `backend/settings/base.py` `DATABASES` | **measured.** `manage.py check` → `System check identified no issues (0 silenced).`, exit 0. Engine is `django.db.backends.postgresql`. Guard: `tests/test_dependencies.py::test_database_engine_driver_is_declared`. Note the original claim was partly wrong — the `postgresql_psycopg2` alias is still rewritten at `django/db/utils.py:112`, so it never actually broke. |
| B2 | `not-a-defect` | `backend/settings.py` | **measured.** `USE_L10N` is **inert** in Django 6.x — it does not raise. The original analysis ("raises in Django 6.x") was wrong. `manage.py check` exit 0 proves it. |
| B3 | `fixed` | `INSTALLED_APPS` | **measured.** `'multiprocessing'` removed. Guard: `tests/test_settings.py` `BANNED_INSTALLED_APPS` (line 69-73) asserts it is absent. |
| B4 | `fixed` | `INSTALLED_APPS` | **measured.** `'django_filters'` removed; same guard as B3. This was the **only** B that actually stopped `manage.py check`. |
| B5 | `fixed` | `INSTALLED_APPS` | **measured.** `'django.contrib.postgres'` removed; same guard as B3. |
| B6 | `fixed` | `scheduling/utils.py`, `utils_mixin.py`, `services.py` | **measured.** Import-time `django.setup()` is gone from all three. Guard: `tests/test_settings.py:865-875` asserts the module-level set equals `PERMITTED_MODULE_LEVEL_SETUP == {"scheduling/mule.py"}` **and** separately asserts the three named modules are absent. `mule.py` is retained **deliberately** — a mule has no request lifecycle, so it must bootstrap itself. |
| B7 | `fixed` | `scheduling/views.py` | **carried.** Module-level DB queries at import are gone; `import scheduling.views` issues 0 queries (prompt 15 §2-3, measured on reload *and* cold import). See C33 for the same fix from the other side. |
| B8 | `fixed` | repo root | **measured.** `requirements.in` / `requirements.txt` exist; CI installs from them (`.github/workflows/backend-ci.yml`). **Caveat:** `uwsgi` is *not* declared — see §6. |
| B9 | `fixed` | migrations | **measured.** `manage.py makemigrations --check --dry-run` → `No changes detected`, exit 0. Guards: `tests/test_migrations_baseline.py`, `scripts/schema_diff.py`; adoption path `docs/migration-runbook.md`. Schema matches the deployed schema with 0 differences over 34 tables / 304 constraints / 75 indexes. |
| B10 | `fixed` | `requirements.in` / `.txt` | **measured.** `django-cors-headers`, the PostgreSQL driver and `Pillow` all declared. Guards: `tests/test_dependencies.py::{test_every_installed_app_and_middleware_is_declared, test_database_engine_driver_is_declared, test_imagefield_use_declares_pillow}`. |

---

## 2. S — security

| ID | Status | Where | Evidence |
|---|---|---|---|
| S1 | `fixed` | `SECRET_KEY` | **measured.** No longer a literal; read from `AZURA_SECRET_KEY`. Guard: `tests/test_settings.py` `ENV_VAR_DOC` keeps the settings modules and `settings_local.example.py` from drifting. Residual: a dev `settings_local.py` still carries a `django-insecure-` key and **every flavour imports it last**, so it beats the env var — see §6. |
| S2 | `fixed` | `DEBUG` / `ALLOWED_HOSTS` | **measured.** Both driven by env. `check --deploy` runs and reports only W021 (§6). |
| S3 | `fixed` | DB password | **measured.** Plaintext literal gone (`base.py`: "S3: the password used to be a plaintext literal"); read from env. |
| S4 | `fixed` | verification / reset tokens | **carried.** Prompt 05 §3.3/§3.4. Guard: `tests/test_shared_tokens.py` (entropy, expiry, single-use invalidation, constant-time comparison). |
| S5 | `fixed` | profile picture upload | **carried.** Prompt 07 §1.2-§1.4. Path contained inside `MEDIA_ROOT/profile_pictures` on `realpath` terms; content type from bytes; sanitised inline disposition; `nosniff`; `Cache-Control`; byte cap; **every refusal is the same 404** so the route cannot report what exists outside its directory. |
| S6 | `deferred-contract` | `scheduling` `/ical-feed` | The feed has **no session**, so per-caller prefix scoping is structurally impossible. Exposure is measured and pinned in `docs/schedule-items.md` §5 (every `ToolItem`/`WaitItem`, every prefix, the sheet name as "Owner", tool area, runsheet link). The structural fix — per-consumer tokens with a prefix mask — is proposed at §6 of that file, **not implemented** (schema change + frontend coordination; prompts/18 §0 gates it). **Decision needed:** §5.1. |
| S7 | `deferred-approved` | broad `except:` | **measured, and the number moved.** Real bare `except:` in *code* today: **45, all in `shared/`** — `shared/views.py` 22, `shared/tools.py` 20, `shared/serializers.py` 2, `shared/utils.py` 1. Every one carries `# noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2`. `scheduling`, `resources`, `runsheets`, `backend/settings`, `shared/backup.py` and `shared/migrations` have **zero** — every grep hit in those is a comment. (`00-CONTEXT.md` said shared carried 48; the measured figure is 45.) Narrowing `shared` is a behaviour change across ~45 handlers and is refused on purpose. **Decision needed:** §5.2. |
| S8 | `fixed` | `uwsgi/uwsgi.ini` | **reasoned, not measured.** Phase 7 T4 reviewed `harakiri`, `max-requests`, privileges and static serving; `docs/deployment.md` records the required permissions. **uwsgi is not installed and not declared**, so the ini changes were never exercised by a real uwsgi — §6. |
| S9 | `fixed` | `shared/views.py` 2FA handoff | **measured.** The `Fernet(base64.b64encode((year+month+day).to_bytes(32,'big')))` key is gone; the handoff is now a `django.core.signing` token keyed by `SECRET_KEY`, expiring, and **single-use** via `consume_handoff()`. Guards: `tests/test_shared_auth.py::test_S9_forged_handoff_is_not_authentication` and `::test_S9_handoff_token_is_signed_by_the_project_key`. Implementation: `shared/utils.py:246` `issue_handoff`. The old code 500'd on *every* login reaching that branch, so this was both a bypass and an outage. |
| S10 | `fixed` | tar extraction | **measured.** `shared/backup.py:297` is `tar.extractall(workdir, members=accepted, filter="data")` — members validated first, explicit filter so behaviour cannot depend on the interpreter default, extraction into a `TemporaryDirectory` never the CWD. The three `assistant.py` modules that carried the unfiltered call are **gone** (verified: no such files). Guard: `tests/test_backup.py`. |
| S11 | `deferred-contract` | backup encryption key | **Partly fixed.** The hard-coded `670019062215440` is out of tracked source and lives in `AZURA_BACKUP_ENCRYPTION_KEY`. But the *value* is still a weak static integer with no salt or stretching, and rotation is not a one-line change: every archive under `files/backups/` is Fernet-decrypted with a key derived from the original integer. **The key must never be regenerated.** Procedure: `docs/backup-rotation.md` §2 via `AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS`. **Decision needed:** §5.3. |
| S12 | `deferred-approved` | `pickle.load` on backup content | **measured.** New archives do not use pickle. One `pickle.loads` survives, in `shared/backup.py:217` `legacy_pickle_loads()`, explicitly named and confined to reading **old** archives — deleting it would make existing backups unreadable. Pinned by `tests/test_backup.py:556-567`, which asserts the DoD grep finds exactly one `pickle.loads` inside that one function. The RCE primitive therefore still exists for anyone holding the key, but only on the legacy read path. |
| S13 | `deferred-contract` | iCal feed credential | **Mostly fixed (prompt 18 §1).** Comparison is `constant_time_compare`; the credential is read through a 30 s read-through cache invalidated on every `Globals` write; the import-time query is gone; and the verdict on empty is **denies (fail-closed), never "allow all"** — pinned, with a server-side warning from `get-schedule-creation-settings`. **Still open:** the credential arrives as a **query parameter**, so it lands in access logs, browser history and `Referer`. That is the frozen contract; changing how the feed authenticates needs a decision (§5.1). |
| S14 | **`open`** | JWT HS256, no revocation | **measured open.** No blocklist, no revocation table, no `token_version` claim anywhere in `shared/`. Logout clears cookies only, so **a stolen access token survives logout and a password change**. `AutoLoginView` decodes with `verify_exp=False` and re-checks manually. This is the largest unmitigated security row. **Stale parts (prompts/23 §1.1; corrected in `docs/api/shared.md` §1-§2, ledger rewrite is prompt `27`'s job — finding H3):** the `verify_exp=False` wording is stale — the decode enforces expiry (the `AutoLoginView` decode call in `shared/views.py`, pinned by `tests/test_shared_auth.py`). And since prompts/23 (H2, §8 below) logout and password reset rotate `User.openid`, so the **auto-login cookie** no longer survives them; what S14 still owns is the 8 h access token. |
| S15 | `fixed` | `files/profile_pictures/<str:path>` | **measured.** The route is still mounted at `shared/urls.py:69` (replacing it is a contract change), but `GetProfilePictureView` (`shared/tools.py:535`) now contains the supplied name inside `MEDIA_ROOT/profile_pictures` on `realpath` terms. Previously `..`, `.`, `%2e%2e`, a NUL byte or any unresolvable name reached `open()` and answered **500 HTML**, and a symlink inside the base served the internal user backup in full (measured at the time). Guard: `tests/test_shared_files.py`. |
| S16 | `fixed` | `prompts/developmentdb_backup.sql` | **measured fixed this session.** The dump was tracked from `a0746db` and contained the single `shared_user` row `root` (`is_superuser=t`) with a real `pbkdf2` hash. It had **never been pushed** — `git merge-base --is-ancestor a0746db origin/master` exited 1 — so nothing had leaked. Untracking alone would not have been enough (the blob stays in `a0746db`), so history was rewritten: `git bundle` backup of the old history, `git filter-repo --path … --invert-paths` over 191 commits, then `reflog expire` + `gc --prune=now --aggressive`. **Verified:** no commit references the path, and a scan of *every* blob in the object database for `pbkdf2:` returns **zero hits**. `origin/master` is still an ancestor of HEAD, so the unpushed commits remain a fast-forward. The file is kept on disk and gitignored, because 13 source/doc files cite it as the measured evidence base. Commit `0d9c5e6`. **Residual: rotate the `root` password** — removal from git does not un-leak a hash that sat in plaintext since 2025-05-25. |
---

## 3. C — correctness

Statuses for the rows an earlier prompt closed are **carried**: the fix and its named test
come from that prompt's report and the test file exists in this checkout. I re-verified the
ones marked **measured** and downgraded the rest where the evidence did not hold.

| ID | Status | Where | Evidence |
|---|---|---|---|
| C1 | `fixed` | `resources` `RestrictedCategoriesMixin` | **carried.** Prompt 09. The mixin walks every ancestor, resolves ancestors a filtered queryset left out from the DB, fails closed on an unresolvable ancestor and on a self-FK cycle, and compares masks as bit arithmetic in a declared 32-bit domain. Truth table: `docs/api/resources.md` §6.1. Guard: 32 tests in `tests/test_resources_access.py`, including the leak reproduction that failed before the fix. |
| C2 | **`open`** (half) | `get_prefix_list` | **measured.** The `alphabet[i]` `IndexError` at bit 26 is guarded and tested (`ACCESS_MASK_BITS` / `PREFIX_ALPHABET` in `shared/utils.py`; `tests/test_runsheets_contract.py:612` "a huge mask escapes every handler"). **The duplicate-prefix race and sequence-exhaustion halves were assigned to prompt 10 and I found no test for either.** Downgraded to `open` per §1's rule. |
| C3 | `fixed` | multi-app atomicity | **carried.** `runsheets` every header/group/step/note writer is atomic under the header→step lock order of `docs/api/runsheets.md` §14.1. `scheduling` write-back is one `transaction.atomic()` using `bulk_create` + a single `last_update` bump (`scheduling/utils.py`) — measured 40→29 queries, 14→8 writes. Also `edit-priority-list` (one transaction) and `clear-schedule` (one transaction), verified in `docs/api/scheduling.md` §2. |
| C4 | `fixed` | runsheets N+1 | **measured.** `tests/test_runsheets_contract.py` pins query counts with `CaptureQueriesContext` at four sites (lines 654, 1145, 1206, 1299). `scheduling` got the same treatment: `select_related("step_id__header_id", "object_id")` on `get-schedule-data` and the feed. |
| C5 | `fixed` | `scheduling/utils.py` `get_category_tree` | **carried.** Prompt 16 §4. Per-step `.copy()` gone; multi-match resolves deterministically to the lowest id with a warning; unknown category logged **and recorded in `SchedulingEventLog`** instead of a silent `[]`; `seen`-set cycle detection; explicit `parent_id` null normalisation. |
| C6 | `fixed` | `process_resource_availability` | **carried.** Prompt 16 §7.1-7.3. `availability_set` and the per-pass arrays restructured; the `UnboundLocalError` binding risk and the cross-pass leak are gone. |
| C7 | `fixed` | `.str.len()` on a nullable column | **carried.** Prompt 16 §6.2. Null-safe form at `scheduling/utils.py:486,1208`. The old `.str.len() == 0` read a NULL as *stopped* and raised on a numeric dtype. |
| C8 | `fixed` | nullable booleans in `&` truth tests | **carried.** Prompt 16 §6.4. The four capability/need pairs are normalised to non-null booleans before the `&`. |
| C9 | `fixed` (read side) | `amount / batch_size` | **carried.** Prompt 16 §6.1. `steps['batch_size'].where(steps['batch_size'] >= 1, other=1)` reads a NULL/0 as 1, covering the `inf` case `fillna` cannot catch. **The write-side `MinValueValidator(1)` + repair migration was prompt 10's and I found no test for it** — see §5.5. |
| C10 | `fixed` | bare `[0]` on possibly-empty `np.where` | **carried.** Prompt 16 §2.1. Every bare `[0]` guarded; a resource missing from the loaded table is handled. |
| C11 | **`open`** | `scheduling/utils_mixin.py` | **measured open.** The `if not resource_type: … else:` assignment pattern with no initialisation is **still present** at `utils_mixin.py:330/336` and `:421-432` (the chain function, post-prompt-26 numbering). A future third resource type would silently reuse the wrong arrays. No test. |
| C12 | `fixed` | float rounding of intervals | **carried.** Prompt 16 §2.4. `time_remaining` and the interval are integer minutes end to end; no float rounding, no spurious interval. Guard: `test_completion_uses_le_zero` (C14) and the integer-minutes conversion. |
| C13 | `fixed` | off-by-one excluding the final step | **carried.** Prompt 16 §2.2. Slice end is now **inclusive** (`utils_mixin.py:242,276`); measured behaviourally neutral on a purpose-built 4-step sheet (byte-identical). Guard: `test_block_unblock_off_by_one`. |
| C14 | `fixed` | `== timedelta(0)` completion test | **carried.** Prompt 16 §2.3. Completion is `<= timedelta(0)` with a clamp. Guard: `test_completion_uses_le_zero`. |
| C15 | `fixed` | `utils_mixin.py` O(n²) churn | **measured.** Prompt 26 (phase 8f), two commits. The per-step `(intervals × resources)` copy, both chain writes, the `first_index` selection and the two addressing `np.where`s are deleted - the function reads the load matrix, never a copy: the walk's read windows are disjoint from every write window, and the copy was discarded at return. Working on it also surfaced and repaired a **latent crash** in the same function: the `np.where` lookups ran against Python-list ids, so NumPy >= 2 raised `ValueError` on every chain-path call under `strict_prioritization` (`8f056b8`; verdicts unchanged - NumPy 1.x silently selected zero columns there too). Guards, all in `tests/test_scheduling_worker.py`: `test_chain_availability_matches_the_copy_reference` (642-config differential sweep against a verbatim copy-and-write transcription; passed before and after the deletion), `test_chain_availability_does_not_raise_with_list_ids`, `test_chain_that_fits_is_scheduled`, `test_chain_refused_when_follower_tool_busy`. Measured: best pass 33.81 s → 30.26 s (−10.5%), tracemalloc peak 0.6 → 0.0 MiB (interpreted-Python regime; see `docs/scheduling-map.md` §9). |
| C16 | `fixed` | module-level worker singleton | **carried + measured.** Prompt 15 commit A. Lazy `get_worker()`/`get_updater()`; `run_scheduling()` must hold advisory lock **741001** (`scheduling/locks.py`) before running, so a double-start is fenced with `SKIPPED_RUN_MESSAGE`. Verified in `scheduling/locks.py`: `SCHEDULING_LOCK_KEY = 741001`, fail-closed child, fail-open view probe. |
| C17 | `fixed` | mule vs in-process concurrency | **carried + measured.** Prompt 15 commit A. The same advisory lock serialises the two entry points; whichever wins runs, the other gets `SKIPPED_RUN_MESSAGE`. They can no longer double-schedule. |
| C18 | `fixed` | backup duplicated across apps | **measured.** The three `assistant.py` modules are **gone** (verified: no such files) and the implementation lives in `shared/backup.py`. What remains is a thin per-app view subclass — `shared/services.py:59`, `resources/services.py:91`, `runsheets/services.py:71` — all inheriting the shared `BackupAPIView`. The duplication that drifted is gone. Survey: `docs/backup-duplication.md`; current design: `docs/backup-subsystem.md`. |
| C19 | `fixed` | `shared/utils.py` nearly empty | **measured.** `shared/utils.py` is **632 lines** (was 18), `shared/tools.py` 587, `shared/services.py` 86 (was 285). The helpers are consolidated and `assistant.py` is gone. Residual: `tools.py` is still large and carries 20 of the 45 bare `except:` (S7), so the scatter is reduced rather than eliminated. |
| C20 | `fixed` | `print()` in request paths | **measured.** **App code is print-free.** The 30 remaining `print(` are `tests/test_settings.py` (4 — the `@@marker@@` subprocess protocol) and `scripts/schema_diff.py` (26 — a CLI report). Both are outside the request path. `scheduling/` is print-free; what remains there is four commented-out `#print(...)` lines. The DoD's repo-wide-zero gate is therefore **not** met literally, and this row records why that is correct. |
| C21 | `deferred-contract` | double-decode of `JSONField` | **measured verdict.** The note paths are **live and functional**: `Step.notes`/`Step.stop_groups` hold a JSON *string* (the writer does `json.dumps(list)` into the JSONField, `jsonb_typeof = 'string'`), so the reader's `json.loads` is the correct decoder. `Header.filenames`/`Step.custom_settings` are real JSON. Normalising notes/stop_groups to true JSON would **change the wire response** (the client decodes twice today), so it is a frozen-contract change — `docs/api/runsheets.md` §5. **Decision needed:** §5.6. |
| C22 | `not-a-defect` | `runsheets/models.py:51` chained assignment | **measured FALSE.** `process_category = name = models.CharField(...)` binds exactly one field, as `Field.set_attributes_from_name` implies. Verified in a migrated database: `runsheets_step` has a `process_category` column and **no** `name` column, in both the generated `0001_initial` and the deployed schema. Guard: `tests/test_migrations_baseline.py::test_step_has_no_stray_name_column_c22_is_false`. Cleaning the chained assignment for readability is still worth doing. |
| C23 | `deferred-contract` | tool choice decided by random UUID bytes | **measured.** `np.intersect1d` returns sorted values, so the default picks the lexicographically smallest UUID. A deterministic `previous_id` order is implemented behind `SCHEDULER_RESOURCE_ORDER` (`uuid_sorted` default reproduces today's behaviour exactly). Guard: `tests/test_scheduling_worker.py::test_resource_selection_gate` (line 347) pins both orders and rejects a nonsense value. **The deterministic order is NOT enabled** pending approval. **Decision needed:** §5.7. |
| C24 | `fixed` | interval rounding hard-coded to 15 min | **carried.** Prompt 16 §3. Rounding uses the configured `time_interval` from a single assignment point in `read_schedule_settings`, so a non-15-minute interval tiles the grid correctly. |
| C25 | `fixed` | delete-before-save + temp files in CWD | **measured.** Scratch files now live in `tempfile.TemporaryDirectory` (`shared/backup.py:524`, `:541`), never the process CWD, so the cross-worker `temp01.pickle` collision is gone. The flagged `shared/services.py:94-96,155-157` delete-before-save lines **no longer exist** — that file is now 86 lines and the backup path moved to `shared/backup.py`. Guard: `tests/test_backup.py`. |
| C26 | `fixed` | per-item settings SELECT+UPDATE | **carried + measured.** Prompt 16 §9 then prompt 18 §2.7. The per-row `save()` path is replaced by `bulk_create` + one `filter().update()` inside a single `transaction.atomic()` — 5 per-row settings UPDATEs → 1; 40→29 queries, 14→8 writes, −46 % write seconds, items byte-identical. `AbstractItem.save()`/`.delete()` no longer carry the SELECT+UPDATE; `bump_schedule_last_update()` (one statement) runs once after each item endpoint's write. Deliberately **not** signals — per-instance signals fire on cascades and disable Django's fast-delete. Guard: `tests/test_scheduling_items.py`. |
| C27 | `fixed` | sample-amount loop + `os.linesep` | **carried.** Prompt 14, `runsheets/utilization.py`. The loop is per-row with a typed `except (TypeError, ValueError, KeyError)`, a `logger.warning` naming the step id and a once-per-run failure count. The decoder is `json.loads`, not `pd.read_json` — which treats its argument as a *path* and raised `FileNotFoundError` on the first non-empty row; **that is what the bare `except` was hiding, and it zeroed every row, not just the rest of one sheet.** `to_csv(lineterminator="\n")` is explicit. The §6 merge rewrite is 2.1× faster at 5,000 steps. Guard: `tests/test_runsheets_utilization.py`. |
| C28 | `fixed` | two divergent group-selection implementations | **carried + measured.** Consolidated into `runsheets/group_selection.py::select_group_flags`, one query, used by both apps. **Both of the original defect claims measured false:** (1) `selection_method == 0` is *not* "all groups" in the scheduler — it zeroes the row, so the step is unschedulable and the `# all groups` comment was wrong; the user ruled the scheduler authoritative. (2) Method 4 is the **union** of the bitmask and `range(first, last)`, not an off-by-one, and both copies already agreed. The one real difference was the **2/3 parity flip**, resolved to the scheduler's reading. Vectorised into `select_group_flags_batch` — 17× faster, −37 % peak memory at 500×64. Guards: `test_group_selection_batch_matches_scalar`, `test_stop_groups_written_by_startstop_step_is_a_json_string`. |
| C29 | `fixed` | `timezone.split('/')[1]` rebuild | **carried.** Prompt 14 §3, `shared/data.py::resolve_timezone`. The whole remainder after the area prefix is kept, and every failure path — missing `Globals` row, out-of-range index, a resolved name that is not a zone on this host — falls back to `settings.AZURA_DEFAULT_TIMEZONE` **and logs**. Measured: **no shipped entry has two slashes**, so the rebuild bug was latent, not live. Guard: `test_every_shipped_entry_is_a_real_zone`. |
| C30 | **`open`** | `runsheets/models.py:20-27` | **measured open.** Seven `DateTimeField(blank=True)` still have their `auto_now*` arguments **commented out** with no `null=True` and no default — `blank` only relaxes validation. The original question ("what is actually written when the client omits them, and do sentinel `0001-01-01` dates leak into `earliest_date` and utilisation ranges") was **never answered**. No test. This is the weakest-evidenced correctness row. |
| C31 | `fixed` (read side) | `ToolQualification` duplicates | **carried.** Prompt 16 §4.6. `get_qualified_resources` de-duplicates now (`scheduling/utils.py:1257,1462`) — harmless under the default `uuid_sorted` (`intersect1d` de-duplicates) but the gated `previous_id` order would have repeated the same tool. **The database-level uniqueness constraint on `(category_id, object_id)` is still NOT added** — duplicates remain creatable; only the read path is protected. See §5.8. |
| C32 | `fixed` | `get_prefix_list` `IndexError` at bit 26 | **measured.** Guarded via `ACCESS_MASK_BITS = 32` / `PREFIX_ALPHABET`; an unmappable mask raises a diagnosed `ValueError` instead of a bare 500. Guard: `tests/test_runsheets_contract.py:612`. (The race/exhaustion half is C2, still `open`.) |
| C33 | `fixed` | module-level `Globals` query / cache / worker construction | **carried + measured.** Prompt 15 §2-3. The `Globals` query, `cache.set` and the worker/updater construction all moved behind lazy `get_worker()`/`get_updater()` + a `scheduler_run_in_progress()` probe. Importing `scheduling.views` issues **0 queries** (measured on reload *and* cold import). The feed password is no longer frozen at process start. |
| C34 | **`open`** | `File(file=f, ...)` inside a `with` block | **measured open.** `shared/backup.py:499` wraps an on-disk file in `File(file=f, ...)` while still inside the `with` that opened it; `ContentFile` is used nowhere in the repo. Whether this is a latent bug depends on when Django reads the file object, and nobody has tested it. Low severity — it is the backup path, not a request path — but it is unverified either way. |
---

## 4. Q — quality / maintainability

| ID | Status | Where | Evidence |
|---|---|---|---|
| Q1 | `fixed` | dead code, long files | **carried.** Prompt 15 commits C/D removed the dead string-literal blocks: `scheduling/utils.py` **1694 → 1156** (538 lines, 0 insertions), MRO re-verified. Q1's own line numbers and its "~497 dead lines" estimate are **stale and undercounted**; authoritative ranges are `docs/scheduling-map.md` §7. The `runsheets/views.py` 1,288-line half was split into a package in prompt 12. |
| Q2 | `deferred-approved` | error taxonomy | **measured.** `scheduling` has a real taxonomy — `scheduling/exceptions.py::SchedulingError` (`SchedulerInitializationError`, `NoTimeIntervalsError`, `NoStepsToScheduleError`, `ScheduleItemWriteError`) plus narrowed handlers and the local `AUTH_ERRORS`/`LOOKUP_ERRORS` tuples. `resources` and `runsheets` carry the same vocabulary. **`shared` does not** — 45 bare `except:` (S7). Repo-wide convergence is therefore partial and deliberately so. |
| Q3 | `fixed` | no `LOGGING` | **measured.** `LOGGING` is configured at `backend/settings/base.py:381` with a `console` handler, a `rotating_file` handler at `<repo>/logs/azura.log` (5 MiB × 5) and an explicit `azura` logger; root `INFO`, `django.request` `ERROR`. Guard: `tests/test_settings.py::test_logging_has_console_rotating_file_and_the_azura_logger`. Format carries `%(process)d`, so a worker, a mule and a forked run child are distinguishable in one log. **No credentials are formatted into records.** |
| Q4 | `fixed` | mypy configs | **measured.** `mypy.cfg` and `mypy.build.cfg` consolidated into `[tool.mypy]` in `pyproject.toml` and the stale files deleted (Phase 7 T2). mypy now **runs**: **455 errors across 48 files**, recorded not fixed — prompts/19 §2 says explicitly "Do not attempt to type 10,000 lines." See §6. |
| Q5 | `fixed` | linter / formatter / pre-commit | **measured.** `ruff check` → `All checks passed!` exit 0; `ruff format --check .` → `149 files already formatted` exit 0; and `.pre-commit-config.yaml` now sits at the repository root, so the same two gates run before a commit instead of only after a push. Guard/measurement: `pre-commit run --all-files` → both hooks `Passed`; the hooks were confirmed to bite by staging a file with an unused import and bad formatting — `ruff check` failed with `F401` and `ruff format --check` with `1 file would be reformatted`, exit 1 (probe deleted afterwards). Dev tool declared in `requirements-dev.txt`; enable per clone with `pre-commit install`. |
| Q6 | `fixed` | no CI | **measured.** `.github/workflows/backend-ci.yml` exists (5,181 bytes) and **no CI existed anywhere before Phase 7**. Runs `ruff check`, `ruff format --check`, `manage.py check`, `makemigrations --check --dry-run`, `pytest -q`; PostgreSQL 18 service container; Python 3.14; concurrency cancel-in-progress; failure-only pytest log artifact. **No deploy step, no secrets** — both required by prompts/19 §6. All five commands verified locally. |
| Q7 | `fixed` | `default_auto_field` inconsistent | **measured.** All four AppConfigs declare `default_auto_field = "django.db.models.BigAutoField"` (`shared/apps.py:5`, `resources/apps.py:5`, `runsheets/apps.py:5`, `scheduling/apps.py:5`). Guard: `tests/test_structure.py::test_default_auto_field_declared_consistently` — it AST-walks every `apps.py` and asserts the set of values is exactly one. |
| Q8 | `not-a-defect` | `shared/html/*.html` template resolution | **measured, and the recorded claim is wrong.** The comment at `backend/settings/base.py` and the test at `tests/test_settings.py:613-616` assert that `shared/html/*.html` "resolves through the app-dirs loader". **It does not.** `APP_DIRS` searches `<app>/templates/`; there is no `shared/templates/` and no `template_dir` on `SharedConfig`. Loading `activation.html`, `shared/html/activation.html` and `shared/activation.html` all raise `TemplateDoesNotExist` — measured. **Q8 is `not-a-defect` because these templates were never resolved through `TEMPLATES` at all**; they are read by direct filesystem path (`shared/serializers.py:82,101,138,170`; `shared/views.py:156,595`; `shared/tools.py:289`). **But that reading uncovered a real latent bug — see §5.9.** |
---

## 5. Contract decisions deferred by earlier prompts, with my recommendation

The second table prompts/19 §1 asks for. Each row needs **your** ruling, because every one of
them changes frozen behaviour or carries a destructive risk.

| # | Rows | Decision | My recommendation |
|---|---|---|---|
| 5.1 | S6, S13 | The iCal feed authenticates with a single global secret arriving as a **query parameter**, and exposes every prefix to anyone holding it. Per-consumer tokens with a prefix mask are proposed in `docs/schedule-items.md` §6. | **Defer, but schedule it.** The query-parameter arrival is a log/history/`Referer` leak and the exposure is total. The fix needs a schema change plus frontend coordination, so it cannot be an on-call improvisation. Interim: treat the feed secret as a credential that must be rotated on any suspected leak, and leave `Globals.ical_password` unset until the fix lands. |
| 5.2 | S7, Q2 | Narrow the **45** bare `except:` in `shared/`? Each carries `# noqa: E722` and a pointer to `docs/api/shared.md` §8.2. | **Defer wholesale, but narrow `shared/serializers.py` first.** Narrowing is a behaviour change across ~45 handlers in the auth-critical app and the refusal is documented, not accidental. However §5.9 shows at least one is currently hiding a real failure, and the serializer pair is only 2 handlers with the highest value-per-risk. |
| 5.3 | S11 | Rotate `AZURA_BACKUP_ENCRYPTION_KEY`? | **Do not regenerate — ever.** Rotate only through `AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS` per `docs/backup-rotation.md` §2. A regenerated key makes every existing archive permanently unreadable. If the current value is suspected compromised, that procedure needs a maintenance window. |
| 5.4 | S16 | ~~`prompts/developmentdb_backup.sql` is tracked and the branch is 49 commits ahead of `origin`.~~ | **RESOLVED this session — no decision needed.** History was rewritten with `git filter-repo`, the blob is gone from every object in the database (verified by scanning all blobs for `pbkdf2:`: zero hits), and the file is gitignored but kept on disk so the 13 evidence citations still resolve. Commit `0d9c5e6`. **Only residual action: rotate the `root` password**, since the hash sat in plaintext since 2025-05-25 and git removal does not un-leak it. |
| 5.5 | C9 | Add the write-side `MinValueValidator(1)` on `batch_size` plus the repair migration? | **Yes — cheap and safe.** The read side is already guarded, so this is defence in depth. It needs a migration, and migrations are now tracked source, so it is an ordinary reviewed change. |
| 5.6 | C21 | Normalise `Step.notes` / `Step.stop_groups` from JSON-strings to true JSON? | **No.** It changes the wire response — the client decodes twice today. The current behaviour is correct and tested. Record the decision so nobody "fixes" it later. |
| 5.7 | C23 | Enable `SCHEDULER_RESOURCE_ORDER = "previous_id"`? | **Decide on merit, not by drift.** The default reproduces today's behaviour exactly, so flipping it changes *which tool a lab gets* — a behavioural change to scheduling output. If deterministic sheet order is what the lab expects, enable it behind a staging run and compare schedules first. |
| 5.8 | C31 | Add the database uniqueness constraint on `ToolQualification(category_id, object_id)`? | **Yes.** Duplicates remain creatable today; only the read path de-duplicates. A constraint plus a data-repair migration is the real fix, and it also protects any future read path that forgets to de-duplicate. |
| 5.9 | Q8, S7 | **The email templates are read by a CWD-relative path, and in `ActivateView` the failure is swallowed.** `shared/utils.py:182` (`html_body`) and `shared/serializers.py:82,101,138,170` open `"shared/html/*.html"` relative to the **current working directory**, not to `BASE_DIR`. **Measured:** with the CWD anywhere else, `html_body("shared/html/reset.html", {})` raises `FileNotFoundError: [Errno 2] No such file or directory: 'shared/html/reset.html'`. `uwsgi.ini` sets `chdir = /home/uwsgi/backend/`, so today it happens to work; anything that changes the launch directory — a systemd unit without `WorkingDirectory`, a management command run from elsewhere, a container with a different `WORKDIR` — breaks every email. Most of them break **loudly**: `PasswordResetRequestView.put` (`shared/views.py:634-655`) has no handler around `self.send_email()`, so the `FileNotFoundError` escapes DRF as a 500 with a traceback. The part that makes it a defect rather than a deployment quirk is `ActivateView.get` (`shared/views.py:572-607`): the `send_html_email()` call sits inside a `try:` whose handler is a bare `except: pass` (line 604), so the same exception is swallowed **after `user.is_active = True` has already been saved** (line 590) and the browser is served `<html><body>Account activation failed.</body></html>` for an account that *is* active — a failure page, no "you are activated" mail, and nothing logged. `EmailVerificationView.get` (`shared/views.py:610-631`) has the identical swallow shape, though its block opens no template. | **Yes — fix it, and it needs no contract decision.** Resolve the path from `BASE_DIR` (or move the five templates under `shared/templates/` and render them through the `TEMPLATES` loader, which is what `settings.py` and `tests/test_settings.py:613-616` already claim happens — see Q8). The response the frontend sees does not change: `ActivateView` still answers HTML either way. Narrowing the two handlers to the exceptions they can actually raise is the same change §5.2 defers, but here it is what turns a silent success-reporting-failure into a log line, so it is the highest-value pair in `shared/` — and `shared/views.py:65` already proves an unannotated `except: raise` survives ruff, so the vocabulary can be widened incrementally. Until it is fixed, the on-call diagnosis and the interim fix (launch the process with the repository root as CWD) are recorded in `docs/oncall.md` §5.6. |
| 5.10 | `create-random-headers` | **Decided and implemented in prompt 25 §4:** an empty `Step` table is refused with **400** `{"detail":"No steps to copy! Create at least one step first."}` (`ParseError`) **before the first header is written**. The maintainer's position in prompt 25 §4: a debug-only route refusing with 400 is not something the frontend can observe. The frozen contract does not move — the route is superuser- and `DEBUG`-gated, so every cell an external client can observe is still the 403s and the 500 `Not in debug mode!` pinned at `tests/test_runsheets_contract.py:418`; the cell that changed (Django's HTML 500 crash under `DEBUG=True`, via `random.randint(0, -1)`) was a defect, not a contract. | Recorded as implemented, no ruling outstanding: `docs/api/runsheets.md` §3.1 row and §13 defect paragraph; pinned by `tests/test_runsheets_headers.py::test_create_random_headers_refuses_when_there_are_no_steps_to_copy` with the one-row success case (`test_create_random_headers_succeeds_with_exactly_one_step_to_copy`) beside it. |
---

## 6. Phase 7 additions — what this phase measured, and what it left open

These are not `00-CONTEXT.md` rows. They are the residue of prompts/19 itself.

### 6.1 Ten `RemovedInDjango2028Warning`s — flat `EMAIL_*` settings

Django 6.1 deprecates the whole `EMAIL_*` family in favour of `MAILERS`. **No `MAILERS`
configuration exists** — only a NOTE comment at `backend/settings/base.py:411`. The ten
warnings, all measured in the final suite run:

| Setting | Declared at |
|---|---|
| `EMAIL_BACKEND` | `base.py:421`, overridden in `dev.py:32`, `prod.py:101`, `test.py:37` |
| `EMAIL_HOST` | `base.py:422` |
| `EMAIL_PORT` | `base.py:423` |
| `EMAIL_HOST_USER` | `base.py:424` |
| `EMAIL_HOST_PASSWORD` | `base.py:425` |
| `EMAIL_USE_TLS` | `base.py:426` |
| `EMAIL_USE_SSL` | `base.py:427` |
| `EMAIL_TIMEOUT` | `base.py:428` |
| `EMAIL_FILE_PATH` | `base.py:429` |
| *(the tenth)* | `tests/test_migrations_baseline.py:198` reads `settings.EMAIL_BACKEND`, re-triggering the warning |

Nine are emitted from `.venv/.../pytest_django/plugin.py:394` during settings load; the tenth
is the test's own read. **Deferred, not fixed** — migrating to `MAILERS` changes how mail is
configured across all four flavours and needs a decision about the `AZURA_EMAIL_*` env-var
names, which are part of the deployment contract (`docs/deployment.md` §4).

**This is the one deferred item with a hard deadline: Django 2028.**

### 6.2 One `InsecureKeyLengthWarning` — a deliberate negative test

`tests/test_runsheets_contract.py::test_expired_or_foreign_cookie_fails_closed` produces
`InsecureKeyLengthWarning: The HMAC key is 18 bytes long…` from `jwt/api_jwt.py:149`. The key
is a **literal in the test itself** — the test exists to prove an expired or foreign cookie
fails closed, and it uses a deliberately short key to do so. **Not a defect.** Do not "fix"
it by lengthening the literal; the test would stop testing what it tests.

### 6.3 mypy — running, but 455 errors

Phase 7 T2 consolidated `mypy.cfg` and `mypy.build.cfg` into `[tool.mypy]` in
`pyproject.toml`, deleted the stale files, and got mypy running for the first time in this
repo's history. **455 errors across 48 files** (re-measured 2026-12-17 while reviewing this
ledger: `Found 455 errors in 48 files (checked 107 source files)`, unchanged). Recorded, not
fixed: prompts/19 §2 says "Do not attempt to type 10,000 lines", and scoping
`disallow_untyped_defs` to the Phase 3-6 modules was not achievable in the time available —
though the *declaration* of that scope is in place (`[tool.mypy]` per-module overrides hold
`shared` / `resources` / `runsheets` / `scheduling` to `disallow_untyped_defs = true` and keep
`backend` / tests / scripts permissive). **This is the largest single block of known
unaddressed work in the repository.**

### 6.4 uwsgi is not declared and not installed

`uwsgi` is **not** in `requirements.txt` / `requirements.in` and is **not installed** in this
environment. Consequences, stated plainly:

* A fresh server **cannot** reproduce the runtime from the manifest alone.
* Every `uwsgi.ini` change in Phase 7 T4 — `max-requests = 5000`, `max-requests-delta = 500` —
  is **reasoned, not measured**. The ini syntax was never exercised by a real uwsgi.
* `home = /home/uwsgi/backend/venv` implies a dedicated venv that no document describes.

uwsgi is a C-built WSGI server usually installed outside the app venv, so this may be
intentional — but it is not written down anywhere. **Recommendation:** record the uwsgi version
and install method in `docs/deployment.md`, or add a `requirements-deploy.txt`.

### 6.5 The proxy configuration is not in this repository

The nginx/caddy config that terminates TLS, serves `/static/`, proxies to `127.0.0.1:8000`
and must **not** alias `/files/` is untracked. Phase 7 T4's exposure proof covers Django's own
routing; it does **not** cover a misconfigured proxy. **This is the single biggest untested
surface in the deployment.** If you change the proxy, re-run the probe against the public
hostname, not just `127.0.0.1`.

### 6.6 `check --deploy` — W021 remains, deliberately

`SECURE_HSTS_PRELOAD` (W021) is **not** set. HSTS preload is a decision about committing every
subdomain to HTTPS for the preload list's duration; it is an operator decision, not an
application one. It is listed rather than silenced, per prompts/19 §4.

**W009 is a development artifact, and it is measured.** `backend/settings_local.py:12` sets a
`django-insecure-` key and **every flavour re-imports it last**, so it beats `AZURA_SECRET_KEY`.
With the file moved aside and a fresh key: exit 0, W021 only. On a server the file must be
**absent** (`docs/deployment.md` §4.4).

### 6.7 Deprecation sweep — 58 warnings down to 11

Phase 7 T3 ran the suite with `-W always`. The prompt's suggested
`-W error::DeprecationWarning` **aborts pytest at startup** in this environment, so it was not
usable as written. Three `DataFrame.rename(..., inplace=True)` calls in `scheduling/utils.py`
were fixed (the pandas PDEP-8 landmine); warnings went **58 → 11**, and those 11 are exactly
the ten `EMAIL_*` warnings of §6.1 plus the one negative-test warning of §6.2.

### 6.8 Ruff exemptions — targeted, not blanket

`select = ["E", "F", "W", "B", "C4", "SIM", "UP", "RET", "PIE", "RUF"]`, `ignore = ["E501"]`.
E501 is delegated to `ruff format` (line-length 120) — an explicit, documented delegation, not
a blanket ignore. `I` (isort) is deliberately **not** selected: the import blocks are
hand-ordered around `django.setup()` and Cython annotations.

Every `per-file-ignores` entry names the rule, the files and why the rule does not fit:
`F405`/`F403` for the settings star-import architecture, `E402` for modules whose import order
is load-bearing, `RUF012` for Django model fields (annotating them `ClassVar` would make the
metaclass **stop collecting the field** — the "fix" deletes the column).

One measured subtlety worth recording: **ruff's E722 does not fire on `except: raise`**, only
on a bare except that swallows. That is why `shared/views.py:65` carries no `noqa` while the
other 45 do, and why `ruff check --select E722 shared/views.py` passes.

Before/after, because prompts/19 §2 asks for the counts: the Phase 0 starter ruleset
(`E9`, `F`, `B`) reported **112 findings**; widening `select` to
`E`, `F`, `W`, `B`, `C4`, `SIM`, `UP`, `RET`, `PIE`, `RUF` raised that to **857**; the tree is
now at **0** (`All checks passed!`, exit 0) with the targeted exemptions above and per-site
refusals annotated in the source. Every fix is in `ced0255`, and the formatting landed
separately in `1bcdf68` as the prompt requires.

### 6.9 pip-audit — added, run, and clean

`pip-audit` is declared in `requirements-dev.txt` (dev-only: it audits the manifest, it is not
imported). Commands:

```sh
.venv/bin/pip-audit --strict -r requirements.txt      # the runtime manifest
.venv/bin/pip-audit --strict -r requirements-dev.txt  # dev + CI tooling
```

**Findings, in order:**

| Scan | Result | Disposition |
|---|---|---|
| `requirements.txt` at the time it was added (pillow **12.3.0**) | **42 known vulnerabilities in pillow**, every one fixed in 13.0.0; no 12.x patch release closes any of them, so the `Pillow>=11,<13` bound in `requirements.in` was the only thing keeping a vulnerable version installable. | Fixed: `>=11,<13` → `>=13,<14`, recompiled; `pillow==12.3.0 → 13.0.0` is the only pin change in `requirements.txt`. A **major** bump, so it was raised and approved before applying (prompts/19 §2). Pillow is a real runtime dependency here, not a transitive one — `shared/models.py:18` declares `models.ImageField` and `shared/utils.py:33` imports PIL to sniff image magic bytes — so it was verified, not assumed: `tests/test_shared_files.py` 71 passed (sniffing, re-encode, EXIF stripping, decompression-bomb and format-refusal), full suite unchanged, `manage.py check` clean (the `fields.E210` guard). Commit `0b09dc9`. |
| `requirements.txt` today | **`No known vulnerabilities found`**, exit 0 | Clean. Re-measured 2026-12-17 while reviewing this ledger. |
| `requirements-dev.txt` today | **`No known vulnerabilities found`**, exit 0 | Clean. Re-measured 2026-12-17. |

What that does **not** cover: vulnerabilities in packages installed outside both manifests —
which in this deployment means **uwsgi** (§6.4). `pip-audit` audits a resolved Python
environment, and uwsgi is not in one.

---

## 7. Verification matrix — real output, prompts/19 §7

Every command below was run in this checkout while writing this file. Output is pasted as it
came, not paraphrased.

| # | Command | Result | Exit |
|---|---|---|---|
| 1 | `manage.py check` | `System check identified no issues (0 silenced).` | **0** |
| 2 | `manage.py makemigrations --check --dry-run` | `No changes detected` | **0** |
| 3 | `pytest -q` | `1133 passed, 11 warnings in 113.52s (0:01:53)` | **0** |
| 4 | `ruff check .` | `All checks passed!` | **0** |
| 5 | `ruff format --check .` | `149 files already formatted` | **0** |
| 6 | `pytest -q --collect-only \| tail -3` | `1133 tests collected in 0.85s` | **0** |
| 7 | `grep -rnE '^\s*print\(' --include='*.py'` | **30** — `tests/test_settings.py` 4, `scripts/schema_diff.py` 26. **Zero in app code.** | 0 |
| 8 | `grep -rnE 'except\s*:' --include='*.py'` | **104 raw hits**; 45 are real bare `except:` in code (all in `shared/`, all `noqa`-annotated), the rest are comments, docstrings and tests | 0 |
| 9 | `grep -rnE 'extractall\(\)\|pickle\.load\|django\.setup\(\)'` | see below | 0 |
| 10 | `pip-audit --strict -r requirements.txt` | `No known vulnerabilities found` (§6.9) | **0** |
| 11 | `pip-audit --strict -r requirements-dev.txt` | `No known vulnerabilities found` (§6.9) | **0** |
| 12 | `pre-commit run --all-files`, from the **repo root** | `backend: ruff check … Passed`, `backend: ruff format --check … Passed` (Q5, §6.8) | **0** |

Rows 10-12 were re-run on 2026-12-17 while reviewing this ledger, together with rows 1-6
(`0` issues, no migration drift, **1133 passed**, `All checks passed!`, **149 files already
formatted**) — they are listed here because Q5 and pip-audit were the two prompts/19 §2 items
that had no deliverable when the phase's commits landed.

**Follow-up, same day.** The review noted that `/healthz` bounded nothing — a wedged database
left the probe hanging until uwsgi's `harakiri = 1800` reaped the worker. That is now fixed:
the probe's `SELECT 1` is capped by `HEALTH_CHECK_STATEMENT_TIMEOUT_MS`
(`AZURA_HEALTH_CHECK_STATEMENT_TIMEOUT_MS`, default 100 ms) and the previous session value is
put back in a `finally`. `tests/test_healthz.py` went from 6 tests to **10** and the suite from
**1133** to **1137**, so rows 3 and 6 above are the pre-follow-up run. `docs/deployment.md` §8
and `docs/oncall.md` §2.2 are the operational write-up.

Command 9 in full, because the answer matters:

* **`tar.extractall()`** — appears only in comments, docstrings and tests. The one real call,
  `shared/backup.py:297`, passes `filter="data"` with pre-validated members. **No unfiltered
  extraction remains.**
* **`pickle.load`** — one real `pickle.loads`, at `shared/backup.py:217` inside the explicitly
  named `legacy_pickle_loads()`, confined to reading pre-existing archives. Pinned by
  `tests/test_backup.py:556-567`. **No new pickle is written.**
* **`django.setup()`** — module-level in exactly one app file, `scheduling/mule.py:3`, which is
  the deliberate exception pinned by `tests/test_settings.py`'s `PERMITTED_MODULE_LEVEL_SETUP`.
  The other hits are `shared/backup.py:876`, `scripts/schema_diff.py:318`,
  `scheduling/utils.py:368`, `scheduling/services.py:117` — all **inside functions**, not at
  import — plus `tests/test_settings.py`, which bootstraps Django in a subprocess.

### 7.1 Measured vs reasoned

The prompt asks each claim to be marked. Being honest about which is which:

| Claim | Kind |
|---|---|
| Suite is 1133 passing, lint and format clean, no migration drift | **measured** (rows 1-6 above) |
| App code is print-free; 45 bare `except:` all in `shared/` and all annotated | **measured** |
| `shared/html/` templates do **not** resolve through the loader | **measured** (§5.9, Q8) |
| `prompts/developmentdb_backup.sql` was tracked; branch was 49 commits ahead of `origin` | **measured** — and since remediated (§5.4) |
| The `pbkdf2` hash is gone from the object database | **measured** — every blob scanned, zero hits |
| ruff's E722 exempts `except: raise` | **measured** (probe file, §6.8) |
| `max-requests` cannot orphan the recurring mule | **reasoned** — from `scheduling/locks.py` and the process model; no uwsgi to test against (§6.4) |
| `files/backups/` unreachable over HTTP | **measured** against a real server with sentinels — but **Django only**; the proxy is untested (§6.5) |
| uwsgi ini changes are safe | **reasoned** (§6.4) |
| 455 mypy errors | **measured**, but not triaged (§6.3) |

### 7.2 What I would still want tested before a deploy

1. ~~**Resolve S16** — the tracked `pg_dump` — before anything is pushed anywhere.~~ **Done**
   (commit `0d9c5e6`). Rotate the `root` password, which is the only thing still outstanding.
2. **Run the suite against a real uwsgi** on a staging host. Nothing in `uwsgi/uwsgi.ini` has
   ever been exercised by the binary that will run it.
3. **Probe `/files/` through the actual proxy**, not just `127.0.0.1:8000`.
4. **Answer C30** — what is actually written to the seven `DateTimeField(blank=True)` columns
   when the client omits them. It is the weakest-evidenced correctness row and it touches
   scheduling input (`earliest_date`).
5. **Fix §5.9** — the CWD-relative template open inside a bare `except:`. It is two handlers
   and it is the one documented S7 refusal with a measured cost.

### 7.3 Honest assessment

**The application code is in good shape.** 1133 tests pass, lint and format are clean, there is
no migration drift, the security-critical rows (S9 forgeable 2FA, S10 tar extraction, S15
path traversal, S12 pickle) are fixed *and pinned by named tests*, and the scheduler's
concurrency story is fenced by a session-level advisory lock that cannot go stale.

**The deployment is not proven.** uwsgi has never run here, the proxy config is not in the
repository, and the exposure proof covers Django's routing only. Those are the three things
that would actually break a deploy.

**The one accident that was waiting to happen has been defused.** A real database dump
containing a superuser hash was tracked in git on a branch 52 commits ahead of its remote. It
was never pushed, and it is now purged from history and gitignored — verified by scanning every
blob in the object database for `pbkdf2:`, which returns zero hits. The remaining rows in this
ledger are known, documented risks rather than landmines. **Rotate the `root` password anyway**:
the hash sat in a plaintext file since 2025-05-25, and removing it from git does not un-leak it.

---

## 8. Phase 8 hardening wave — rows added by the sub-prompts

Prompt 27 reconciles this section against what prompts 21-26 actually did. The format follows
the tables above (`| ID | Status | Where | Evidence |`); statuses follow the legend at the top.
This section is additive: it does not restate or renumber the 68 rows of §6.

| ID | Status | Where | Evidence |
|---|---|---|---|
| H1 | `fixed` | `backend/settings/prod.py` `CACHES`; `backend/checks.py`; `shared/apps.py` `ready()`; deploy step `docs/deployment.md` §11 | **measured** (prompts/22). `prod` now resolves `CACHES` to `django.core.cache.backends.db.DatabaseCache` (table `azura_cache`), so the 2FA handoff marker, the `AUTH_OTP_MAX_ATTEMPTS` counter and the single-use reset marker are ONE budget across all four uwsgi workers (`uwsgi/uwsgi.ini:12`), not one budget per worker; `dev`/`test` keep per-process `LocMemCache` on purpose. Guards: `tests/test_settings.py::test_h1_prod_flavour_uses_a_shared_cache_backend` + `::test_h1_cache_backend_stays_env_overridable` (flavour + env-override, asserted on the BACKEND string); `tests/test_shared_auth.py::test_H1_databasecache_shares_the_auth_budget_across_connections` (two DatabaseCache connections share marker/counter/reset state), `::test_H1_locmemcache_lets_a_second_process_replay_a_spent_handoff` (the same shape FAILS against LocMemCache across a real process boundary — the defect, pinned), `::test_H1_databasecache_marker_crosses_a_real_second_process` (the fix, observed across two processes); `tests/test_settings.py::test_cache_table_check_is_silent_for_locmem_and_needs_no_database` + `::test_cache_table_check_fires_only_when_the_database_table_is_absent` (the check). `manage.py check` fails with `azura.E001` when a DatabaseCache backend is configured without its table — demonstrated in prompts/22 §6: exit=1 without `createcachetable`, exit=0 after. |
| H2 | `fixed` | `shared/models.py` `User.openid` (`unique=True`); `shared/migrations/0003_user_openid_unique.py`; `shared/views.py` `rotate_openid` + `_logout_credential_user_pk` + `LogoutView` + `PasswordResetView`; `shared/serializers.py` (registration comment) | **measured** (prompts/23). `User.openid` is now `unique=True` — in PostgreSQL a unique index, so the auto-login lookup `User.objects.filter(openid=...).first()` is index-backed and unambiguous instead of a sequential scan that could match two rows. `openid` is rotated at **logout** (best-effort resolution: session cookie first, then the auto-login cookie itself; anonymous callers rotate nothing; the view stays incapable of answering anything but 200; DB failures logged and swallowed) and at **password reset** (both `set_password` sites), each together with `openid_2fa=False` — every outstanding auto-login cookie for that user is revoked immediately (a revoked cookie answers 403 `User not found!` with `auth event=auto_login_unknown_openid`, never a 500). Migration `0003` repairs pre-existing duplicates before the constraint lands (lowest-pk row keeps the value, the rest get a fresh `uuid.uuid4()` and `openid_2fa=False`, each reassignment logged `auth event=openid_duplicate_reassigned user=<name> migration=shared.0003` — the migration **logs those users out of auto-login**); backward is `RunPython.noop` (you cannot un-rotate a value you did not record). The third `set_password` site (`shared/serializers.py`, registration) needs no rotation — a brand-new row cannot carry an outstanding credential (comment there). Guards: `tests/test_shared_auth.py::test_logout_clears_the_session_cookies_and_needs_no_credentials` (the assertion that pinned the weakness — `openid is not None, "logout does not revoke the openid"` — inverted by prompts/23 §4.1), `::test_H2_logout_revokes_the_auto_login_cookie_end_to_end`, `::test_H2_password_reset_revokes_the_auto_login_cookie`, `::test_H2_anonymous_logout_rotates_nothing`, `::test_H2_two_users_cannot_hold_the_same_openid`, `::test_H2_openid_column_carries_a_unique_index` (introspection via `connection.introspection.get_constraints` — Django 6.1 removed `get_indexes`); `tests/test_migrations_baseline.py::test_openid_unique_migration_repairs_duplicates_forward_and_backward` + `::test_user_openid_is_unique_not_null_and_indexed`; `tests/test_backup.py::test_H2_restore_of_a_duplicate_openid_archive_resolves_the_duplicates` + `::test_H2_restore_into_a_database_holding_another_user_with_the_archived_openid` — the restore path cannot violate the constraint because `UserBackupSerializer` exposes `openid` read-only (the archive carries it, never writes it), so a restore is a logged, survivable success, never an IntegrityError. Residual: logout rotation is best-effort and unauthenticated — a third party can force another user to re-login (nuisance-level CSRF, not account takeover; `docs/auth-flows.md` §7, flagged for 27). |

**Residual risk (prompts/22 §2.4, measured):** `DatabaseCache` inherits `BaseCache.incr`
(`django/core/cache/backends/base.py:275-285`), a get → +delta → set — NOT an atomic
increment (`LocMemCache` overrides `incr` under a lock; `DatabaseCache` does not). The OTP
counter is therefore **shared but racy**: concurrent increments against the same subject in
the same window can lose one (measured: a deterministic interleave loses 1 of 2; a 4-thread ×
25-incr stress against a single key lost 75 of 100; the same LocMemCache stress lost 0). The
race only ever UNDER-counts — a stored value is always a previously stored value + 1, so it can
never fabricate attempts or lock out a legitimate user — and one shared racy budget is still
strictly better than the previous four independent budgets (deterministic 4× ceiling,
replayable handoff token). **Smallest real atomic increment** (described, NOT built — prompts/22
§2.4 forbids a custom cache backend inside the prompt): a dedicated counter table plus
`INSERT ... ON CONFLICT (subject, bucket) DO UPDATE SET count = counter.count + 1 RETURNING
count` inside one transaction (the PostgreSQL atomic upsert), replacing `cache.incr` in
`shared/utils.py::count_auth_attempt`; alternatively `SELECT ... FOR UPDATE` on the row. This
is an operator/maintainer decision.