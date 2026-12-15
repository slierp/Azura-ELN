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
from datetime import datetime, timedelta, timezone

import pytest

API = "/api/"

NOW = datetime(2026, 1, 15, 10, 30, tzinfo=timezone.utc)
SENTINEL = datetime(1990, 1, 1, tzinfo=timezone.utc)
SENTINEL_TEXT = "1990-01-01T00:00"

# The two payloads the fixture writes as double-encoded JSON strings (§1's verdict:
# the writer does `json.dumps(list)` into a JSONField, so the wire cell is that string).
NOTE_PAYLOAD = [{"name": "opn", "user_id": "x", "text": "hello"}]
STOP_GROUP_PAYLOAD = [{"label": "A", "size": 5}]


def make_header(code=1, owner="opn", prefix="A", state=0, **overrides):
    from runsheets.models import Header

    fields = dict(code=code, title=f"title{code}", prefix=prefix, name=owner, state=state,
                  created=NOW, last_update=NOW, earliest_date=NOW, completion_date=NOW,
                  activation_date=NOW, filenames={})
    fields.update(overrides)
    return Header.objects.create(**fields)


def make_step(header, previous_id=0, **overrides):
    from runsheets.models import Step

    fields = dict(header_id=header, previous_id=previous_id, process_category="cat",
                  process_recipe="rec", prefix=header.prefix, start=SENTINEL, stop=SENTINEL)
    fields.update(overrides)
    return Step.objects.create(**fields)


def put_json(client, route, body):
    return client.put(API + route, data=json.dumps(body), content_type="application/json")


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
            {"id": groups[0].id, "label": "A", "header_id": header_id,
             "description": "desc-a", "sample_type": "st", "size": 5, "prefix": "A"},
            {"id": groups[1].id, "label": "B", "header_id": header_id,
             "description": "", "sample_type": "", "size": 3, "prefix": "A"},
        ],
        "steps": [
            step_cell(steps[0].id, header_id, previous_id=0),
            step_cell(steps[1].id, header_id,
                      previous_id=1,
                      start="2026-02-01T08:00", stop="2026-02-01T09:30",
                      tool=True, tool_needed=True, operator=True, operator_needed=True,
                      groups=True, selection_method=2, selected_groups=3,
                      operator_start="opn", operator_stop="ua",
                      notes=json.dumps(NOTE_PAYLOAD),
                      time_fixed="00:30:00", time_per_batch="00:15:00",
                      time=True, time_delta="01:00:00", time_delta_sign=False,
                      batch_size=4, customization=True, customization_needed=True,
                      custom_settings=[{"field": "x"}], same_day_needed=True,
                      dependency=True, dependency_needed=True,
                      stop_groups=json.dumps(STOP_GROUP_PAYLOAD),
                      protocol="do the thing"),
            step_cell(steps[2].id, header_id,
                      previous_id=2, groups=True, selection_method=1,
                      selected_groups=1, batch_size=1),
        ],
        "categories": [
            {"id": str(category.id), "previous_id": 0, "name": "snap-cat", "active": True,
             "operator": True, "tool": True, "groups": True, "dependency": True,
             "time": True, "chain": True, "restrict_access": False, "runsheet_access": 0,
             "parent_id": None},
        ],
        "recipes": [
            {"id": recipe.id, "previous_id": 0, "name": "snap-rec", "active": True,
             "time_fixed": "00:00:00", "time_per_batch": "00:00:00", "batch_size": 1,
             "customization": False, "custom_settings": [{"k": 1}],
             "same_day_needed": False, "protocol": "proto",
             "category_id": str(category.id)},
        ],
        "sampletypes": [
            {"id": str(sampletype.id), "name": "snap-st", "active": True, "unit": "mg",
             "specification": "spec", "previous_id": 0},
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

    header = make_header(code=101, owner="opn", prefix="A", state=0,
                         filenames={"note.txt": "http://example.test/note"})
    other = make_header(code=102, owner="opn", prefix="B", state=1)
    group_a = Group.objects.create(header_id=header, label="A", size=5,
                                   description="desc-a", sample_type="st")
    group_b = Group.objects.create(header_id=header, label="B", size=3)
    Group.objects.create(header_id=other, label="X", size=1)  # must not leak

    steps = [
        make_step(header, previous_id=0),
        make_step(header, previous_id=1, tool=True, tool_needed=True, operator=True,
                  operator_needed=True, groups=True, selection_method=2,
                  selected_groups=0b11,
                  start=datetime(2026, 2, 1, 8, 0, tzinfo=timezone.utc),
                  stop=datetime(2026, 2, 1, 9, 30, tzinfo=timezone.utc),
                  operator_start="opn", operator_stop="ua",
                  notes=json.dumps(NOTE_PAYLOAD),
                  time_fixed=timedelta(minutes=30),
                  time_per_batch=timedelta(minutes=15),
                  time=True, time_delta=timedelta(hours=1), time_delta_sign=False,
                  batch_size=4, customization=True, customization_needed=True,
                  custom_settings=[{"field": "x"}], same_day_needed=True,
                  dependency=True, dependency_needed=True, protocol="do the thing",
                  stop_groups=json.dumps(STOP_GROUP_PAYLOAD)),
        make_step(header, previous_id=2, groups=True, selection_method=1,
                  selected_groups=0b01, batch_size=1),
    ]
    make_step(other, previous_id=0)  # must not leak

    category = ProcessCategory.objects.create(name="snap-cat")
    recipe = ProcessRecipe.objects.create(category_id=category, name="snap-rec",
                                          protocol="proto", custom_settings=[{"k": 1}])
    sampletype = SampleType.objects.create(name="snap-st", unit="mg",
                                           specification="spec")
    ProcessCategory.objects.create(name="snap-gone", active=False)  # must not appear

    response = put_json(client_for(resource_users["user_open"]), "get-runsheet-data", 101)

    assert response.status_code == 200, body_of(response)[:300]
    data = json.loads(body_of(response))
    assert list(data.keys()) == ["header", "groups", "steps", "categories", "recipes",
                                 "sampletypes"]
    assert data == snapshot_payload(header, [group_a, group_b], steps, category, recipe,
                                    sampletype)