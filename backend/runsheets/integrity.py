"""Prompt 13 §2 (Phase 5c): the ordinal invariant of a runsheet, and the one place that
maintains it.

`Step.previous_id` is the step's position in its sheet: `get-runsheet-data` answers
`order_by('previous_id')`, the scheduler walks steps in that order, and every sheet
writer (add-step, delete-step, move-step) renumbers the sheet afterwards. Two rules make
that a contract instead of a convention:

* a sheet holds exactly the ordinals ``0..n-1``, once each - no NULL, no duplicate, no
  gap;
* every writer holds the **header row lock** (`lock_header`) for the whole
  read-compute-write, so two sessions can never number the same sheet from one stale
  snapshot.

Commit E (prompt 13 §4/§5) extended the same order - **header first, then step** - to
the writers that do not renumber: `edit-step`, `startstop-step` and `delete-group`
take this lock before their step-row locks, while the note routes and
`cancelstart-step` lock step rows only and never ask for a header lock, so they cannot
join a cycle.

Why a row lock and not an advisory lock: `resources` (prompt 10 §3) needed
`pg_advisory_xact_lock` because an ordering *group* there is a filter, not a row -
there was nothing to lock, and row locks alone let two sessions answer the same
position (the phantom documented in `tests/test_resources_crud.py`: a row committed
while a locking SELECT waits is outside that statement's snapshot). A runsheet has a
row every writer already touches, so the header row *is* the serialisation point: held
from the first locking statement to the commit, under PostgreSQL's default READ
COMMITTED the waiting session re-reads and sees what was committed.

`renumber_sheet` writes **only the rows whose ordinal actually changed**, in two
batched UPDATEs (park the changed rows above the sheet's range, then write the finals -
see `_write_new_ordinals` for why PostgreSQL forces the two phases), which is what
keeps the delete/move query-cost pins in `tests/test_runsheets_contract.py` constant
however big the sheet.

`renumber_broken_sheets` is the repair half, run by migration `0003_integrity_repairs`
before `0004_integrity_constraints` builds the uniqueness constraint: a constraint
cannot be created on data that already violates it. It touches only sheets whose
ordinals are not `0..n-1`; a healthy sheet costs one aggregate query and zero writes.
NULL-ordinal rows (creatable through the racy add-step before this prompt) are placed
last, in `id` order - the point is to restore contiguity, not to recover an intent the
row never recorded.

Two couplings this file does **not** fix, reported instead (C16 precedent):

* backup restore (`shared/backup.py::_restore_domain`) writes `previous_id` verbatim
  from the archive, so restoring a pre-D archive whose steps carry duplicate or NULL
  ordinals now fails loudly (IntegrityError, restore aborted and rolled back) instead
  of writing the corruption back;
* the invariant says nothing about *which* recipe a step points at or whether its
  `selection_method`/`batch_size` are valid - that is §3 (commit F).

All counts and repairs go through the `azura.runsheets` logger (the `azura` entry in
`backend/settings/base.py` LOGGING), the same channel `resources/integrity.py` uses.
"""

import logging

from django.db.models import Count, F, Max, Min

from runsheets.models import Header, Step

logger = logging.getLogger("azura.runsheets")


def lock_header(header):
    """Re-read `header` under a row lock and return the locked instance.

    The lock is held until the enclosing `transaction.atomic()` commits, so every
    runsheets writer that computes ordinals must call this *first* - before any read
    of the sheet's steps. Outside a transaction PostgreSQL cannot hold the lock, and
    Django raises `TransactionManagementError` instead of pretending.
    """
    return Header.objects.select_for_update().get(id=header.id)


def sheet_ordinals(header_id):
    """The sheet's ordinals in step order - for diagnostics and tests."""
    return list(Step.objects.filter(header_id=header_id)
                .order_by("previous_id", "id")
                .values_list("previous_id", flat=True))


def _write_new_ordinals(changed, steps):
    """Write final ordinals for `(step, index)` pairs in **two** batched UPDATEs.

    PostgreSQL checks a unique index row by row *inside* a single UPDATE statement, so
    a permutation written in one statement can violate it mid-statement: a row taking
    an ordinal another changed row still holds, before that row's turn comes up (the
    move-step and delete-step contract tests caught exactly this against
    `unique_step_ordinal_per_sheet`). The safe shape is park-then-place:

    * phase one moves every changed row to `base + index`, where `base` is one above
      the **highest ordinal the sheet currently holds** (changed or not): the temporary
      values are then disjoint from every ordinal any row can still hold, and unique
      per row;
    * phase two writes the finals `index`. Each final belongs to exactly one row, and
      every other row that held that ordinal was parked in phase one, so no row of the
      statement can meet a live duplicate.

    The park range must stay inside the column: `base + len(steps) - 1 > 32767` (the
    `PositiveSmallIntegerField` ceiling) is unreachable for any sheet this app builds
    (add-step caps at 128 rows) and raises instead of dying with a database error.
    Returns how many rows were written; an empty `changed` list is zero writes.
    """
    if not changed:
        return 0
    highest = max((step.previous_id for step in steps if step.previous_id is not None),
                  default=-1)
    base = highest + 1
    if base + len(steps) - 1 > 32767:
        raise ValueError(f"cannot park ordinals for renumbering: the sheet already holds "
                         f"ordinals up to {highest}, past the PositiveSmallIntegerField "
                         "range this column allows")
    for step, index in changed:
        step.previous_id = base + index
    Step.objects.bulk_update([step for step, _ in changed], ["previous_id"])
    for step, index in changed:
        step.previous_id = index
    Step.objects.bulk_update([step for step, _ in changed], ["previous_id"])
    return len(changed)


def renumber_sheet(header_id, *, order=None):
    """Renumber one sheet's steps to 0..n-1; return how many rows were written.

    The caller must hold the header row lock (`lock_header`) inside an atomic block.
    Step rows are locked with `select_for_update()` in a stable (previous_id, id)
    order, so two writers on the same sheet can never deadlock on the row locks.

    `order` is the step-id sequence the sheet should end up in (move-step's permuted
    list); it must cover every step of the sheet. Without it the current order is
    kept and only rows whose ordinal is wrong are written - a healthy sheet therefore
    costs one locking SELECT and zero writes.
    """
    steps = list(Step.objects.select_for_update()
                 .filter(header_id=header_id)
                 .order_by("previous_id", "id"))
    if order is not None:
        by_id = {step.id: step for step in steps}
        try:
            steps = [by_id[step_id] for step_id in order]
        except KeyError as error:
            raise ValueError(f"order does not cover the sheet's steps: {error}") from error
    changed = [(step, index) for index, step in enumerate(steps)
               if step.previous_id != index]
    written = _write_new_ordinals(changed, steps)
    logger.debug("runsheets: renumbered sheet %s, %d of %d rows written",
                 header_id, written, len(steps))
    return written


def renumber_broken_sheets():
    """Repair pass for migration `0003_integrity_repairs`; returns a report dict.

    Finds every sheet whose ordinals are not exactly `0..n-1` - a NULL row, a
    duplicate or a gap - and renumbers it, NULL rows last (by `id`). Healthy sheets
    are neither written nor logged, and a sheet with no steps is not checked at all
    (there is nothing to renumber). Each repaired sheet is logged at WARNING with its
    old ordinals, so a deployment can tell what the migration touched.
    """
    summary = Step.objects.values("header_id").annotate(
        rows=Count("id"),
        ordinals=Count("previous_id", distinct=True),
        lowest=Min("previous_id"),
        highest=Max("previous_id"),
    )
    report = {"sheets_checked": 0, "sheets_broken": 0, "null_rows": 0, "rows_rewritten": 0}
    for row in summary:
        report["sheets_checked"] += 1
        # n distinct non-NULL ordinals spanning 0..n-1 is exactly the invariant
        # (SQL aggregates skip NULLs, so a NULL row makes `ordinals < rows`).
        if (row["ordinals"] == row["rows"] and row["lowest"] == 0
                and row["highest"] == row["rows"] - 1):
            continue
        report["sheets_broken"] += 1
        header_id = row["header_id"]
        steps = list(Step.objects.filter(header_id=header_id)
                     .order_by(F("previous_id").asc(nulls_last=True), "id"))
        nulls = sum(1 for step in steps if step.previous_id is None)
        report["null_rows"] += nulls
        before = [step.previous_id for step in steps]
        changed = [(step, index) for index, step in enumerate(steps)
                   if step.previous_id != index]
        report["rows_rewritten"] += _write_new_ordinals(changed, steps)
        logger.warning("runsheets: sheet %s held ordinals %r, not 0..%d; renumbered "
                       "(%d NULL row(s) placed last, %d row(s) rewritten)",
                       header_id, before, len(steps) - 1, nulls, len(changed))
    if report["sheets_broken"]:
        logger.warning("runsheets: integrity repair renumbered %d of %d checked sheets, "
                       "%d row(s) rewritten, %d NULL ordinal(s) found",
                       report["sheets_broken"], report["sheets_checked"],
                       report["rows_rewritten"], report["null_rows"])
    return report