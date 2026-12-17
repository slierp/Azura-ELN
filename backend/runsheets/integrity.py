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

Commit F (prompt 13 §3) added this file's second pair: `normalise_step_batch_size`
repairs the 0 batch sizes that predate the model's `MinValueValidator(1)` (the runsheets
half of defect C9/F7 - `0` gives the scheduler `inf`, which its `fillna(0)` does not
catch), and `report_step_values` measures - without rewriting - what the new write
checks refuse and the two populations they cannot reach: NULL batch sizes (the schema's
"no batching" marker) and the `*_needed`-without-capability pairs that commit G's write
guard now refuses at the door (`edit-step` will not store a `*_needed` flag whose
capability twin is off), so those counts measure the rows written before that guard.
Both are called by migration `0006_step_integrity_repairs`.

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
* the invariant says nothing about *which* recipe a step points at - §3 (commit F)
  put the write validations for `selection_method`, `batch_size` and the recipe's
  category in `views/steps.py` and on the model, and its migration half (the repair
  of existing 0 batch sizes and the standing report of the rows the checks cannot
  reach) in the two functions at the bottom of this file.

All counts and repairs go through the `azura.runsheets` logger (the `azura` entry in
`backend/settings/base.py` LOGGING), the same channel `resources/integrity.py` uses.
"""

import logging

from django.db import connection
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


# --------------------------------------------------------------------------------------
# Write-validation data (prompt 13 §3, commit F): the repair and the standing report,
# called by migration `0006_step_integrity_repairs` and exercised directly by
# `tests/test_runsheets_steps.py` - the same split `resources/integrity.py` makes
# between its ordering machinery and its data repairs.
# --------------------------------------------------------------------------------------


def normalise_step_batch_size():
    """`batch_size < 1` -> 1: the runsheets half of defect C9/F7.

    Mirrors `resources/integrity.py::normalise_recipe_batch_size` one app over: the
    scheduler computes `amount / batch_size`, and a 0 yields `inf`, not `NaN`, so the
    `fillna(0)` guard never fires and the step's duration is nonsense.
    `MinValueValidator(1)` on `Step.batch_size` stops new rows through the serializer;
    this repairs the old ones - rows written before prompt 10 validated the recipe
    side, whose batch size `add-step` copies verbatim - and reports how many it had
    to. NULL is *not* repaired: it is the schema's "no batching" marker (`None` ->
    NaN -> the fillna(0) guard catches it), and `report_step_values` counts it
    instead. Returns the number of rows repaired; idempotent, so a second run is a
    no-op.
    """
    found = Step.objects.filter(batch_size__lt=1).count()
    if found:
        Step.objects.filter(batch_size__lt=1).update(batch_size=1)
        logger.warning("integrity event=batch_size_normalised rows=%s detail=zero_set_to_one",
                       found)
    return found


def report_step_values():
    """Report - without rewriting - what §3's write checks now refuse, plus the two
    populations they cannot reach.

    Every count below is **zero** in the deployed dev dump (measured in
    `prompts/developmentdb_backup.sql`: 9 step rows, batch_size 0 in 0 rows and NULL
    in 0 rows, no selection_method above 5, all four `*_needed`-without-capability
    pairs empty), so this is a standing instrument rather than a cleanup: a
    deployment that runs the migration says what its data holds.

    * the four `*_needed & !capability` counts - the scheduler collapses these
      silently (`scheduling/utils.py` builds the resource frame from the capability
      column). Commit F measured this gap while a frozen pin still required
      `edit-step` to store the pair; commit G's write guard (`views/steps.py`,
      `NEEDED_CAPABILITY_PAIRS`) now refuses it, so these counts measure the rows
      written before that guard (zero in the deployed dev dump);
    * `chain_needed` - the population the `strict_prioritization` mismatch affects:
      `scheduling/utils_mixin.py` disables chaining entirely unless the scheduling
      *run* has `strict_prioritization` on, which no migration can know, so the
      count of steps that would silently get nothing from a non-strict run is
      reported here;
    * `selection_method_over_5` - the fall-through-to-all-groups value (F9);
    * `batch_size_null` - the "no batching" marker, reported not repaired;
    * `recipe_category_mismatch` - steps whose `(process_category, process_recipe)`
      name pair no longer exists in `resources` (a renamed or deleted recipe or
      category): rows the scheduler's category tree can never resolve to a qualified
      recipe.
    """
    with connection.cursor() as cursor:
        cursor.execute("""
            select count(*) filter (where batch_size is null)         as batch_size_null,
                   count(*) filter (where tool_needed and not tool)   as tool_needed_without_tool,
                   count(*) filter (where operator_needed
                                      and not operator)               as operator_needed_without_operator,
                   count(*) filter (where dependency_needed
                                      and not dependency)             as dependency_needed_without_dependency,
                   count(*) filter (where chain_needed and not chain) as chain_needed_without_chain,
                   count(*) filter (where chain_needed)               as chain_needed,
                   count(*) filter (where selection_method > 5)       as selection_method_over_5
            from runsheets_step
        """)
        (batch_size_null, tool_without_tool, operator_without_operator,
         dependency_without_dependency, chain_without_chain, chain_needed,
         selection_over_5) = cursor.fetchone()

        cursor.execute("""
            select count(*)
            from runsheets_step s
            where not exists (select 1
                              from resources_processrecipe r
                              join resources_processcategory c on c.id = r.category_id_id
                              where r.name = s.process_recipe
                                and c.name = s.process_category)
        """)
        recipe_category_mismatch = cursor.fetchone()[0]

    report = {"batch_size_null": batch_size_null,
              "tool_needed_without_tool": tool_without_tool,
              "operator_needed_without_operator": operator_without_operator,
              "dependency_needed_without_dependency": dependency_without_dependency,
              "chain_needed_without_chain": chain_without_chain,
              "chain_needed": chain_needed,
              "selection_method_over_5": selection_over_5,
              "recipe_category_mismatch": recipe_category_mismatch}
    actionable = any(report[key] for key in ("tool_needed_without_tool",
                                             "operator_needed_without_operator",
                                             "dependency_needed_without_dependency",
                                             "chain_needed_without_chain",
                                             "selection_method_over_5",
                                             "recipe_category_mismatch"))
    if actionable:
        logger.warning("integrity event=step_values_out_of_domain %s", report)
    if batch_size_null:
        logger.info("integrity event=batch_size_null rows=%s "
                    "detail=null_is_the_no_batching_marker", batch_size_null)
    return report
