"""Prompt 13 §5/§7: the `get-runsheet-data` response-structure snapshot, and (from the
commits after this one) the `previous_id`, write-validation and concurrency suites.

§5 asks for the snapshot **before** anything is touched, and this file is that net: a
deep-equality pin of the whole payload the runsheet editor is built on, measured against
today's code cell by cell (a throwaway probe printed the JSON; every literal below is
what the probe measured). The cells that are only knowable at runtime - the UUID primary
keys and the auto-increment ints - are interpolated from the fixture rows; everything
else is written out literally, so a serializer that grows, drops or re-values a field
fails here even where `tests/test_runsheets_contract.py` only pins key sets and order.

What the snapshot pins, and why each cell is there:

* the six top-level keys **and their order** (`header, groups, steps, categories,
  recipes, sampletypes`);
* the full 34-field step payload, including the "not started" sentinel
  `"1990-01-01T00:00"` on `start`/`stop`. The date columns are NOT NULL
  (contract §15), so "null dates" cannot occur - the sentinel is the only empty-date
  representation this schema has, and the real dates pin the `"%Y-%m-%dT%H:%M"` format;
* the **null** representation of the nullable columns (`notes`, `custom_settings`,
  `stop_groups`, `batch_size`) on the minimal step, next to their filled representation
  on the rich one;
* the §1 verdict on the wire: `notes` and `stop_groups` are JSON **strings** inside the
  JSONField (the client decodes twice), `custom_settings` is a real array;
* the `active=True` filter and the resources payload shapes (`categories`/`recipes`/
  `sampletypes` are `fields = "__all__"` serializers, so this also pins their field
  sets: forward FKs - `parent_id`, `category_id` - serialise **last**, while
  `StepSerializer`'s explicitly declared `start`/`stop` come first and its FK
  `header_id` last);
* no cross-sheet leakage: a second header with its own group and step exists in the
  fixture and none of it appears in the response.

Stability across the rest of prompt 13: the snapshot uses explicit integer
`previous_id`s and touches no write path, so the `previous_id` schema change and
renumbering, the row locks and the write validations must not move a single cell. The
notes normalisation - *if* the user approves it over the frozen
`test_notes_round_trip_is_double_encoded` pin - will change the `notes`/`stop_groups`
cells and must re-pin them in the same commit, exactly as the pre-approved query-cost
pins are re-pinned with the batching they authorise.

The query cost is **not** re-pinned here: the contract suite already measures
`get-runsheet-data` at a constant 6 queries at 5 and at 200 steps
(`test_get_runsheet_data_query_cost_is_constant`), which is also the evidence that
answers §5's `select_related` question - no FK is dereferenced per row (`header_id`
resolves to the attname), so there is no per-row fetch to prefetch. The report states
the before/after counts.
"""

import json
from datetime import datetime, timedelta, UTC

import pytest

API = "/api/"

NOW = datetime(2026, 1, 15, 10, 30, tzinfo=UTC)
SENTINEL = datetime(1990, 1, 1, tzinfo=UTC)
SENTINEL_TEXT = "1990-01-01T00:00"

# The two payloads the fixture writes as double-encoded JSON strings (§1's verdict:
# the writer does `json.dumps(list)` into a JSONField, so the wire cell is that string).
NOTE_PAYLOAD = [{"name": "opn", "user_id": "x", "text": "hello"}]
STOP_GROUP_PAYLOAD = [{"label": "A", "size": 5}]


def make_header(code=1, owner="opn", prefix="A", state=0, **overrides):
    from runsheets.models import Header

    fields = {
        "code": code,
        "title": f"title{code}",
        "prefix": prefix,
        "name": owner,
        "state": state,
        "created": NOW,
        "last_update": NOW,
        "earliest_date": NOW,
        "completion_date": NOW,
        "activation_date": NOW,
        "filenames": {},
    }
    fields.update(overrides)
    return Header.objects.create(**fields)


def make_step(header, previous_id=0, **overrides):
    from runsheets.models import Step

    fields = {
        "header_id": header,
        "previous_id": previous_id,
        "process_category": "cat",
        "process_recipe": "rec",
        "prefix": header.prefix,
        "start": SENTINEL,
        "stop": SENTINEL,
    }
    fields.update(overrides)
    return Step.objects.create(**fields)


def put_json(client, route, body):
    return client.put(API + route, data=json.dumps(body), content_type="application/json")


def post_json(client, route, body):
    return client.post(API + route, data=json.dumps(body), content_type="application/json")


def body_of(response):
    return response.content.decode("utf-8", "replace")


def step_cell(step_id, header_id, **overrides):
    """One full 34-field step payload; the fixture rows differ from this minimal shape
    only where the overrides say so, so the literal below *is* the pinned representation
    of every field `StepSerializer` (`fields = "__all__"`) answers."""
    cell = {
        "id": step_id,
        "start": SENTINEL_TEXT,
        "stop": SENTINEL_TEXT,
        "previous_id": 0,
        "process_category": "cat",
        "process_recipe": "rec",
        "tool": False,
        "tool_needed": False,
        "operator": False,
        "operator_needed": False,
        "groups": False,
        "selection_method": 0,
        "selected_groups": 0,
        "operator_start": "",
        "operator_stop": "",
        "notes": None,
        "time_fixed": "00:00:00",
        "time_per_batch": "00:00:00",
        "time": False,
        "time_delta": "00:00:00",
        "time_delta_sign": True,
        "batch_size": None,
        "customization": False,
        "customization_needed": False,
        "custom_settings": None,
        "same_day_needed": False,
        "dependency": False,
        "dependency_needed": False,
        "chain": False,
        "chain_needed": False,
        "stop_groups": None,
        "prefix": "A",
        "protocol": "",
        "header_id": header_id,
    }
    cell.update(overrides)
    return cell


def snapshot_payload(header, groups, steps, category, recipe, sampletype):
    """The expected response, built from the fixture rows: every literal was measured
    against today's code, only the runtime-known ids are interpolated."""
    header_id = str(header.id)
    return {
        "header": {
            "prefix": "A",
            "title": f"title{header.code}",
            "id": header_id,
            "code": header.code,
            "name": "opn",
            "created": "2026-01-15T10:30",
            "activation_date": "2026-01-15T10:30",
            "last_update": "2026-01-15T10:30",
            "earliest_date": "2026-01-15T10:30",
            "completion_date": "2026-01-15T10:30",
            "budget_code": "",
            "involved": "",
            "state": 0,
            "priority": 1,
            "description": "",
            "filenames": {"note.txt": "http://example.test/note"},
        },
        "groups": [
            {
                "id": groups[0].id,
                "label": "A",
                "header_id": header_id,
                "description": "desc-a",
                "sample_type": "st",
                "size": 5,
                "prefix": "A",
            },
            {
                "id": groups[1].id,
                "label": "B",
                "header_id": header_id,
                "description": "",
                "sample_type": "",
                "size": 3,
                "prefix": "A",
            },
        ],
        "steps": [
            step_cell(steps[0].id, header_id, previous_id=0),
            step_cell(
                steps[1].id,
                header_id,
                previous_id=1,
                start="2026-02-01T08:00",
                stop="2026-02-01T09:30",
                tool=True,
                tool_needed=True,
                operator=True,
                operator_needed=True,
                groups=True,
                selection_method=2,
                selected_groups=3,
                operator_start="opn",
                operator_stop="ua",
                notes=json.dumps(NOTE_PAYLOAD),
                time_fixed="00:30:00",
                time_per_batch="00:15:00",
                time=True,
                time_delta="01:00:00",
                time_delta_sign=False,
                batch_size=4,
                customization=True,
                customization_needed=True,
                custom_settings=[{"field": "x"}],
                same_day_needed=True,
                dependency=True,
                dependency_needed=True,
                stop_groups=json.dumps(STOP_GROUP_PAYLOAD),
                protocol="do the thing",
            ),
            step_cell(
                steps[2].id, header_id, previous_id=2, groups=True, selection_method=1, selected_groups=1, batch_size=1
            ),
        ],
        "categories": [
            {
                "id": str(category.id),
                "previous_id": 0,
                "name": "snap-cat",
                "active": True,
                "operator": True,
                "tool": True,
                "groups": True,
                "dependency": True,
                "time": True,
                "chain": True,
                "restrict_access": False,
                "runsheet_access": 0,
                "parent_id": None,
            },
        ],
        "recipes": [
            {
                "id": recipe.id,
                "previous_id": 0,
                "name": "snap-rec",
                "active": True,
                "time_fixed": "00:00:00",
                "time_per_batch": "00:00:00",
                "batch_size": 1,
                "customization": False,
                "custom_settings": [{"k": 1}],
                "same_day_needed": False,
                "protocol": "proto",
                "category_id": str(category.id),
            },
        ],
        "sampletypes": [
            {
                "id": str(sampletype.id),
                "name": "snap-st",
                "active": True,
                "unit": "mg",
                "specification": "spec",
                "previous_id": 0,
            },
        ],
    }


@pytest.mark.django_db
def test_get_runsheet_data_full_response_snapshot(resource_users, client_for):
    """The whole payload, deep-equal, against the §5 fixture of two headers, two groups
    and three steps in three different shapes.

    The second header (code 102, prefix B, active, with its own group and step) and the
    inactive category exist only to be *absent*: the deep equality below is what proves
    neither leaks into another sheet's response. `user_open` carries `res=False`, so no
    prefix or restricted-category filtering runs and all three active resource rows are
    answered.
    """
    from resources.models import ProcessCategory, ProcessRecipe, SampleType
    from runsheets.models import Group

    header = make_header(code=101, owner="opn", prefix="A", state=0, filenames={"note.txt": "http://example.test/note"})
    other = make_header(code=102, owner="opn", prefix="B", state=1)
    group_a = Group.objects.create(header_id=header, label="A", size=5, description="desc-a", sample_type="st")
    group_b = Group.objects.create(header_id=header, label="B", size=3)
    Group.objects.create(header_id=other, label="X", size=1)  # must not leak

    steps = [
        make_step(header, previous_id=0),
        make_step(
            header,
            previous_id=1,
            tool=True,
            tool_needed=True,
            operator=True,
            operator_needed=True,
            groups=True,
            selection_method=2,
            selected_groups=0b11,
            start=datetime(2026, 2, 1, 8, 0, tzinfo=UTC),
            stop=datetime(2026, 2, 1, 9, 30, tzinfo=UTC),
            operator_start="opn",
            operator_stop="ua",
            notes=json.dumps(NOTE_PAYLOAD),
            time_fixed=timedelta(minutes=30),
            time_per_batch=timedelta(minutes=15),
            time=True,
            time_delta=timedelta(hours=1),
            time_delta_sign=False,
            batch_size=4,
            customization=True,
            customization_needed=True,
            custom_settings=[{"field": "x"}],
            same_day_needed=True,
            dependency=True,
            dependency_needed=True,
            protocol="do the thing",
            stop_groups=json.dumps(STOP_GROUP_PAYLOAD),
        ),
        make_step(header, previous_id=2, groups=True, selection_method=1, selected_groups=0b01, batch_size=1),
    ]
    make_step(other, previous_id=0)  # must not leak

    category = ProcessCategory.objects.create(name="snap-cat")
    recipe = ProcessRecipe.objects.create(
        category_id=category, name="snap-rec", protocol="proto", custom_settings=[{"k": 1}]
    )
    sampletype = SampleType.objects.create(name="snap-st", unit="mg", specification="spec")
    ProcessCategory.objects.create(name="snap-gone", active=False)  # must not appear

    response = put_json(client_for(resource_users["user_open"]), "get-runsheet-data", 101)

    assert response.status_code == 200, body_of(response)[:300]
    data = json.loads(body_of(response))
    assert list(data.keys()) == ["header", "groups", "steps", "categories", "recipes", "sampletypes"]
    assert data == snapshot_payload(header, [group_a, group_b], steps, category, recipe, sampletype)


# --------------------------------------------------------------------------------------
# Prompt 13 commit D (§2): the ordinal invariant. `Step.previous_id` is NOT NULL with
# default 0, one sheet holds each ordinal at most once
# (`unique_step_ordinal_per_sheet`, migration 0004), and every sheet writer renumbers
# under the header-row lock (`runsheets/integrity.py`).
# --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_step_ordinal_is_not_null_and_unique_per_sheet():
    """§2's schema half, measured: a row created without an ordinal lands on 0, a NULL
    ordinal is rejected by the column, and a second step at the same ordinal on the same
    sheet is rejected by the constraint - while the same ordinal on another sheet is
    fine (the constraint is per header; migration 0004).
    """
    from django.db import IntegrityError, transaction

    from runsheets.models import Step

    header = make_header(code=201, owner="opn")
    other = make_header(code=202, owner="opn")

    defaulted = Step.objects.create(
        header_id=header, process_category="cat", process_recipe="rec", prefix="A", start=SENTINEL, stop=SENTINEL
    )
    assert defaulted.previous_id == 0

    with pytest.raises(IntegrityError), transaction.atomic():
        Step.objects.create(
            header_id=header,
            previous_id=None,
            process_category="cat",
            process_recipe="rec",
            prefix="A",
            start=SENTINEL,
            stop=SENTINEL,
        )

    make_step(header, previous_id=1)
    make_step(other, previous_id=1)  # same ordinal, other sheet: fine
    with pytest.raises(IntegrityError), transaction.atomic():
        make_step(header, previous_id=1)  # duplicate ordinal on the same sheet


@pytest.mark.django_db
def test_renumber_broken_sheets_repairs_only_what_is_broken():
    """The repair half of migration 0003, exercised directly (the migration calls the
    same function): a healthy sheet is not written, a gapped sheet collapses to 0..n-1
    keeping the relative order, and the report counts exactly what was found.

    NULL and duplicate rows cannot be created once migration 0004 has run - the NOT
    NULL column and the constraint are what make those states unreachable, and the
    repair's paths for them exist for the pre-0004 production data the migration meets
    (0003 runs before 0004 builds the constraint). The gapped sheet below exercises the
    same renumbering loop and report; the NULL placement policy (last, by id) is
    documented in `runsheets/integrity.py`.
    """
    from runsheets.integrity import renumber_broken_sheets, sheet_ordinals
    from runsheets.models import Step

    healthy = make_header(code=211, owner="opn")
    for index in range(3):
        make_step(healthy, previous_id=index, process_recipe=f"h{index}")

    gapped = make_header(code=212, owner="opn")
    make_step(gapped, previous_id=0, process_recipe="g0")
    make_step(gapped, previous_id=5, process_recipe="g5")
    make_step(gapped, previous_id=9, process_recipe="g9")

    report = renumber_broken_sheets()

    assert report == {"sheets_checked": 2, "sheets_broken": 1, "null_rows": 0, "rows_rewritten": 2}
    assert sheet_ordinals(healthy) == [0, 1, 2]
    assert [step.process_recipe for step in Step.objects.filter(header_id=gapped).order_by("previous_id")] == [
        "g0",
        "g5",
        "g9",
    ]


@pytest.mark.django_db(transaction=True)
def test_concurrent_add_steps_land_on_distinct_ordinals(resource_users, client_for):
    """§2/§4's race, measured against PostgreSQL: two sessions add a step to the same
    sheet at the same moment. Before commit D each computed its ordinal from an
    unlocked `...order_by('previous_id').last()` read, so both could answer the same
    number - the class of defect the resources suite caught with six sessions. Now the
    header-row lock serialises them: whichever commits first, the second re-reads the
    sheet under the lock and appends after it. Both must answer 200, and the sheet must
    end up with exactly 0..n-1, once each.

    `django_db(transaction=True)` plus a per-thread connection close is the idiom
    `tests/test_resources_crud.py` established: locks are only visible across real
    connections, and an ordinary `django_db` test would hide the other session's rows
    behind its own transaction.
    """
    from concurrent.futures import ThreadPoolExecutor

    from resources.models import ProcessCategory, ProcessRecipe
    from runsheets.models import Step

    header = make_header(code=221, owner="opn", prefix="A")
    make_step(header, previous_id=0)
    category = ProcessCategory.objects.create(name="race-cat")
    recipe = ProcessRecipe.objects.create(
        category_id=category, name="race-rec", protocol="proto", custom_settings=[{"k": 1}]
    )

    def add_a_step(_index):
        # `django.db.connection` is thread-local, so this is a real second session;
        # `own.close()` keeps a later test from inheriting a left-over connection.
        from django.db import connection as own

        try:
            response = post_json(
                client_for(resource_users["user_open"]),
                "add-step",
                {"header_id": str(header.id), "selected_recipe_id": str(recipe.id)},
            )
            return response.status_code, response.content.decode("utf-8", "replace")
        finally:
            own.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(add_a_step, range(2)))

    for status_code, text in outcomes:
        assert status_code == 200, text[:300]

    ordinals = list(Step.objects.filter(header_id=header).order_by("previous_id").values_list("previous_id", flat=True))
    assert ordinals == [0, 1, 2], (ordinals, outcomes)


@pytest.mark.django_db(transaction=True)
def test_concurrent_moves_keep_the_sheet_a_permutation(resource_users, client_for):
    """§4's second race, measured: two sessions move steps of the same sheet at the same
    moment. Before commit D both read the sheet's order outside any lock, applied their
    own permutation and wrote it row by row - the second writer silently dropped the
    first's moves (a lost update). Now the header-row lock is taken before the sheet is
    read, so the second move renumbers the order the first produced: whatever
    PostgreSQL decides about the interleaving, both answer 200 and the sheet ends up a
    contiguous permutation of the same steps.

    (Move-vs-start-stop was §4's remaining edge; commit E put the start-stop writers
    under the same header lock, closing it. This test races two moves only.)
    """
    from concurrent.futures import ThreadPoolExecutor

    from runsheets.models import Step

    header = make_header(code=231, owner="opn")
    for index in range(4):
        make_step(header, previous_id=index, process_recipe=f"m{index}")
    ordered = list(Step.objects.filter(header_id=header).order_by("previous_id"))
    first, last = ordered[0].id, ordered[3].id

    def move(step_id, offset):
        from django.db import connection as own

        try:
            response = post_json(client_for(resource_users["user_open"]), "move-step", [step_id, offset])
            return response.status_code, response.content.decode("utf-8", "replace")
        finally:
            own.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda pair: move(*pair), [(first, 2), (last, -2)]))

    for status_code, text in outcomes:
        assert status_code == 200, text[:300]

    rows = list(Step.objects.filter(header_id=header).order_by("previous_id"))
    assert [row.previous_id for row in rows] == [0, 1, 2, 3]
    assert sorted(row.process_recipe for row in rows) == ["m0", "m1", "m2", "m3"]


@pytest.mark.django_db
def test_add_step_repairs_a_broken_sheet(resource_users, client_for):
    """The repair is not dead code on the write path: a sheet whose ordinals were
    broken before commit D (a gap, say - duplicates and NULLs are unreachable once
    0004 has run) is renumbered by `add-step` itself, and the new step appends after
    the repaired tail. The old `last_step.previous_id + 1` read would have appended
    after the gap's last ordinal instead, keeping the sheet broken.
    """
    from resources.models import ProcessCategory, ProcessRecipe
    from runsheets.models import Step

    header = make_header(code=241, owner="opn")
    make_step(header, previous_id=0, process_recipe="b0")
    make_step(header, previous_id=7, process_recipe="b7")  # gap: 1..6 missing
    category = ProcessCategory.objects.create(name="repair-cat")
    recipe = ProcessRecipe.objects.create(
        category_id=category, name="repair-rec", protocol="proto", custom_settings=[{"k": 1}]
    )

    response = post_json(
        client_for(resource_users["user_open"]),
        "add-step",
        {"header_id": str(header.id), "selected_recipe_id": str(recipe.id)},
    )

    assert response.status_code == 200, body_of(response)[:300]
    assert [row["previous_id"] for row in json.loads(body_of(response))] == [0, 1, 2]
    rows = list(Step.objects.filter(header_id=header).order_by("previous_id"))
    assert [row.process_recipe for row in rows] == ["b0", "b7", "repair-rec"]


def wait_for_blocked_step_writer(timeout=10):
    """Block until another backend is visibly waiting on a `runsheets_step` row lock.

    The forcing mechanism of the two interleaving tests below, and why it is not a
    sleep: pre-E, thread B's stale full-object UPDATE is the waiting statement - its
    (stale) read already happened, which is exactly the interleaving under test;
    post-E, B's `SELECT ... FOR UPDATE` is the waiting statement - the fix, which
    keeps B from reading at all until the lock is released. Either way, once this
    returns, the main thread knows B can no longer observe anything it is about to
    commit, and the commit is the only thing left to do.
    """
    import time

    from django.db import connection

    deadline = time.monotonic() + timeout
    with connection.cursor() as cursor:
        while time.monotonic() < deadline:
            cursor.execute(
                "SELECT count(*) FROM pg_locks pl "
                "JOIN pg_stat_activity pa ON pa.pid = pl.pid "
                "WHERE NOT pl.granted AND pa.query ILIKE %s",
                ["%runsheets_step%"],
            )
            if cursor.fetchone()[0]:
                return
            time.sleep(0.05)
    raise AssertionError("thread B never reached the step row's lock")


@pytest.mark.django_db(transaction=True)
def test_a_note_written_mid_stop_cannot_unstop_the_step(resource_users, client_for):
    """§4's clobber, forced (§7's interleaving test): the main thread plays the user's
    stop - it holds the step row's lock inside an open transaction - while thread B's
    `add-note` is in flight. Before commit E the note view did an unlocked read and a
    full-object `save()`, so B's stale snapshot landed *after* the stop committed and
    silently re-opened the step: `operator_stop` back to `''` is exactly what the
    scheduler reads to decide a step was never executed, so the stopped step gets
    scheduled again - "the schedule is sometimes wrong and we cannot reproduce it".

    Now B's view takes the row lock, waits for the stop to commit, re-reads
    `operator_stop` under the lock and answers its pinned 400: a finished step takes no
    notes. The forcing is deterministic, not a sleep: the main thread polls `pg_locks`
    until B's session is visibly blocked on the step row - pre-E that is B's stale
    UPDATE (its read already happened, which is the interleaving under test), post-E
    that is B's `SELECT ... FOR UPDATE` - and only then writes and commits. (The
    worker half of §4 - the scheduler's own stale snapshot - is reported, not fixed
    here: the worker never writes `Step` rows, and retracting items it already
    computed is prompt 16's gated territory.)
    """
    from concurrent.futures import ThreadPoolExecutor

    from django.db import transaction

    from runsheets.models import Step

    header = make_header(code=251, owner="opn")
    step = make_step(header, previous_id=0)

    def add_a_note():
        # `django.db.connection` is thread-local, so this is a real second session
        # (the idiom `tests/test_resources_crud.py` established).
        from django.db import connection as own

        try:
            response = post_json(
                client_for(resource_users["user_open"]), "add-note", {"id": str(step.id), "note_text": "mid-stop"}
            )
            return response.status_code, response.content.decode("utf-8", "replace")
        finally:
            own.close()

    with transaction.atomic():
        locked = Step.objects.select_for_update().get(id=step.id)  # the stop, uncommitted
        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(add_a_note)
        wait_for_blocked_step_writer()  # B is blocked on the row; its read (pre-E) or
        # the lock wait (post-E) is as forced as it gets
        locked.operator_stop = "opn"
        locked.stop = datetime.now(UTC)
        locked.save()
    # leaving the atomic block commits the stop; only then can B finish

    status_code, text = future.result(timeout=10)
    pool.shutdown()

    refreshed = Step.objects.get(id=step.id)
    assert refreshed.operator_stop == "opn", "the note clobbered the stop back open"
    assert (status_code, text) == (400, '{"detail":"Edit not permitted for finished step!"}')
    assert refreshed.notes is None, "a refused note writes nothing"


@pytest.mark.django_db(transaction=True)
def test_two_concurrent_add_notes_preserve_both_notes(resource_users, client_for):
    """§7's requirement, forced: the main thread plays user A's `add-note` mid-transaction
    (row locked, note written, not committed) while thread B's `add-note` is in flight.
    Before commit E both read `notes` unlocked and each full-object save landed on the
    other's - B's snapshot had `notes=None`, so B's write dropped A's note. Now B waits
    for A's lock, re-reads under it and appends: both notes survive, in arrival order,
    still in the frozen double-encoded shape (§1's verdict, untouched by commit E).
    The forcing is `wait_for_blocked_step_writer`, as in the test above: B is blocked
    on the step row before note 1 commits, in either world.
    """
    from concurrent.futures import ThreadPoolExecutor

    from django.db import transaction

    from runsheets.models import Step

    header = make_header(code=252, owner="opn")
    step = make_step(header, previous_id=0)

    def add_a_note(text):
        from django.db import connection as own

        try:
            response = post_json(
                client_for(resource_users["user_open"]), "add-note", {"id": str(step.id), "note_text": text}
            )
            return response.status_code, response.content.decode("utf-8", "replace")
        finally:
            own.close()

    with transaction.atomic():
        locked = Step.objects.select_for_update().get(id=step.id)
        locked.notes = json.dumps([{"name": "opn", "user_id": "x", "text": "first"}])
        locked.save()
        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(add_a_note, "second")
        wait_for_blocked_step_writer()  # B is blocked on the row; commit is next
    # leaving the atomic block commits note 1; only then can B finish

    status_code, text = future.result(timeout=10)
    pool.shutdown()

    assert status_code == 200, text[:300]
    stored = Step.objects.get(id=step.id).notes
    assert [note["text"] for note in json.loads(stored)] == ["first", "second"]
    # B's response is the whole stored value, as the contract pins
    assert [note["text"] for note in json.loads(json.loads(text))] == ["first", "second"]


@pytest.mark.django_db
def test_add_step_validates_the_selected_recipe(resource_users, client_for):
    """§3 (commit F), both directions: `process_recipe` "must exist" now means a
    404, not a crash. A well-formed but nonexistent id used to answer `None` from
    the fetch, and everything below then blew up - `recipe.name` on None (HTML 500),
    or `ProcessRecipeSerializer(None)` (also a 500); the unparseable-id branch above
    the fetch already answered 404 for the other half of §6's narrowing. The accept
    side is the recipe that does exist, which still answers 200 and appends at the
    count.
    """
    from resources.models import ProcessCategory, ProcessRecipe

    header = make_header(code=261, owner="opn")
    make_step(header, previous_id=0)
    category = ProcessCategory.objects.create(name="f-cat")
    recipe = ProcessRecipe.objects.create(
        category_id=category, name="f-rec", protocol="proto", custom_settings=[{"k": 1}]
    )

    missing = post_json(
        client_for(resource_users["user_open"]),
        "add-step",
        {"header_id": str(header.id), "selected_recipe_id": "999999"},
    )
    assert missing.status_code == 404, body_of(missing)[:300]
    assert body_of(missing) == '{"detail":"Recipe not found!"}'

    accepted = post_json(
        client_for(resource_users["user_open"]),
        "add-step",
        {"header_id": str(header.id), "selected_recipe_id": str(recipe.id)},
    )
    assert accepted.status_code == 200, body_of(accepted)[:300]
    assert [row["previous_id"] for row in json.loads(body_of(accepted))] == [0, 1]


@pytest.mark.django_db
def test_add_step_refuses_a_recipe_whose_category_is_not_active(resource_users, client_for):
    """§3 (commit F), both directions: the step copies its capability flags from the
    recipe's category, so an inactive category must not keep handing them out. The
    reject is a 400 - a clean validation answer, like the 128-cap and the
    dependency+chain refusal; the accept side re-activates the same category and the
    same recipe then adds. The check sits after the restricted-category 500 so that
    pinned answer cannot move, and every fixture category is active by default, so
    no existing pin sees it.
    """
    from resources.models import ProcessCategory, ProcessRecipe

    header = make_header(code=271, owner="opn")
    category = ProcessCategory.objects.create(name="f-dormant", active=False)
    recipe = ProcessRecipe.objects.create(
        category_id=category, name="f-dormant-rec", protocol="proto", custom_settings=[{"k": 1}]
    )

    refused = post_json(
        client_for(resource_users["user_open"]),
        "add-step",
        {"header_id": str(header.id), "selected_recipe_id": str(recipe.id)},
    )
    assert refused.status_code == 400, body_of(refused)[:300]
    assert body_of(refused) == '{"detail":"Category is not active!"}'

    category.active = True
    category.save()
    accepted = post_json(
        client_for(resource_users["user_open"]),
        "add-step",
        {"header_id": str(header.id), "selected_recipe_id": str(recipe.id)},
    )
    assert accepted.status_code == 200, body_of(accepted)[:300]
    assert [row["previous_id"] for row in json.loads(body_of(accepted))] == [0]


@pytest.mark.django_db
def test_edit_step_refuses_a_selection_method_above_five(resource_users, client_for):
    """§3 (commit F), both directions: `selection_method` is a 0..5 selector - the
    scheduler reads 0-3 as row picks and 4-5 as bitmasks, and anything above 5 falls
    through to "all groups" (F9), silently scheduling every sample. The reject is a
    400 at the view, before the row is even fetched; both boundary accepts (0 and 5)
    still answer 200. Non-int values are left to the serializer, so today's answer
    for them does not move.
    """
    from runsheets.models import Step

    header = make_header(code=281, owner="opn")
    step = make_step(header, previous_id=0)

    for bad in (6, 99):
        refused = post_json(
            client_for(resource_users["user_open"]), "edit-step", {"id": step.id, "selection_method": bad}
        )
        assert refused.status_code == 400, body_of(refused)[:300]
        assert body_of(refused) == '{"detail":"Selection method is out of range!"}'

    for good in (0, 5):
        accepted = post_json(
            client_for(resource_users["user_open"]), "edit-step", {"id": step.id, "selection_method": good}
        )
        assert accepted.status_code == 200, body_of(accepted)[:300]

    assert Step.objects.get(id=step.id).selection_method == 5


@pytest.mark.django_db
def test_edit_step_refuses_a_needed_flag_without_its_capability(resource_users, client_for):
    """§3's `*_needed`-without-capability rule, enforced (commit G, the user ruling).

    Commit F reported this pair instead of enforcing it, because the frozen
    `test_edit_step_accepts_only_the_twelve_whitelisted_keys` (prompt 11, 392f2b7)
    required `edit-step` to answer 200 for exactly it. The ruling landed: a `*_needed`
    flag may not be switched on while its capability twin is off. This test is the
    commit-F tripwire - written to be rewritten, not deleted, when the ruling arrived -
    now pinning the refusal for all four pairs, and the acceptance half proving a
    consistent pair still stores. `report_step_values` still measures any pre-existing
    inconsistent rows (zero in the deployed dev dump); the guard only refuses to write
    a new one.
    """
    from runsheets.models import Step

    pairs = (
        ("tool", "tool_needed"),
        ("operator", "operator_needed"),
        ("dependency", "dependency_needed"),
        ("chain", "chain_needed"),
    )
    for index, (capability, needed) in enumerate(pairs):
        header = make_header(code=291 + index, owner="opn")

        # capability off: switching `needed` on must be refused, and nothing written
        step = make_step(header, previous_id=0)
        refused = post_json(client_for(resource_users["user_open"]), "edit-step", {"id": step.id, needed: True})
        assert refused.status_code == 400, body_of(refused)[:300]
        assert body_of(refused) == (
            f'{{"detail":"{capability.capitalize()} function is not available for this step!"}}'
        )
        assert getattr(Step.objects.get(id=step.id), needed) is False

        # capability on: the same edit stores the flag
        capable = make_step(header, previous_id=1, **{capability: True})
        accepted = post_json(client_for(resource_users["user_open"]), "edit-step", {"id": capable.id, needed: True})
        assert accepted.status_code == 200, body_of(accepted)[:300]
        assert getattr(Step.objects.get(id=capable.id), needed) is True


@pytest.mark.django_db
def test_step_batch_size_validator_and_repair():
    """§3 (commit F), the `batch_size` half: `MinValueValidator(1)` on the model -
    the mirror of resources' C9 fix - makes the serializer refuse 0, while NULL (the
    schema's "no batching" marker, which the scheduler turns into NaN and its
    fillna(0) catches) stays valid. The migration's repair turns existing 0s into 1s
    and leaves NULLs alone; both are exercised here directly, the way the ordinal
    repair above is.
    """
    from runsheets.integrity import normalise_step_batch_size
    from runsheets.serializers import StepSerializer

    header = make_header(code=301)
    zero = make_step(header, previous_id=0, batch_size=0)
    nothing = make_step(header, previous_id=1, batch_size=None)

    assert not StepSerializer(zero, data={"batch_size": 0}, partial=True).is_valid()
    assert StepSerializer(zero, data={"batch_size": None}, partial=True).is_valid()
    assert StepSerializer(zero, data={"batch_size": 1}, partial=True).is_valid()

    assert normalise_step_batch_size() == 1
    zero.refresh_from_db()
    nothing.refresh_from_db()
    assert zero.batch_size == 1
    assert nothing.batch_size is None  # reported, not repaired
    assert normalise_step_batch_size() == 0  # idempotent


@pytest.mark.django_db
def test_step_values_report_counts_without_rewriting():
    """§3's migration half, exercised directly: the report counts what the write
    checks now refuse plus the two populations they cannot reach, and rewrites
    nothing. `make_step`'s placeholder names ("cat"/"rec") resolve to no recipe, so
    both rows also land in `recipe_category_mismatch` - the exact counts are the
    point: the report is a measurement instrument, not a cleanup.
    """
    from runsheets.integrity import report_step_values
    from runsheets.models import Step

    header = make_header(code=311)
    # row 0 pins batch_size=1 so the NULL count below comes from row 1 alone
    # (`make_step` leaves the nullable column at its NULL default)
    make_step(header, previous_id=0, tool=False, tool_needed=True, batch_size=1)
    make_step(header, previous_id=1, selection_method=7, batch_size=None)

    report = report_step_values()
    assert report["tool_needed_without_tool"] == 1
    assert report["selection_method_over_5"] == 1
    assert report["batch_size_null"] == 1
    assert report["chain_needed"] == 0
    assert report["recipe_category_mismatch"] == 2  # "cat"/"rec" resolve to nothing

    rows = list(Step.objects.filter(header_id=header).order_by("previous_id"))
    assert (rows[0].tool, rows[0].tool_needed) == (False, True)
    assert (rows[1].selection_method, rows[1].batch_size) == (7, None)
