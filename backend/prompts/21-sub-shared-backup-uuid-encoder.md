# 21 — Phase 8a: the internal-backup 500 (`F14`) — encoder, ordering, atomicity

You are working on the Azura-ELN Django backend at `/home/ronald/git/Azura-ELN/backend`
(`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2
for the environment facts. This is prompt `21` of the Phase 8 wave (`20-phase-8-hardening.md`);
read §0 (ground rules), §4 (verification matrix) and §5 (out of scope) of that file first —
**read it, do not implement it**.

**Preflight.** On a clean checkout of this phase the following must hold; if it does not, stop
and tell me rather than working around it:

    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q --collect-only 2>/dev/null | tail -1   # 1137 tests collected
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"                     # exit=0

## 0. Ground rules

- bash on Linux; append `; echo "exit=$?"` where an exit code matters and read it back.
- The `.venv` is already active — never `source .venv/bin/activate`.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first.
- **Ask me before:** `git push`/`reset`/`clean`; a non-scratch DB; `rm -rf` outside `.tmp`; a new
  runtime dependency; changing any URL path, verb, or response field.
- **The HTTP contract is frozen.** All 24 backup routes keep path, verb and response shape. You
  are changing what happens *behind* three of them, not what they look like from outside — except
  that three routes stop returning 500. That is the point of the prompt, and it is a fix, so it is
  allowed and must be documented.
- Read before you write.

## 1. The defect — reproduce it before you touch anything

`create-runsheets-internal-backup` (and its `profiles` / `resources` siblings) answer **Django's
HTML 500** on any database that contains a `Group` or `Step` row. This is not hypothetical: the
repo has a test that **asserts the crash**, because a fix was deliberately deferred.

Chain of causation, all measured:

- `shared/backup.py:520-535` `BackupService.create_internal()` dumps each domain:
  `domain.serializer(domain.model.objects.order_by("id"), many=True).data` → `write_payload()`.
- `shared/backup.py:199-207`:

    ```python
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    ```

- `runsheets/services.py:49-60` registers the `groups` and `steps` domains with
  `GroupBackupSerializer` / `StepBackupSerializer` (`fields = "__all__"`). Those models have **int**
  primary keys but a **UUID** `header_id` foreign key, so DRF's `PrimaryKeyRelatedField` hands the
  raw `uuid.UUID` object to `serializer.data`.
- The stdlib encoder refuses it: `TypeError: Object of type UUID is not JSON serializable`.
- Pickle, which this replaced (prompt 06 §1.2), never noticed. No test ever round-tripped a domain
  with a UUID foreign key.

Reproduce it first, and keep the output for your report:

    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q tests/test_runsheets_contract.py::test_internal_backup_crashes_as_soon_as_a_group_or_step_row_exists; echo "exit=$?"

That test **passes today** — it pins the 500. Read it (`tests/test_runsheets_contract.py:1935-1954`)
and note that it also asserts `BackupInternal.objects.filter(pk=1).exists()`: the `headers` domain
was already written and archived before the `groups` domain choked. That is the second half of the
bug, and §3 fixes both halves.

## 2. Task 1 — the encoder

Add an encoder fallback to `write_payload()` so `serializer.data` serialises as it is:

    json.dump(data, handle, default=str)

Justify it in the docstring in one paragraph, because a reviewer will ask: `serializer.data` is
documented as JSON-primitive *except* for relational fields, where DRF deliberately returns the
model key object; `str(UUID)` produces the canonical hyphenated form, and every consumer of the
payload is a DRF `Serializer` (`shared/backup.py::_check_integrity`, `::_restore_domain`) or
`domain.pk_type(...)` (`runsheets/services.py:55` sets `pk_type=int` for the int-pk domains), all
of which parse that text back.

**Do not** "fix" this by changing the backup serializers to emit strings: `fields = "__all__"` is
what makes the archive complete, and `_restore_domain()` reads `item["id"]` and `item["parent_id"]`
by name (`shared/backup.py:645-697`). A serializer change is a wider blast radius for no gain.

**Do not** change `read_payload()` (`shared/backup.py:216-235`) or the format sniffing. Nothing
about the on-disk format changes: it was always intended to be JSON, and this makes it JSON.

Then prove the round trip in the strictest sense you can: for a domain with a UUID FK, dump → read
→ feed to the same serializer → assert valid, and assert the FK value survives as the *same* UUID
object. A `str` in the payload must become a `UUID` on the way back in, not stay a string.
## 3. Task 2 — ordering and atomicity (do not skip this)

Fixing the encoder removes *this* cause of failure, not the class of failure. Disk full, storage
permission error, serializer rejection — any of them can hit domain *k* of *n* after domains
`1..k-1` have already been replaced. Look at the current shape of `shared/backup.py:520-535`
(`create_internal`): for each domain it dumps, then calls `_replace_archive()`, which (correctly,
per prompt 06 §3.1) writes the new archive and only then discards the previous one
(`shared/backup.py:483-517`). So a failure halfway leaves:

- `headers` = the **new** archive, its predecessor **deleted**;
- `groups`, `steps` = the **old** archives;
- the `BackupInternal` row's `last_update` advanced by the first domain's save.

That is a set of archives that describes no point in time, and the row claims it does. A later
`create-*-external-backup` (`shared/backup.py:537-565`) encrypts exactly that mismatched set, and a
restore of it (`::_read_payloads`, `:728-760`) will happily write it back.

Two changes, both small:

1. **Dump every domain into the temp directory first, then replace the archives.** Serialisation is
   the part that can raise for *data* reasons; doing all of it before touching storage means a
   data-shaped failure costs nothing. `tempfile.TemporaryDirectory` is already the workdir
   (`shared/backup.py:522-525`), so this is a loop split, not new machinery.
2. **Wrap the archive-replacement phase in one `transaction.atomic()`**, keeping the existing
   per-file `atomic()` inside `_replace_archive()` (`shared/backup.py:511`). Storage writes are not
   transactional and you cannot roll a file back — say that in the docstring — but the invariant you
   *can* hold is: **the `BackupInternal` row never advances to describe a partially replaced set**.
   If phase 2 fails, the row keeps its old `last_update`, and the failure is logged with
   `logger.warning("backup scope=%s event=…", …)` in the style already used in that file.

Keep `advisory_job_slot(self.scope)` where it is (`shared/backup.py:523`): it is what stops two
admins interleaving, and it must still wrap the whole operation, not just part of it.

State explicitly in your report what a mid-phase failure leaves behind **after** your change, and
why that is survivable — or ask me if you think it is not.

## 4. Task 3 — tests

In `tests/test_backup.py` (the machinery) and `tests/test_runsheets_contract.py` (the route):

1. **Invert the pinned crash test.** `test_internal_backup_crashes_as_soon_as_a_group_or_step_row_exists`
   (`tests/test_runsheets_contract.py:1935`) must become a passing test of the fixed behaviour: same
   fixture (one header, one group, one step), assert `(200, JSON)` and that the stored `groups`
   payload round-trips through `GroupBackupSerializer`. Rename it — the old name now lies. Keep a
   comment recording what used to happen and why.
2. **A non-empty `resources` domain test.** The `resources` scope has the same shape
   (`resources/services.py:57-80`) and no coverage of a non-empty domain with a UUID FK. Prove it
   works there too, not just in `runsheets`.
3. **A round-trip test**: create internal → create external → download → upload → restore, on a
   `runsheets` database containing a header, a group and a step; assert the group and step exist
   afterwards with their original primary keys and their `header_id` intact. Read what
   `tests/test_backup.py` already covers first — extend, do not duplicate.
4. **A failure-injection test for §3**: make the archive write raise on the **second** domain, and
   assert (a) the first domain's stored archive is **unchanged**, (b) `last_update` is **unchanged**,
   (c) the response is an error, not a success. This test must fail against today's code — run it
   before implementing §3 and paste that failure.
5. **A payload-is-JSON test**: open the stored archive and `json.loads()` it.
   `tests/test_runsheets_contract.py:1925-1931` already does this for an empty domain; do it for a
   populated one.
## 5. Task 4 — documentation (same commit)

- `docs/api/runsheets.md`: the F14 row (around `:372`, in the known-defects table) and the test-map
  row (around `:450`, which currently reads "**F14 crash**") must be corrected to the fixed
  behaviour. Then `grep -rn 'F14' docs/` and fix every hit.
- `tests/test_runsheets_contract.py:49-55` carries a module-docstring bullet describing the crash as
  a known defect. Correct it — a docstring that pins a bug you have fixed is a trap for the next
  reader.
- Check `docs/api/shared.md` and `docs/api/resources.md` for the same claim and fix them.
- `docs/backup-subsystem.md` (and `docs/backup-duplication.md` if it repeats it): state the payload
  format guarantee — *an archive is a JSON array of serializer output; UUID keys are written as their
  canonical hyphenated string and parsed back by the same serializers* — and the new ordering rule,
  so nobody undoes it.

## 6. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && mkdir -p .tmp && .venv/bin/python -m pytest -q tests/test_backup.py tests/test_runsheets_contract.py > .tmp/bu.log 2>&1; echo "exit=$?"; tail -3 .tmp/bu.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q > .tmp/all.log 2>&1; echo "exit=$?"; tail -3 .tmp/all.log
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m ruff format --check . ; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rn 'F14' docs/ ; echo "exit=$?"

No test may be deleted. Test count must rise by exactly the number of tests you added — state both
numbers.

## 7. Report format

1. The §1 reproduction, captured before any edit.
2. The §4.4 failure-injection test **failing against today's code**, then passing.
3. The final `write_payload()` and `create_internal()` bodies, verbatim.
4. Which of the 24 backup routes can still return 500, and under what condition. If you believe
   none, prove it; if some remain, that is a finding for `27`, not something to fix here.
5. Exact before/after pytest counts.
6. Every doc file touched and the sentence changed in each.
7. `git diff --stat`.

## Session log

### Prompt 21 — shared backup UUID encoder (F14) — done

**Defect.** `create-runsheets-internal-backup` returned HTML 500 whenever any `Group`/`Step` row
existed: `shared/backup.py::write_payload` called `json.dump(data, handle)` with no `default=`, and
DRF's `PrimaryKeyRelatedField` hands back the model key object — so `Group.header_id` (a raw
`uuid.UUID`) reached the encoder and raised `TypeError: Object of type UUID is not JSON
serializable`. `resources` carried the same latent defect through `ProcessRecipe.category_id`.

**Fix (code only, no migrations).**
- §2: `write_payload()` now runs `json.dump(data, handle, default=str)`. `str(UUID)` writes the
  canonical hyphenated form; `_check_integrity`/`_restore_domain` re-resolve it through the same
  DRF serializer and `domain.pk_type(...)` re-casts the integer pks. Serializers untouched
  (`fields = "__all__"`).
- §3: `create_internal()` split into Phase 1 (serialise every domain into the temp dir) and
  Phase 2 (replace the archives inside one `transaction.atomic()`), with `logger.warning` + re-raise
  on Phase-2 failure so a partially replaced set never advances the `BackupInternal` row.
  `advisory_job_slot` still wraps everything.

**§4.4 failure injection — captured failing, then passing.** With `create_internal` temporarily
reverted to the old per-domain order, a second-domain archive-write failure left the *first* archive
already replaced and the test failed at `row.headers.name == headers_name` — a genuine §3 breach,
logged in `.tmp/p21_s44_before.log`. (The first injection attempt failed for the wrong reason: each
app has its **own** `BackupInternal` model, not `shared.models.BackupInternal`.) After the two-phase
fix the injected second-domain failure leaves the first archive, `last_update` and the error response
untouched.

**Tests: 1137 → 1142 (+5).** Four in `tests/test_backup.py` (UUID round-trip through
`GroupBackupSerializer`; non-empty `resources` domain is JSON; full internal→external→download→
upload→restore round-trip preserving pks and UUID FKs; second-domain failure injection) plus one new
§4.5 in `tests/test_runsheets_contract.py` (a populated domain writes JSON archives). The §4.1
contract test was inverted: `test_internal_backup_crashes_as_soon_as_a_group_or_step_row_exists` →
`test_internal_backup_succeeds_with_groups_and_steps` (asserts 200, canonical UUID text, serializer
re-resolution).

**Docs.** `docs/api/runsheets.md` F14 row + test-map row; `docs/backup-subsystem.md` (payload-format
guarantee paragraph + a third rule, "serialise everything before replacing anything"). Checked
`docs/api/shared.md`, `docs/api/resources.md` and `docs/backup-duplication.md` — none repeats the
F14 claim, so no change there.

**Gates.** Full suite **1142 passed** · `manage.py check` clean · `makemigrations --check` no changes
· `ruff check` + `ruff format --check` green.


