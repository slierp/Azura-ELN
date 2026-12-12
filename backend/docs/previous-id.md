# `previous_id` — the ordering model of the four `resources` tables (prompt 08 §3)

Measured on the current checkout, **before any behaviour change**: prompt 10 decides what to
do, this file only maps what exists. Re-verify the pinned facts with
`python -m pytest tests/test_resources_contract.py -q -k previous_id`.

**§1–§6 are that pre-fix measurement and are kept as written. §7 describes what the
checkout does now** — the invariant prompt 10 §3 installed, and how to re-verify it.

## 1. Where the column exists

| Model | Declaration | Null? | Unique/index? | Comment in the model |
|---|---|---|---|---|
| `SampleType` | `previous_id = models.PositiveSmallIntegerField(default=0)` (`resources/models.py:12`) | no | none | `# backup restores original pk` |
| `ProcessCategory` | same (`resources/models.py:17`) | no | none | `# backup restores original pk` |
| `ProcessRecipe` | same (`resources/models.py:31`) | no | none | `# backup DOES NOT restore original pk` |
| `Tool` | same (`resources/models.py:45`) | no | none | `# backup restores original pk` |
| `ToolQualification` | **no such column** | — | — | `# backup DOES NOT restore original pk` |

It is **not** Django's `order_with_respect_to` machinery (no `Meta.order_with_respect_to`
anywhere in the app), and there is no index on it; `PositiveSmallIntegerField` caps it at
32767. The column that *is* genuinely maintained lives in another app:
`runsheets.models.AbstractStep.previous_id` (`runsheets/models.py:51`,
`PositiveSmallIntegerField(blank=True, null=True)`).

## 2. Which endpoints read it

**None.** `grep -n previous_id resources/*.py` returns only `resources/models.py`: the word
never appears in `resources/views.py`, `resources/services.py` or `resources/serializers.py`.
Every list and edit response comes from a queryset ordered another way:

| Endpoint group | Ordering |
|---|---|
| `get/edit/create/delete-sampletype(s)` | `SampleType.objects.order_by('name')` (`views.py:46, 59, 88, 115`) |
| `get/edit/delete-processcategory(ies)` | `ProcessCategory.objects.order_by('name')` (`views.py:138, 185, 213, 251`) |
| `create/get/edit-processrecipe(s)` | `order_by('name')` (`views.py:303, 317, 337, 379`) |
| `get/create/edit/delete-tool(s)`, `-operator(s)` | `Tool.objects.filter(object_type=…).order_by('name')` (`views.py:449 … 621`) |
| `add/delete-qualification` | `ToolQualification.objects.all()` — **no ordering at all** (`views.py:659, 688`) |
| `get-active-resources` | `categories`/`recipes`/`tools`/`operators` by `name`, `qualifications` by **`id`** (`views.py:701, 709, 716, 723, 726`) |

The column is nevertheless **visible to clients**: all five serializers are `fields = '__all__'`
(or an explicit field list, for `ToolQualification`), so `previous_id` is part of every row
body — `docs/api/resources.md` §9 pins its position. A client that sorts on it sees `0` for
every row, i.e. whatever order the database happened to return.

## 3. Which endpoints write it — and the concurrency verdict

No endpoint writes it deliberately. But the same `fields = '__all__'` that exposes it makes it
**writable**: the `edit-*` routes build `Serializer(instance, data=<body>, partial=True)` and
`save()`, so a body carrying `previous_id` is persisted verbatim — measured by
`test_previous_id_is_exposed_but_never_maintained`: `edit-sampletypes` with
`{"id": …, "previous_id": 7}` returns `previous_id: 7`, and the column really changes.
`create-*` routes leave it at the model default `0`.

* **Atomicity: none.** `grep -c transaction.atomic resources/*.py` → 0 for every file.
  `edit-sampletypes` (`views.py:77-90`), `edit-processcategories`
  (`views.py:222-231`), `edit-processrecipes` (`views.py:370-381`), `edit-tools`
  (`views.py:495-507`) and `edit-operators` (`views.py:588-600`) loop `save()` per item, so
  an `APIException(str(serializer.errors))` raised at item *n* (e.g. `views.py:86`) leaves
  items 1..n-1 committed while the client receives a 500 that says nothing about which
  item survived. The same applies to any client-supplied `previous_id`.
* **Concurrent create of the same `name`:** `SampleType.name`, `ProcessCategory.name` and
  `Tool.name` are `unique=True` (`models.py:8, 18, 44`). The route validates first and
  inserts second, so two parallel requests both pass `serializer.is_valid()`; the loser's
  `serializer.save()` raises `IntegrityError` **outside** any `except:` in the view →
  Django's HTML **500** page, not the JSON envelope a sequential duplicate gets. Sequentially
  the duplicate answers 500 JSON `{"detail":"{'name': [ErrorDetail(string='sample type with
  this name already exists.'…"}"}` — pinned by
  `test_sample_type_writes_return_the_full_refreshed_list`.
  `ProcessRecipe.name` has **no** unique constraint (`models.py:32`), so a concurrent (or
  sequential) double create simply yields two indistinguishable recipes.
  `add-qualification` is the only route that guards a duplicate at all, and it does so with
  a read-then-write check (`views.py:641-644`) — racy for exactly the same reason.
* **Verdict:** nothing in this backend can leave `previous_id` duplicated or gapped *by
  accident*, because nothing ever sets it — every value is the default `0`, which is the
  degenerate case of "all duplicates, all gaps". It is a **client-owned passthrough** today,
  and no code path in this repository depends on its contiguity.

## 4. Deletes, renumbering, and what a gap does

`delete-sampletype` (`views.py:103-117`), `delete-processcategory` (`views.py:249-271`),
`delete-tool` (`views.py:519-530`), `delete-operator` (`views.py:612-623`) and
`delete-qualification` (`views.py:673-690`) remove rows and re-serialise the remainder;
**no surviving row's `previous_id` is touched**. Consequences:

* no renumbering, ever — gaps (and, while all values are 0, ties) are permanent;
* a client ordering by `previous_id` cannot detect a deletion at all, and cannot tell
  "row moved" from "row deleted";
* with every value tied at 0 the order such a client sees is PostgreSQL's arbitrary tuple
  order, which shifts under `UPDATE`/`VACUUM` — the only stable ordering today is `name`,
  which is what the API itself uses;
* a delete is far more destructive than the row it names: `parent_id` and `category_id`
  are `on_delete=CASCADE` (`models.py:16, 30, 56`), so one `delete-processcategory` removes
  the whole subtree with its recipes and qualifications
  (`test_deleting_a_category_cascades_through_the_tree`), and one `delete-tool` removes the
  qualifications pointing at it (`test_tool_writes_and_the_qualification_cascade`).

## 5. The contrast: `runsheets.Step.previous_id` is a real ordering column

The maintained analogue shows what prompt 10 would have to reproduce (`resources` has none of
it):

| Behaviour | Where |
|---|---|
| assigns a position from the request index | `runsheets/views.py:301` — `'previous_id': i, # need proper step order or everything gets mixed up` |
| appends as `max + 1`, first row gets 0 | `runsheets/views.py:766-771` — `previous_id = int(last_step.previous_id or 0) + 1` |
| **renumbers after a delete** ("previous_id needs to start at zero") | `runsheets/views.py:1116-1119` and `runsheets/views.py:1194-1196` — `for index, step in enumerate(steps): Step.objects.filter(id=step.id).update(previous_id=index)`, one UPDATE per row, **not** wrapped in `transaction.atomic()` |
| reads it back for ordering | `runsheets/views.py:828, 925, 958, 1123, 1200, 1231` (`order_by('previous_id')`) |
| treats 0 as "first step, no dependency" | `scheduling/utils.py:1355`, `:1429`, `:1455`; the planning query at `scheduling/utils.py:823` |

That is the pattern the four `resources` columns imitate — and a reason not to "just fix" them:
the two int-pk tables of this app (`ProcessRecipe`, `ToolQualification`) are exactly the ones
whose model comment says *"backup DOES NOT restore original pk"* (`models.py:29, 55`), and
`resources/services.py:40-49` resets their id sequences on restore
(`reset_sequences=(ProcessRecipe,)`, `reset_sequences=(ToolQualification,)`). A numeric column
is the only stable handle a client has on such rows across a restore, so `previous_id` is
plausibly meant as that handle — **this paragraph is an inference**: nothing in the backend
reads or writes it, so the intent cannot be established from code.

## 6. What prompt 10 must decide

1. Whether `previous_id` is a frozen response field (it is, per `docs/api/resources.md` §9)
   and therefore has to keep existing, or may be dropped with a data migration.
2. If it is to be maintained: which of the four tables actually needs an ordering —
   `SampleType`, `ProcessCategory` and `Tool` are name-ordered with unique names, while only
   `ProcessRecipe` rows can share a name and carry an unstable int pk — where the renumber
   belongs (the `delete-*` routes), and under `transaction.atomic()` with row locking
   (`select_for_update()`) so that `max + 1` cannot race.
3. Whether the app should stop accepting client-supplied `previous_id`: today
   `edit-sampletypes`, `edit-processcategories`, `edit-processrecipes`, `edit-tools`
   and `edit-operators` write whatever integer ≤ 32767 a caller sends, silently — the
   `read_only_fields` treatment already applied to `ToolQualification.object_type`
   (`serializers.py:36`) is the mechanism to copy.
4. Any such change is a **response-shape and behaviour change**: the contract in
   `docs/api/resources.md` and the pins in `tests/test_resources_contract.py` must be
   updated in the same commit, and `docs/previous-id.md` rewritten to describe the new
   invariant rather than its absence.

## 7. The invariant prompt 10 installed (post-fix)

Every element above is now maintained rather than passed through. The mechanism is one
helper, `resources/integrity.py::renumber_previous_ids`, called from inside the
`transaction.atomic()` of every write route of the four models. Pinned by
`tests/test_resources_crud.py` (§3 section); re-verify with
`python -m pytest tests/test_resources_crud.py -q -k "renumber or previous or concurrent or lock or cycle"`.

| What | Where | Pinned by |
|---|---|---|
| Routes that renumber | `create/edit/delete-sampletype`, `create/edit/delete-processcategory`, `create/edit/delete-processrecipe` (both `edit-processrecipe` shapes), `create/edit/delete-tool`, `create/edit/delete-operator` (`resources/views.py:159, 209, 240, 274, 466, 528, 565, 654, 686, 717, 763, 834, 882, 946`) | the §3 tests of `tests/test_resources_crud.py` |
| The ordering group | `ORDERING_GROUPS` (`integrity.py:44`): `SampleType` and `ProcessCategory` are one group (the whole table), `Tool` is per `object_type` (tools and operators are listed apart), `ProcessRecipe` per `category_id`. A grouped model **refuses** a renumber that does not name its group instead of locking the table. | `test_renumbering_is_per_ordering_group_and_writes_only_what_moved` |
| The order inside a group | `ORDERING_TIES`: `('name',)`, plus `id` for `ProcessRecipe` (its name is not unique) — the numbering follows what the `get-*` responses return | `test_write_routes_number_the_rows_the_response_lists` |
| What a renumber writes | only the rows whose position actually moved (`bulk_update` over that subset): a contiguous group is one locking read and zero UPDATEs | same test |
| The locks | a **per-group advisory lock** `pg_advisory_xact_lock(hashtextextended('<table>:<key=value,…>', 0))` (`_group_lock`), then `select_for_update()` on the group's rows | `test_renumbering_locks_its_group_and_holds_a_row_lock_on_the_rows_it_numbers`, `test_concurrent_creates_cannot_both_take_one_position` |
| The boundary | `PREVIOUS_ID_LIMIT = 32767`: a group larger than the `PositiveSmallIntegerField` can name raises instead of wrapping the sequence | `test_an_ordering_group_cannot_walk_past_the_smallint_it_is_stored_in` |
| Client-supplied `previous_id` | still accepted, still echoed — and overwritten by the renumbering in the same request. Deliberately **not** `read_only`: `shared/backup.py:645-676` restores rows through these same serializers, and a read-only field would reset a restored table to all-zero positions (`resources/serializers.py:11-15`) | `tests/test_resources_contract.py` |
| Deletes | renumber in the same transaction as the delete, so no gap survives (`views.py:240, 528, 834, 946`); the cascade a `delete-tool` takes down is counted and logged first | `test_delete_renumbers_the_group_it_just_left_a_hole_in`, `test_a_cascade_category_delete_keeps_the_numbering_contiguous`, `test_deleting_a_tool_reports_the_qualifications_it_takes_with_it` |
| The self-FK | a `ProcessCategory` that would become its own ancestor is refused at write time (`is_own_ancestor`, `views.py` `create/edit-processcategory`); a cycle already in the data is walked **without hanging** and logged as `self_fk_cycle / pre_existing_cycle`, which is what prompt 09's fail-closed read rule then hides | `test_a_category_cannot_be_made_its_own_ancestor`, `test_an_already_broken_cycle_is_reported_and_not_followed` |

**Why a row lock was not enough** — the reason §3's fix is two locks and not one. A
locking `SELECT` can only lock the rows its own snapshot sees. Two sessions that each
insert a row and then renumber therefore interleave as

```text
A: insert race-00          B: insert race-01
A: lock + read -> 3 rows   B: lock + read -> 3 rows     (B waits, still cannot see race-00)
A: race-00 -> 2            B: race-01 -> 2              two rows, one position
```

a row another session commits **while** the statement waits is outside that statement's
snapshot. `test_concurrent_creates_cannot_both_take_one_position` reproduced exactly that
(`[0, 1, 2, 2, 3, 4, …]`) before `_group_lock` was added; the advisory lock, taken over
the group before the read and released at commit, makes the second session read a
snapshot that already holds the first session's row. Row locks are kept on top because
they still guard the rows against a write that never calls the helper.
`renumber_touched` renumbers the groups of one bulk body in sorted order, since advisory
locks are held to the end of the transaction and two bodies that touch the same two
groups in opposite order would otherwise deadlock.

Still **not** touched: `runsheets.Step.previous_id` (§5's contrast, and the
`runsheets` renumbering loops, remain prompt 13's).
