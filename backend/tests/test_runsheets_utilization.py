"""Prompt 14 (Phase 5d): the utilisation report, pandas misuse and `GroupsWorker`.

Three groups of tests, and the reason each exists:

1. **The CSV is contract, byte for byte.** `get-utilization-data` hands
   `all_steps.to_csv(index=False)` to the JSON renderer, so column order, header line,
   quoting, line endings and the `Timedelta` text of `Duration` are all wire format.
   `tests/golden/utilization.csv` is the expected byte stream;
   `tests/golden/utilization.pre-prompt14.csv` is the same fixture captured from the code
   *before* this prompt, and `test_the_snapshot_difference_is_exactly_the_two_fixes`
   pins that the only bytes that moved are the two the prompt asked for. The merge rewrite
   of §6 sits inside that guarantee: it changed nothing but speed.
2. **The report must not lose data silently** (§2, C27). A row whose `stop_groups` cannot
   be decoded is zeroed, logged by step id and counted - and the rows *after* it are still
   right, which is what the old whole-loop `except: pass` destroyed.
3. **`GroupsWorker` and the scheduler are one implementation** (§5, C28). The parity test
   below carries a transcription of the scheduler's pre-prompt-14 block and asserts the
   shared function reproduces it for every method, mask and group count - including the
   two methods where the old `GroupsWorker` was wrong, and the two places where the
   prompt's own description of the defect turned out to be wrong.

The fixture is the one the prompt asks for: a normal step, a sheet with an empty
`budget_code`, steps with empty and non-empty `stop_groups`, a multi-day duration, an
owner code that is numeric (`1234`, the `:61` "godawful" dtype claim) and a category name
containing both a comma and a quote.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from runsheets.group_selection import GroupsWorker, select_group_flags
from runsheets.models import Group, Header, Step
from runsheets.utilization import UtilizationWorker, month_window
from shared.data import (FALLBACK_TIMEZONE, TimezoneResolutionError, area_timezones,
                         resolve_timezone)
from shared.models import Globals

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"
GOLDEN_CSV = GOLDEN_DIR / "utilization.csv"
PRE_PROMPT14_CSV = GOLDEN_DIR / "utilization.pre-prompt14.csv"

API = "/api/"
NOW = datetime(2026, 1, 15, 10, 30, tzinfo=timezone.utc)
SENTINEL = datetime(1990, 1, 1, tzinfo=timezone.utc)

REPORT_FLAGS = ("include_all", "category", "recipe", "code", "author", "title", "amount",
                "duration", "tool", "operator")

REPORT_HEADER = ("Experiment sheet,Category,Recipe,Equipment utilization,"
                 "Operator utilization,Duration,Title,Owner,Budget code,Sample amount")


def report_body(**overrides):
    """A complete, valid `get-utilization-data` body: every flag on, February 2026."""
    body = {"year": 2026, "month": 2}
    body.update({flag: True for flag in REPORT_FLAGS})
    body.update(overrides)

    return body


def make_header(code=1, owner="opn", prefix="A", state=0, **overrides):
    """A `Header` row with every date supplied by hand (the columns are not nullable)."""
    fields = dict(code=code, title=f"title{code}", prefix=prefix, name=owner, state=state,
                  created=NOW, last_update=NOW, earliest_date=NOW, completion_date=NOW,
                  activation_date=NOW, filenames={})
    fields.update(overrides)

    return Header.objects.create(**fields)


def make_step(header, previous_id=0, **overrides):
    """A `Step` row in the state `add-step` leaves a new step in (sentinel start/stop)."""
    fields = dict(header_id=header, previous_id=previous_id, process_category="cat",
                  process_recipe="rec", prefix=header.prefix, start=SENTINEL, stop=SENTINEL)
    fields.update(overrides)

    return Step.objects.create(**fields)


FINISHED = dict(operator_start="opn", operator_stop="opn", tool=True, tool_needed=True,
                operator=True, operator_needed=True)

GROUPS_A_B = json.dumps([{"label": "A", "description": "", "sample_type": "", "size": 5},
                         {"label": "B", "description": "", "sample_type": "", "size": 7}])
@pytest.fixture
def report_fixture():
    """The §1 fixture, and the `Globals` row the window is computed from.

    Europe/Amsterdam is CET (UTC+1) in February, so "the last day at 23:59:59 local" is
    `2026-02-28T22:59:59+00:00` - which is what the two boundary steps are set to.
    """
    Globals.objects.update_or_create(pk=1, defaults={"globe_area": 6, "timezone": 0})

    sheet = make_header(code=200, owner="opn", prefix="A", budget_code="BUD-1")
    make_step(sheet, 0, start=datetime(2026, 2, 2, 8, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 2, 9, 0, tzinfo=timezone.utc), **FINISHED)
    # a multi-day duration, and the one row whose tool capability is off
    make_step(sheet, 1, start=datetime(2026, 2, 3, 22, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 6, 1, 30, tzinfo=timezone.utc),
              operator_start="opn", operator_stop="opn", tool=False, tool_needed=False,
              operator=True, operator_needed=True)

    # an empty `budget_code`, a numeric owner code, a category holding a comma and a quote
    numeric = make_header(code=201, owner="1234", prefix="B", budget_code="")
    make_step(numeric, 0, process_category='a,"b,c',
              start=datetime(2026, 2, 4, 8, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 4, 9, 0, tzinfo=timezone.utc),
              stop_groups=None, **FINISHED)
    make_step(numeric, 1, start=datetime(2026, 2, 5, 8, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 5, 9, 0, tzinfo=timezone.utc),
              stop_groups="", **FINISHED)
    make_step(numeric, 2, start=datetime(2026, 2, 6, 8, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 6, 9, 0, tzinfo=timezone.utc),
              stop_groups=GROUPS_A_B, **FINISHED)
    # the month boundary: 23:59:59 local, then 23:59:59.5 local
    make_step(numeric, 3, start=datetime(2026, 2, 28, 21, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 28, 22, 59, 59, tzinfo=timezone.utc), **FINISHED)
    make_step(numeric, 4, start=datetime(2026, 2, 27, 21, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 28, 22, 59, 59, 500000, tzinfo=timezone.utc), **FINISHED)

    return {"sheet": sheet, "numeric": numeric}


def csv_text(body):
    """The report straight from the worker - what the view assigns to `Response.data`."""
    return UtilizationWorker().process_utilization_data(body)


def put_report(client, body):
    """The same report through the route, i.e. after the JSON renderer wrapped it."""
    return client.put(API + "get-utilization-data", data=json.dumps(body),
                      content_type="application/json")
# --------------------------------------------------------------------------------------
# 1. The golden CSV: byte equality, line endings, and the documented diff against the
#    snapshot taken before this prompt touched the code.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_the_report_is_the_golden_csv_byte_for_byte(report_fixture):
    """§1/§8: the whole CSV, as bytes, against `tests/golden/utilization.csv`.

    This is the check the definition of done asks for. The merge rewrite of §6 has to
    leave it untouched; the two §2/§4 fixes are *in* it, and the next test pins exactly
    which bytes those two moved.
    """
    text = csv_text(report_body())

    assert text is not None
    assert text.encode("utf-8") == GOLDEN_CSV.read_bytes()


@pytest.mark.django_db
def test_the_line_terminator_is_pinned_to_lf(report_fixture):
    """§1: `to_csv` with no path uses `os.linesep`, so the bytes differed by host.

    The old Windows host wrote CRLF and this Linux host writes LF, so the same report was
    two different byte streams. `lineterminator` is now explicit, which this test asserts
    directly rather than through the golden file: a golden file committed on one host
    would hide a regression on the other.
    """
    text = csv_text(report_body())

    assert "\r" not in text, "a CR survived: the line terminator is not pinned"
    assert text.endswith("\n")
    assert len(text.splitlines()) == 8      # header + the seven fixture rows


@pytest.mark.django_db
def test_the_endpoint_returns_the_golden_csv_through_the_json_renderer(report_fixture,
                                                                       resource_users,
                                                                       client_for):
    """The wire shape is unchanged: a JSON-encoded CSV string, 200, `application/json`."""
    response = put_report(client_for(resource_users["controller"]), report_body())

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert json.loads(response.content.decode("utf-8")).encode("utf-8") == \
        GOLDEN_CSV.read_bytes()


def test_the_snapshot_difference_is_exactly_the_two_fixes():
    """§2 and §4 moved bytes; §6 did not, and this is the proof.

    `utilization.pre-prompt14.csv` is the same fixture run through the code as it was
    before this prompt. Three differences exist and each has one cause:

    * one **row** more - the step that stops at `23:59:59.5` local, which
      `stop__lte=<23:59:59.000000>` used to exclude (§4);
    * that row's sheet reports a `Sample amount` of `12` where the snapshot says `0` -
      the `pd.read_json` / bare-`except` fix (§2);
    * every `Duration` renders with `.000000`, because pandas formats a whole
      `timedelta64` column at the widest resolution any value in it needs, and the newly
      included row is the only fractional-second value in the fixture. That coupling is
      pre-existing pandas behaviour, not something the rewrite introduced: in production
      `Step.stop` comes from `datetime.now()`, so any month with a sub-second stop has
      always rendered this way.

    Anything else differing means the §6 rewrite moved bytes it should not have.
    """
    raw_before = PRE_PROMPT14_CSV.read_text().splitlines()
    raw_after = GOLDEN_CSV.read_text().splitlines()

    assert raw_before[0] == raw_after[0] == REPORT_HEADER

    # the row the half-open window admits, and the Duration rendering it widens
    import csv
    import io

    before_rows = list(csv.DictReader(io.StringIO(PRE_PROMPT14_CSV.read_text())))
    after_rows = list(csv.DictReader(io.StringIO(GOLDEN_CSV.read_text())))

    admitted = [row for row in after_rows if row["Duration"].endswith("59:59.500000")]
    assert len(admitted) == 1, admitted
    assert admitted[0]["Experiment sheet"] == "B201"
    assert all("." in row["Duration"] for row in after_rows), "the column lost its widening"
    assert all("." not in row["Duration"] for row in before_rows), before_rows

    before = [row.replace(".000000", "") for row in raw_before]
    after = [row.replace(".000000", "") for row in raw_after
             if "59:59.500000" not in row]
    assert len(after) == len(before), (len(before), len(after))

    changed = []
    for old, new in zip(before, after, strict=True):
        if old == new:
            continue
        changed.append((old, new))
        old_head, old_amount = old.rsplit(",", 1)
        new_head, new_amount = new.rsplit(",", 1)
        assert (old_head, old_amount, new_amount) == (new_head, "0", "12"), (old, new)

    assert len(changed) == 1, "more than the sample-amount row moved"


# --------------------------------------------------------------------------------------
# 2. Columns, quoting and the two dtype claims of §1.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_the_column_set_and_their_order_are_unchanged(report_fixture):
    """The header line is contract; the rewrite builds the frame column by column."""
    assert csv_text(report_body()).splitlines()[0] == REPORT_HEADER


@pytest.mark.django_db
def test_a_numeric_owner_code_is_not_converted_to_an_integer(report_fixture):
    """§1: `:61` claims pandas mangles `Header.name` into an int without `.to_dict()`.

    **False on pandas 3.1.2**, and the claim is now pinned rather than carried: the owner
    column renders `1234`, not `1234.0` and not `1.234e+03`. The rewrite dropped the
    `.squeeze().to_dict()` round-trip entirely (the merge carries the column straight
    through) and this is the test that says the comment's fear did not come true.
    """
    import csv
    import io

    rows = list(csv.DictReader(io.StringIO(csv_text(report_body()))))

    assert {row["Owner"] for row in rows} == {"opn", "1234"}


@pytest.mark.django_db
def test_a_category_containing_a_comma_and_a_quote_is_csv_quoted(report_fixture):
    """§1: the quoting rule is pandas', and it survives the rewrite unchanged."""
    import csv
    import io

    text = csv_text(report_body())

    assert '"a,""b,c"' in text, "the comma and the quote were not escaped"

    parsed = list(csv.DictReader(io.StringIO(text)))
    assert [row["Category"] for row in parsed].count('a,"b,c') == 1
    assert list(parsed[0].keys()) == REPORT_HEADER.split(",")


@pytest.mark.django_db
def test_the_empty_budget_code_renders_as_an_empty_cell(report_fixture):
    """A `blank=True` CharField is `""`, not NULL - and `__exact=''` cannot miss it.

    Read through `csv.DictReader`: the fixture's quoted category contains a comma, so a
    positional `split(",")` would read the wrong cell.
    """
    import csv
    import io

    rows = list(csv.DictReader(io.StringIO(csv_text(report_body()))))
    b_rows = [row for row in rows if row["Experiment sheet"] == "B201"]

    assert len(b_rows) == 5
    assert all(row["Budget code"] == "" for row in b_rows), b_rows


@pytest.mark.django_db
def test_the_report_flags_drop_their_own_columns(report_fixture):
    """`include_all=False` keeps the sheet columns and drops the flagged-off ones.

    The mapping is frozen and counter-intuitive: the flag `code` controls **Budget code**
    and `author` controls **Owner**. Pinned here so a rename cannot slip through.
    """
    body = report_body(include_all=False)

    none_on = csv_text(dict(body, category=False, recipe=False, code=False, author=False,
                            title=False, amount=False, duration=False, tool=False,
                            operator=False)).splitlines()[0]
    assert none_on == "Experiment sheet"

    only_amount = csv_text(dict(body, category=False, recipe=False, code=False,
                                author=False, title=False, amount=True, duration=False,
                                tool=False, operator=False)).splitlines()[0]
    assert only_amount == "Experiment sheet,Sample amount"

    everything_but_owner = csv_text(dict(body, author=False)).splitlines()[0]
    assert everything_but_owner.split(",") == [column for column in REPORT_HEADER.split(",")
                                               if column != "Owner"]


# --------------------------------------------------------------------------------------
# 3. §4: the window, its boundary, and the rows it does not admit.
# --------------------------------------------------------------------------------------

def test_month_window_is_half_open_and_rolls_the_year():
    """`[first instant of the month, first instant of the next month)`."""
    from zoneinfo import ZoneInfo

    zone = ZoneInfo("Europe/Amsterdam")

    assert month_window(2026, 2, zone) == (datetime(2026, 2, 1, tzinfo=zone),
                                           datetime(2026, 3, 1, tzinfo=zone))
    assert month_window(2026, 12, zone)[1] == datetime(2027, 1, 1, tzinfo=zone)
    assert month_window(2024, 2, zone)[1] == datetime(2024, 3, 1, tzinfo=zone)


@pytest.mark.django_db
def test_a_step_ending_at_the_month_boundary(report_fixture):
    """§4: `23:59:59` was in, `23:59:59.5` was out. Both are in now.

    The old bound was the last day at `23:59:59` with microseconds 0 and the filter was
    `stop__lte`, so a step finishing half a second later belonged to no month at all. The
    half-open bound is a strict superset: no row the old filter reported can disappear.
    """
    rows = csv_text(report_body()).splitlines()[1:]

    assert any("0 days 01:59:59.000000" in row for row in rows), rows
    assert any("1 days 01:59:59.500000" in row for row in rows), rows


@pytest.mark.django_db
def test_a_step_spanning_the_month_boundary_is_reported_in_neither_month(report_fixture):
    """Stated, not changed (§4): apportionment would move every number in the report.

    A step that starts on 27 February and stops on 2 March is in neither February nor
    March, exactly as before this prompt. That is a decision for the report's owner; the
    test exists so that a future "fix" has to be deliberate.
    """
    spanning = make_header(code=202, owner="opn", prefix="C")
    make_step(spanning, 0, start=datetime(2026, 2, 27, 9, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc), **FINISHED)

    assert "C202" not in (csv_text(report_body()) or "")
    assert "C202" not in (csv_text(report_body(month=3)) or "")


@pytest.mark.django_db
def test_an_empty_month_is_none_and_the_route_answers_it_without_a_content_type(
        report_fixture, resource_users, client_for):
    """The empty-result contract: `None` from the worker, an empty body, no Content-Type."""
    assert csv_text(report_body(month=7, year=2019)) is None

    response = put_report(client_for(resource_users["controller"]),
                          report_body(month=7, year=2019))

    assert response.status_code == 200
    assert response.content == b""
    assert response.get("Content-Type") is None


@pytest.mark.django_db
def test_an_unfinished_step_is_never_reported(report_fixture):
    """Only rows with both operator stamps are collected - and both columns are NOT NULL."""
    with connection.cursor() as cursor:
        cursor.execute("""SELECT column_name, is_nullable FROM information_schema.columns
                          WHERE table_name = 'runsheets_step'
                            AND column_name IN ('operator_start', 'operator_stop')""")
        assert dict(cursor.fetchall()) == {"operator_start": "NO", "operator_stop": "NO"}

    header = make_header(code=203, owner="opn", prefix="D")
    make_step(header, 0, start=datetime(2026, 2, 9, 8, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 9, 9, 0, tzinfo=timezone.utc))          # never started
    make_step(header, 1, operator_start="opn",
              start=datetime(2026, 2, 9, 8, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 9, 9, 0, tzinfo=timezone.utc))          # started only

    assert "D203" not in (csv_text(report_body()) or "")


# --------------------------------------------------------------------------------------
# 4. §2 / C27: the sample amount, and what a bad row is allowed to cost.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_the_sample_amount_is_the_sum_of_the_frozen_group_sizes(report_fixture):
    """The column that was always `0`: `5 + 7` from the step's `stop_groups`."""
    import csv
    import io

    rows = list(csv.DictReader(io.StringIO(csv_text(report_body()))))
    amounts = sorted(row["Sample amount"] for row in rows
                     if row["Experiment sheet"] == "B201")

    assert amounts == ["0", "0", "0", "0", "12"], amounts
    assert all(row["Sample amount"] == "0" for row in rows
               if row["Experiment sheet"] == "A200"), "no step of that sheet froze groups"


@pytest.mark.django_db
def test_stop_groups_written_as_a_real_list_are_still_read(report_fixture):
    """The column is a JSONField, so both shapes exist; the decoder takes either.

    `GroupsWorker` writes `json.dumps(...)` (a JSON *string*, defect C21), but a row
    written straight through the ORM holds a real array. `decode_stop_groups` decodes the
    first once and passes the second through.
    """
    from runsheets.utilization import decode_stop_groups, sample_amount

    step = Step.objects.get(header_id=report_fixture["numeric"], previous_id=2)
    assert isinstance(step.stop_groups, str), "the write path stores a JSON string"

    Step.objects.filter(id=step.id).update(stop_groups=[{"label": "C", "size": 3}])
    step.refresh_from_db()
    assert isinstance(step.stop_groups, list), "an ORM write stores a real array"

    assert decode_stop_groups(GROUPS_A_B) == json.loads(GROUPS_A_B)
    assert decode_stop_groups(step.stop_groups) == [{"label": "C", "size": 3}]
    assert sample_amount(step.stop_groups) == 3


@pytest.mark.django_db
def test_a_row_that_cannot_be_decoded_does_not_zero_the_rows_after_it(report_fixture,
                                                                     caplog):
    """C27: one bare `except: pass` wrapped the whole loop, so row 3 killed rows 3..N.

    Now the failure is per row: the bad row is zeroed, named in the log by step id, and
    counted; every other row keeps its number. The old code hid *how many* rows it was
    hiding - the count is the point.
    """
    import logging

    sheet = report_fixture["sheet"]
    bad = make_step(sheet, 2, start=datetime(2026, 2, 7, 8, 0, tzinfo=timezone.utc),
                    stop=datetime(2026, 2, 7, 9, 0, tzinfo=timezone.utc),
                    stop_groups=json.dumps([{"label": "A"}]), **FINISHED)   # no `size`
    make_step(sheet, 3, start=datetime(2026, 2, 8, 8, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 8, 9, 0, tzinfo=timezone.utc),
              stop_groups=json.dumps([{"label": "B", "size": 4}]), **FINISHED)

    with caplog.at_level(logging.WARNING, logger="azura.runsheets"):
        rows = csv_text(report_body()).splitlines()[1:]

    sheet_rows = {row.split(",")[-1] for row in rows if row.startswith("A200,")}
    assert "4" in sheet_rows, "the row after the bad one lost its number"

    events = [record.message for record in caplog.records
              if "sample_amount" in record.message]
    assert any(f"step={bad.id}" in event for event in events), events
    assert any("rows=1 of=" in event for event in events), events


@pytest.mark.django_db
def test_no_warning_at_all_escapes_the_report(report_fixture):
    """§2: the assignment `steps['amount'].iat[index] = ...` wrote into a copy.

    The prompt asks for `SettingWithCopyWarning` escalated to an error. **That warning
    class does not exist in pandas 3.1.2** - the copy-on-write rewrite removed it - so the
    strongest available form is used instead: every warning becomes an error for the whole
    report, which subsumes the one the prompt named.
    """
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        text = csv_text(report_body())

    assert text is not None


# --------------------------------------------------------------------------------------
# 5. §3 / C29: timezone resolution.
# --------------------------------------------------------------------------------------

def test_a_two_slash_zone_survives_the_round_trip(monkeypatch):
    """§3.1: `split('/')[1]` then `area + '/' + that` rebuilds `America/Argentina`.

    **Latent, not live**: every one of the 458 entries of `shared/data.py` is
    two-segment (measured 2026-12-15), so the shipped table never triggers it. The fix is
    still right, and this is the test that catches the day somebody appends
    `America/Argentina/Buenos_Aires` to the list.
    """
    import shared.data as data
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    monkeypatch.setattr(data, "timezones",
                        list(data.timezones) + ["America/Argentina/Buenos_Aires"])

    zones = area_timezones("America")
    assert "Argentina/Buenos_Aires" in zones, zones
    assert "Argentina" not in zones, "the remainder was truncated again"

    resolved = resolve_timezone(data.globe_areas.index("America"),
                                zones.index("Argentina/Buenos_Aires"))
    assert resolved == "America/Argentina/Buenos_Aires"
    ZoneInfo(resolved)                       # a real zone, so ZoneInfo will not raise

    with pytest.raises(ZoneInfoNotFoundError):
        ZoneInfo("America/Argentina")        # what the old reconstruction produced


def test_every_shipped_entry_is_a_real_zone():
    """The table is hand-maintained, so check it against the installed tzdata."""
    from zoneinfo import ZoneInfo

    import shared.data as data

    unknown = []
    for name in data.timezones:
        try:
            ZoneInfo(name)
        except Exception as error:
            unknown.append(f"{name}: {type(error).__name__}")

    assert not unknown, unknown


def test_resolve_timezone_refuses_an_index_that_is_not_there():
    """§3.2: the old code raised a bare `IndexError` that nothing around it caught."""
    import shared.data as data

    for arguments in [(len(data.globe_areas), 0), (-1, 0), (0, len(area_timezones("Africa"))),
                      (0, -1), (None, 0), (0, None)]:
        with pytest.raises(TimezoneResolutionError):
            resolve_timezone(*arguments)


def test_the_default_globals_row_resolves_to_the_old_hardcoded_fallback():
    """`globe_area=6, timezone=0` is Europe/Amsterdam - the literal the bare `except:`
    used to fall back to, reached the honest way."""
    import shared.data as data

    assert resolve_timezone(6, 0) == FALLBACK_TIMEZONE == "Europe/Amsterdam"
    assert data.globe_areas[6] == "Europe"


@pytest.mark.django_db
def test_an_out_of_range_preference_falls_back_and_says_so(report_fixture, caplog):
    """§3.2/§3.3: a 500 becomes a logged fallback, and the report is still produced."""
    import logging

    Globals.objects.filter(pk=1).update(globe_area=42, timezone=0)

    with caplog.at_level(logging.WARNING, logger="azura.runsheets"):
        text = csv_text(report_body())

    assert text is not None
    assert any("timezone_fallback" in record.message for record in caplog.records)
    assert any("globe_area 42" in record.message for record in caplog.records)


@pytest.mark.django_db
def test_an_out_of_range_timezone_index_falls_back_too(report_fixture, caplog):
    import logging

    Globals.objects.filter(pk=1).update(globe_area=6, timezone=999)

    with caplog.at_level(logging.WARNING, logger="azura.runsheets"):
        assert csv_text(report_body()) is not None

    assert any("global timezone 999" in record.message for record in caplog.records)


@pytest.mark.django_db
def test_a_missing_globals_row_falls_back_at_info_level(report_fixture, caplog):
    """§3.3: the fallback is logged, not silent - and only `DoesNotExist` is caught."""
    import logging

    Globals.objects.all().delete()

    with caplog.at_level(logging.INFO, logger="azura.runsheets"):
        assert csv_text(report_body()) is not None

    events = [record.message for record in caplog.records
              if "timezone_fallback" in record.message]
    assert any("globals_row_missing" in event for event in events), events


@pytest.mark.django_db
def test_the_fallback_zone_comes_from_settings(report_fixture, settings, caplog):
    """§3.3: `AZURA_DEFAULT_TIMEZONE`, not a literal in the module."""
    import logging

    settings.AZURA_DEFAULT_TIMEZONE = "UTC"
    Globals.objects.all().delete()

    worker = UtilizationWorker()
    with caplog.at_level(logging.INFO, logger="azura.runsheets"):
        worker.obtain_timezone()

    assert worker.timezone_frontend == "UTC"
    assert any("timezone_fallback" in record.message for record in caplog.records)


# --------------------------------------------------------------------------------------
# 6. §5 / C28: one group-selection implementation. The parity test carries a
#    transcription of the scheduler's block *as it was before this prompt*, so the claim
#    "the two agree" is measured rather than asserted.
# --------------------------------------------------------------------------------------

MASKS = (0, 1, 5, 7, 0b11111111)


def _legacy_scheduler_selection(selection_method, selected_groups, group_count):
    """`scheduling/utils.py:899-965` before prompt 14, transcribed line for line.

    Returns the group *sizes* that survived the block - the list `steps['amount']` summed
    at line 965, and therefore what the step was scheduled for. Raises `IndexError` for a
    bitmask bit at or beyond `group_count`, exactly as the old code did; those cases are
    excluded from the parity loop and covered by the bounds test below.
    """
    import pandas as pd

    sizes = [(position + 1) * 10 for position in range(group_count)]
    groups = pd.DataFrame([sizes])
    steps = pd.DataFrame({"groups": [True], "selection_method": [selection_method],
                          "selected_groups": [selected_groups]})

    # --- lines 904-912, verbatim ---
    withoutgroupselection = steps['groups'] == False
    method_none = steps['selection_method'] == 0
    method_odd = steps['selection_method'] == 2
    method_even = steps['selection_method'] == 3

    groups.iloc[groups[withoutgroupselection].index, :] = 0        # all groups
    groups.iloc[groups[method_none].index, :] = 0                  # all groups
    groups.iloc[groups[method_odd].index, ::2] = 0                 # odd_method
    groups.iloc[groups[method_even].index, 1::2] = 0               # even_method

    # --- lines 917-959, verbatim ---
    no_steps, no_groups = len(steps), len(groups.columns)
    flags_list = [[False] * no_groups for _ in range(no_steps)]

    for i, row in steps.iterrows():
        i = int(i)
        if row['selection_method'] != 4 and row['selection_method'] != 5:
            flags_list[i] = [True] * no_groups
            continue

        binary_list = bin(row['selected_groups'])
        reverse_list = binary_list[-1:1:-1]
        for j, value in enumerate(reverse_list):
            if value == '1':
                flags_list[i][j] = True

        if row['selection_method'] == 4:
            bool_array = flags_list[i]
            first_set, first, last = False, 0, 0
            for j, value in enumerate(bool_array):
                if value and not first_set:
                    first, first_set = j, True
                elif value:
                    last = j
            if first == last:
                flags_list[i] = [False] * no_groups
            elif last < no_groups:
                for j in range(first, last):
                    flags_list[i][j] = True

    # --- lines 961-965 ---
    groups[~pd.DataFrame(flags_list)] = 0
    return groups.iloc[0].tolist()


@pytest.mark.parametrize("method", range(8))
@pytest.mark.parametrize("group_count", [1, 2, 3, 5, 8])
def test_select_group_flags_reproduces_the_scheduler(method, group_count):
    """The extracted function *is* the scheduler, for every method and mask.

    Methods 6 and 7 are in the range on purpose: `edit-step` refuses them now, but a row
    written before that guard existed still has to be read the way the scheduler reads it.
    """
    for mask in MASKS:
        if method in (4, 5) and mask.bit_length() > group_count:
            continue        # the old code raised IndexError; see the bounds test

        kept = _legacy_scheduler_selection(method, mask, group_count)
        expected = [size > 0 for size in kept]
        assert select_group_flags(method, mask, group_count) == expected, (
            f"method={method} mask={mask:08b} groups={group_count}: the scheduler kept "
            f"{kept}, the shared function says "
            f"{select_group_flags(method, mask, group_count)}")


def test_the_two_methods_where_the_old_groups_worker_was_wrong():
    """The parity flip, stated once: 2 is odd, 3 is even - the scheduler's reading.

    `create-random-headers` comments its `random.randint(1, 3)` as "all, even or odd"
    (`views/headers.py:307`), which is the *old* `GroupsWorker` reading and is wrong
    against the code that decides what gets scheduled.
    """
    assert select_group_flags(2, 0, 4) == [False, True, False, True]
    assert select_group_flags(3, 0, 4) == [True, False, True, False]
    assert select_group_flags(1, 0, 4) == [True] * 4
    assert select_group_flags(0, 0, 4) == [False] * 4      # "no samples", not "all"


def test_a_bit_beyond_the_group_count_is_ignored_instead_of_raising():
    """§5.2: `flags_list[j] = True` with `j >= len(flags_list)` was an `IndexError`.

    In `startstop-step` that was a 500 on a legitimate stop; in the scheduler it killed
    the whole run. The old behaviour is reproduced here so the difference is on the record.
    """
    with pytest.raises(IndexError):
        _legacy_scheduler_selection(5, 2 ** 40, 3)

    assert select_group_flags(5, 2 ** 40, 3) == [False, False, False]
    assert select_group_flags(4, 2 ** 40, 3) == [False, False, False]
    # a mask that is *partly* out of range keeps the bits that name a group
    assert select_group_flags(5, 0b101 | (1 << 40), 3) == [True, False, True]


@pytest.mark.django_db
def test_groups_worker_freezes_what_the_scheduler_would_schedule():
    """The stop path and the scheduler agree on every method, over real rows."""
    header = make_header(code=210, owner="opn", prefix="A", state=1)
    sizes = (10, 20, 30, 40)
    for position, size in enumerate(sizes):
        Group.objects.create(header_id=header, label=chr(65 + position), size=size)

    worker = GroupsWorker()
    mask = 0b1010

    for method in range(6):
        step = make_step(header, previous_id=method, groups=True, selection_method=method,
                         selected_groups=mask)
        frozen_text = worker.process_groups_data(step)
        frozen = json.loads(frozen_text)

        kept = [size for size in _legacy_scheduler_selection(method, mask, len(sizes)) if size]
        assert [group["size"] for group in frozen] == kept, method
        # id order, and the four keys the contract pins
        assert [group["label"] for group in frozen] == [
            chr(65 + position) for position, size in enumerate(sizes) if size in kept]
        assert all(list(group.keys()) == ["label", "description", "sample_type", "size"]
                   for group in frozen), frozen
        # and it is still the double-encoded JSON string the client expects (C21)
        assert isinstance(frozen_text, str)


@pytest.mark.django_db
def test_process_groups_data_costs_one_query_whatever_the_group_count():
    """§5.4: `groups[i].label` indexed a queryset; it fetched everything, but hid it."""
    header = make_header(code=211, owner="opn", prefix="A", state=1)
    Group.objects.bulk_create([Group(header_id=header, label=chr(65 + position), size=position)
                               for position in range(25)])
    step = make_step(header, previous_id=0, groups=True, selection_method=1)

    worker = GroupsWorker()
    worker.process_groups_data(step)                       # warm any plan cache

    with CaptureQueriesContext(connection) as context:
        frozen = json.loads(worker.process_groups_data(step))

    assert len(context) == 1, [query["sql"] for query in context]
    assert len(frozen) == 25


@pytest.mark.django_db
def test_a_step_with_groups_off_freezes_the_selection_it_was_given():
    """`GroupsWorker` is only called when `Step.groups` is true (`views/steps.py:310`).

    So the `groups = False` case never reaches it; what it does with method 1 is freeze
    every group, which is the scheduler's reading of method 1 and nothing more.
    """
    header = make_header(code=212, owner="opn", prefix="A", state=1)
    Group.objects.create(header_id=header, label="A", size=5)
    step = make_step(header, previous_id=0, groups=False, selection_method=1)

    assert json.loads(GroupsWorker().process_groups_data(step)) == [
        {"label": "A", "description": "", "sample_type": "", "size": 5}]


# --------------------------------------------------------------------------------------
# 7. §4 access control and §6/§7 cost.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_the_report_ignores_the_callers_prefix_restriction(report_fixture, resource_users,
                                                           client_for):
    """§4: **disclosed, not fixed** - a contract decision, deferred to the owner.

    `get-utilization-data` is controller-only and returns `Owner`, `Budget code` and
    `Title` for **every** finished step in the month. A session whose `res`/`acc` claims
    admit only prefix `B` still reads prefix `A`'s budget codes and owners: the reporting
    side door the prompt asks about. Restricting the rows would change the CSV for
    restricted users, so it is reported here rather than shipped.
    """
    restricted = client_for(resource_users["controller"], res=True, acc=0b010)
    response = put_report(restricted, report_body())
    text = json.loads(response.content.decode("utf-8"))

    assert response.status_code == 200
    assert "A200," in text and "BUD-1" in text, "the prefix claim is enforced - update §4"


@pytest.mark.django_db
def test_the_report_cost_is_two_queries_whatever_the_sheet_count(report_fixture):
    """§6: one merge, so the query count no longer grows with the sheet count.

    50 sheets x 100 steps = 5,000 finished steps plus the fixture's seven. **Three**
    SELECTs whatever the count: the `Globals` row the timezone comes from, the steps, and
    the headers. The old code issued the same three as well - its cost was in pandas,
    re-filtering both frames once per sheet - which is what the wall-clock measurement in
    the session log is about.
    """
    for code in range(300, 350):
        sheet = make_header(code=code, owner="opn", prefix="A", budget_code=f"BUD-{code}")
        Step.objects.bulk_create([
            Step(header_id=sheet, previous_id=position, process_category="cat",
                 process_recipe="rec", prefix="A", operator_start="opn", operator_stop="opn",
                 tool=True, tool_needed=True, operator=True, operator_needed=True,
                 start=datetime(2026, 2, 10, 8, 0, tzinfo=timezone.utc),
                 stop=datetime(2026, 2, 10, 9, 0, tzinfo=timezone.utc))
            for position in range(100)])

    assert Step.objects.count() == 5000 + 7

    worker = UtilizationWorker()
    worker.process_utilization_data(report_body())          # warm any plan cache

    with CaptureQueriesContext(connection) as context:
        text = worker.process_utilization_data(report_body())

    assert len(context) == 3, [query["sql"] for query in context]
    assert len(text.splitlines()) == 5008      # header + 5,000 + the fixture's seven
