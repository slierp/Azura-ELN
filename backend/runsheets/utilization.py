"""The utilisation report behind `get-utilization-data` (prompt 14).

Was `runsheets/utils.py::UtilizationWorker`. What changed, and why each change is safe
for a **frozen** contract whose payload is the exact CSV byte stream:

* **One merge instead of one pandas re-filter per sheet** (§6). The old loop re-filtered
  `steps_query` and `headers_query` for every header and `pd.concat`-ed the result, which
  is O(sheets x steps) in pandas. The rewrite merges once on `header_id` and restores the
  old row order explicitly (see `_ordered_by_sheet`), so `tests/golden/utilization.csv`
  is byte-identical across the rewrite.
* **`to_csv` gets an explicit `lineterminator`** (§1). With no path, `to_csv` terminates
  lines with `os.linesep`: the old Windows host emitted CRLF and this Linux host
  emits LF, so the same report differed byte-wise by machine. Pinned to LF.
* **The sample amount is computed again** (§2). `pd.read_json(stop_groups)` treats its
  argument as a *path*, so it raised `FileNotFoundError` on the first non-empty row and
  the bare `except: pass` around the whole loop zeroed every remaining row of the sheet.
  `Step.stop_groups` holds a JSON **string** (defect **C21**, prompt 13 §1), so the
  decoder is `json.loads`. Failures are now per row, typed, logged and counted.
* **The month window is half-open** (§4). `stop__lte=<last day> 23:59:59.000000` dropped
  a step ending `23:59:59.500000`; `stop__lt=<first instant of next month>` is a strict
  superset, so no row that was reported before can disappear.
* **Timezone resolution is bounds-checked and logged** (§3), through
  `shared.data.resolve_timezone` - the tables themselves moved out of `scheduling`.

What deliberately did **not** change: the column set and its order, the header line, the
`Experiment sheet` spelling (`prefix + str(code)`), the `Timedelta` rendering of
`Duration`, the empty-result answer (`None`, which the view turns into a 200 with an empty
body and no `Content-Type`), and the fact that a step *spanning* the month boundary is
reported in neither month (apportionment would change the numbers; §4 asks for a ruling).
"""

import json
import logging
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd
from django.conf import settings

from shared.data import FALLBACK_TIMEZONE, TimezoneResolutionError, resolve_timezone
from shared.models import Globals

from .models import Header, Step

logger = logging.getLogger("azura.runsheets")

#: `to_csv` with no path uses `os.linesep` (C27): CRLF on the old Windows host, LF
#: here. The CSV is contract, so the terminator is pinned instead of inherited.
CSV_LINE_TERMINATOR = "\n"

#: The ten report flags and the column each one controls. Order is irrelevant (columns
#: are dropped by name) but the mapping is the frozen part: note that the flag `code`
#: controls the **Budget code** column and `author` controls **Owner** - the names do not
#: match the payload, and that mismatch is contract.
REPORT_FLAG_COLUMNS = (
    ("category", "Category"),
    ("recipe", "Recipe"),
    ("code", "Budget code"),
    ("author", "Owner"),
    ("title", "Title"),
    ("amount", "Sample amount"),
    ("duration", "Duration"),
    ("tool", "Equipment utilization"),
    ("operator", "Operator utilization"),
)

#: The CSV columns, in the order the report has always emitted them.
REPORT_COLUMNS = ("Experiment sheet", "Category", "Recipe", "Equipment utilization",
                  "Operator utilization", "Duration", "Title", "Owner", "Budget code",
                  "Sample amount")


def decode_stop_groups(value):
    """`Step.stop_groups` decoded once, whatever shape the column happens to hold.

    The write path (`GroupsWorker.process_groups_data`) stores `json.dumps(...)`, so the
    JSONField hands back a **string** and one `json.loads` is the correct decode - not a
    re-parse of an ORM value (defect **C21**, verdict in prompt 13 §1). A row written
    directly through the ORM as a real list is accepted too, because the column is a
    JSONField and both shapes exist in the wild; `runsheets/integrity.py` does not
    normalise them.
    """
    if isinstance(value, str):
        return json.loads(value)

    return value


def sample_amount(stop_groups):
    """The sample count a step's frozen group list adds up to.

    Raises on anything that is not a list of mappings carrying a `size`: the caller turns
    that into a logged, counted failure for **that row only** (the old code turned it
    into a silent zero for every remaining row of the sheet).
    """
    payload = decode_stop_groups(stop_groups)

    if isinstance(payload, dict):        # a single group, stored as an object
        payload = [payload]
    if not isinstance(payload, list):
        raise TypeError(f"stop_groups is a {type(payload).__name__}, not a list of groups")

    total = 0
    for entry in payload:
        if not isinstance(entry, dict):
            raise TypeError(f"a stop_groups entry is a {type(entry).__name__}, not an object")
        total += entry["size"]           # KeyError -> the caller logs and counts the row

    return total
def month_window(year: int, month: int, zone: ZoneInfo) -> tuple[datetime, datetime]:
    """The report window: the whole calendar month, **half-open** at the end (§4).

    `[first instant of the month, first instant of the next month)`. The old upper bound
    was the last day at `23:59:59` with microseconds 0 and the filter was `stop__lte`, so
    a step finishing `23:59:59.500000` fell outside the month it belonged to. The new
    bound is a strict superset of the old one - nothing that was reported before can
    disappear - and the boundary is pinned by
    `tests/test_runsheets_utilization.py::test_a_step_ending_at_the_month_boundary`.

    A step that *spans* the boundary is still reported in neither month: apportioning it
    would change every number in the report and is a decision, not a repair (§4).
    """
    start = datetime(year, month, 1, 0, 0, 0, 0, zone)

    if month == 12:
        return start, datetime(year + 1, 1, 1, 0, 0, 0, 0, zone)

    return start, datetime(year, month + 1, 1, 0, 0, 0, 0, zone)


def _ordered_by_sheet(frame: pd.DataFrame) -> pd.DataFrame:
    """Restore the row order the per-sheet loop produced, without the loop.

    The old code walked `steps_query['header_id'].unique()` - the headers in order of
    first appearance in the start-ordered step list - and concatenated one slice per
    sheet. A single merge keeps the start order *globally*, which interleaves sheets that
    run at the same time. Sorting stably on the first-appearance index reproduces the old
    order exactly (sheet order first, start order inside a sheet) and is what makes the
    golden CSV byte-identical across the rewrite.
    """
    appearance = {header_id: position
                  for position, header_id in enumerate(frame['header_id'].unique())}

    return (frame
            .assign(_sheet_order=frame['header_id'].map(appearance))
            .sort_values('_sheet_order', kind='stable')
            .drop(columns=['_sheet_order'])
            .reset_index(drop=True))


def _is_absent(stop_groups) -> bool:
    """Does this cell mean "no groups were frozen"?

    Three shapes reach here and only the first two are falsy: `None` (the column is
    nullable), `""` (what an ORM-written empty cell looks like) and **pandas' missing
    marker** - a `StringDtype` column hands back `float('nan')` for a missing value, and
    `nan` is *truthy*, so `if not stop_groups` lets it through. That is exactly how the
    old code reached `pd.read_json(nan)`, raised, and was swallowed by the bare `except:`.
    """
    if stop_groups is None:
        return True
    if isinstance(stop_groups, float) and stop_groups != stop_groups:   # NaN
        return True

    return not stop_groups


def _sample_amounts(frame: pd.DataFrame) -> tuple[list, int]:
    """The `Sample amount` of every row, plus how many rows could not be read.

    One `try` **per row** with a typed exception (C27): the old code wrapped the whole
    loop in a bare `except: pass`, so one unreadable row silently zeroed every row after
    it in the same sheet - a report that understates sample volume with no error and no
    log, feeding utilisation and cost reporting. A row that fails is zeroed *and named in
    the log*, and the count is reported once per run.
    """
    amounts = []
    failed = 0

    for step_id, stop_groups in zip(frame["id"], frame["stop_groups"], strict=True):
        if _is_absent(stop_groups):               # None, "" or pandas' NaN: no groups
            amounts.append(0)
            continue

        try:
            amounts.append(sample_amount(stop_groups))
        except (TypeError, ValueError, KeyError) as error:
            failed += 1
            logger.warning("utilisation event=sample_amount_undecodable step=%s detail=%s: %s",
                           step_id, type(error).__name__, error)
            amounts.append(0)

    if failed:
        logger.warning("utilisation event=sample_amount_failures rows=%s of=%s",
                       failed, len(frame))

    return amounts, failed


class UtilizationWorker(object):
    """Builds the monthly utilisation CSV. State: `timezone_frontend` only."""

    def process_utilization_data(self, form_data):
        """The CSV text for one month, or `None` when the month has no finished step.

        `form_data` is the **validated** request (`UtilizationRequestSerializer`); the
        twelve keys are read directly here because the view has already proved they exist
        and are of the right type - a missing key used to be a `KeyError` outside any
        handler, i.e. an HTML 500.
        """
        self.obtain_timezone()
        zone = ZoneInfo(self.timezone_frontend)
        start, stop_exclusive = month_window(form_data['year'], form_data['month'], zone)

        # Only finished steps: both operator stamps are `NOT NULL` CharFields
        # (`models.py:74-75`), so `__exact=''` cannot miss a NULL row (§4).
        query = (Step.objects
                 .exclude(operator_start__exact='')
                 .exclude(operator_stop__exact='')
                 .filter(start__gte=start)
                 .filter(stop__lt=stop_exclusive)
                 .order_by('start')
                 .values('id', 'header_id', 'process_category', 'process_recipe', 'start',
                         'stop', 'tool', 'tool_needed', 'operator', 'operator_needed',
                         'stop_groups'))

        steps = pd.DataFrame(list(query))

        if not len(steps):
            return None

        headers = pd.DataFrame(list(Header.objects
                                    .filter(id__in=steps['header_id'].unique())
                                    .values('id', 'code', 'prefix', 'name', 'title',
                                            'budget_code')))

        # `sheet_id` only so the merge does not collide with the step's own `id`, which
        # the sample-amount loop needs to name a failing row in the log.
        headers = headers.rename(columns={'id': 'sheet_id'})

        # One merge on `header_id` instead of two pandas re-filters per sheet (§6).
        merged = steps.merge(headers, left_on='header_id', right_on='sheet_id', how='inner',
                             sort=False)

        if len(merged) != len(steps):
            # An inner merge can only lose a row whose sheet disappeared between the two
            # queries. Say so: a report that silently drops runs is the defect this prompt
            # is about, in a new place.
            logger.warning("utilisation event=steps_without_sheet lost=%s of=%s",
                           len(steps) - len(merged), len(steps))
            if not len(merged):
                return None

        merged = _ordered_by_sheet(merged)

        amounts, _ = _sample_amounts(merged)

        # `Sample amount` renders as an integer column whenever every count is a whole
        # number, which is the only shape the schema can produce (`Group.size` is a
        # `PositiveSmallIntegerField`). A fractional size would widen the column and
        # render "12.0", so the two cases are named here instead of left to inference.
        if all(isinstance(amount, int) for amount in amounts):
            amount_column = pd.Series(amounts, dtype='int64')
        else:
            amount_column = pd.Series([float(amount) for amount in amounts], dtype='float64')

        report = pd.DataFrame({
            'Experiment sheet': merged['prefix'] + merged['code'].map(str),
            'Category': merged['process_category'],
            'Recipe': merged['process_recipe'],
            'Equipment utilization': merged['tool'] & merged['tool_needed'],
            'Operator utilization': merged['operator'] & merged['operator_needed'],
            'Duration': merged['stop'] - merged['start'],
            'Title': merged['title'],
            'Owner': merged['name'],
            'Budget code': merged['budget_code'],
            'Sample amount': amount_column,
        })

        if not form_data['include_all']:
            drop_columns = [column for flag, column in REPORT_FLAG_COLUMNS
                            if not form_data[flag]]
            report = report.drop(columns=drop_columns)

        return report.to_csv(index=False, lineterminator=CSV_LINE_TERMINATOR)

    def obtain_timezone(self) -> None:
        """The frontend timezone the window is computed in, or the configured fallback.

        Three repairs over the old copy (§3), all of which used to end in a 500 or in a
        silently shifted report:

        * `Globals` missing → the fallback, **logged**. The old bare `except:` also caught
          a database outage and answered as if the row simply did not exist; only
          `DoesNotExist` is caught now, so an outage is a 500 like any other.
        * an index outside the table → `TimezoneResolutionError` → the fallback, logged.
          The old code raised a bare `IndexError` that nothing around it caught.
        * a resolved name that is not a zone on this host → the fallback, logged, naming
          the zone. `ZoneInfo` would otherwise raise inside the window construction.

        The fallback is `settings.AZURA_DEFAULT_TIMEZONE` (default
        `shared.data.FALLBACK_TIMEZONE`), not a literal in this module (§3.3).
        """
        fallback = getattr(settings, "AZURA_DEFAULT_TIMEZONE", FALLBACK_TIMEZONE)

        try:
            global_settings = Globals.objects.get(pk=1)
        except Globals.DoesNotExist:
            logger.info("utilisation event=timezone_fallback reason=globals_row_missing "
                        "zone=%s", fallback)
            self.timezone_frontend = fallback
            return

        try:
            zone = resolve_timezone(global_settings.globe_area, global_settings.timezone)
            ZoneInfo(zone)
        except (TimezoneResolutionError, ZoneInfoNotFoundError, ValueError) as error:
            logger.warning("utilisation event=timezone_fallback reason=unresolvable "
                           "detail=%s zone=%s", error, fallback)
            self.timezone_frontend = fallback
            return

        self.timezone_frontend = zone