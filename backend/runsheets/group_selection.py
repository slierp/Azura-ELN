"""One implementation of group selection (prompt 14 §5, defect **C28** / finding **F9**).

`Step.selection_method` and `Step.selected_groups` choose which of a sheet's groups a
step consumes. Two implementations of that choice existed and had drifted:

* `scheduling/utils.py::process_runsheets` (the vectorised copy, lines 901-962), which
  decides how much *work* a step is - its sample count drives its duration and its
  resource load; and
* `runsheets/utils.py::GroupsWorker.process_groups_data` (the per-step copy), which runs
  when a step is stopped and freezes the chosen groups into `Step.stop_groups` for the
  UI and for the utilisation report's `Sample amount` column.

They disagreed on **one** of the six methods - the parity of 2 and 3 - and the
disagreement is the opposite of the one the prompt describes. Measured 2026-12-15 by
replicating `scheduling/utils.py:904-965` in isolation over three groups of size
10/20/30 (`.tmp/scheduler_semantics.py`, reproduced as a test):

| method | scheduler: groups kept        | amount | old `GroupsWorker`      | agrees? |
|--------|-------------------------------|--------|-------------------------|---------|
| 0      | **none**                      | 0      | `[]` (none)             | yes     |
| 1      | all                           | 60     | all                     | yes     |
| 2      | **odd** positions (1, 3, 5)   | 20     | **even** positions      | **no**  |
| 3      | **even** positions (0, 2, 4)  | 40     | **odd** positions       | **no**  |
| 4      | bitmask **union** range       | -      | identical               | yes     |
| 5      | bitmask                       | -      | identical               | yes     |

Two claims in the prompt are therefore **false** and are corrected here:

* *"process_runsheets treats `selection_method == 0` as all groups"* - it does not.
  `groups.iloc[groups[method_none].index, :] = 0` (line 910) zeroes the **whole row**, so
  a method-0 step with `groups = True` computes `amount = 0`, gets `duration = 0` from
  line 994-995 and is pushed a year into the future: it is **unschedulable**. The
  `# all groups` comment on that line is wrong, and so is C28's method-0 half. Both
  implementations agreed on method 0 all along. (The unschedulable step is a scheduler
  defect, reported for prompt 16 - not changed here.)
* *"method 4 shares an off-by-one that drops the last selected group"* - half true. The
  loop is `range(first, last)`, so the range never *reaches* `last`, but it is applied on
  top of the bitmask flags rather than replacing them, so a bit set at `last` survives.
  Method 4 is the union of the two; both copies did exactly that.

**The scheduler is the ground truth** (the user's ruling, 2026-12-15, given twice - the
second time after the method-0 correction above). `select_group_flags` below is that
semantics, written once, and both call sites import it so they cannot drift again:

* `GroupsWorker.process_groups_data` (here) turns the flags into the `stop_groups` JSON -
  this is the half that changes, on methods 2 and 3;
* `scheduling/utils.py::process_runsheets` builds its per-row flag list from it - the
  half that must not change, and provably does not.

Two things the function deliberately does **not** do:

* it does not decide the `Step.groups = False` case. That is "this step consumes no
  samples at all" and the scheduler expresses it by zeroing the whole row before the
  flags are applied (`scheduling/utils.py:909`); `GroupsWorker` is only called when
  `groups` is true (`views/steps.py:310`).
* it does not "fix" the method-4 range rule or the method-0 unschedulable step. Both are
  scheduler behaviour, both are reported, and changing either changes what gets
  scheduled (prompt 16 owns that).

Bounds (§5.2): a `selected_groups` bit at or beyond the group count used to index past
the end of the flags list - an `IndexError` that killed `startstop-step` (500) and, in
the scheduler, the whole scheduling run. Bits outside the group count are now ignored.
"""

import json

from .models import Group

# ------------------------------------------------------------------------------------
# The selector domain. `Step.selection_method` is a `PositiveSmallIntegerField` and
# `edit-step` refuses anything outside 0..5 (`views/steps.py:219`), but the reader has
# to survive a row written before that guard existed: migration
# `0006_step_integrity_repairs` reports `selection_method > 5`, and the scheduler treats
# every value that is not 4 or 5 as "whatever the masking above already did", i.e. as no
# selection at all for 0. The names below are the scheduler's own (`method_none`,
# `method_odd`, `method_even`, `scheduling/utils.py:905-907`) because the scheduler is
# the ground truth - note that `create-random-headers` comments its
# `random.randint(1, 3)` as "all, even or odd", which disagrees with the scheduler on 2
# and 3 and is wrong the same way `# all groups` on line 910 is.
# ------------------------------------------------------------------------------------

SELECTION_NO_SAMPLES = 0   # no group is selected: amount 0 (and, in the scheduler, an
                           # unschedulable step - see the module docstring)
SELECTION_ALL = 1          # every group
SELECTION_ODD = 2          # positions 1, 3, 5, ... (0-based) - the scheduler's odd_method
SELECTION_EVEN = 3         # positions 0, 2, 4, ... - the scheduler's even_method
SELECTION_RANGE = 4        # the bitmask's lowest and highest bit, taken as a range
SELECTION_MASK = 5         # the bitmask, taken literally

#: The two methods whose `selected_groups` bitmask is read at all.
MASK_METHODS = (SELECTION_RANGE, SELECTION_MASK)


def select_group_flags(selection_method, selected_groups, group_count: int) -> list[bool]:
    """Which of `group_count` groups a step selects, position by position.

    Position is `Group.id` order - the ordering `Group._meta.ordering` now declares and
    that both readers ask for explicitly, because the bitmask is keyed on it
    (`docs/api/runsheets.md` §7).
    """
    if selection_method not in MASK_METHODS:
        if selection_method == SELECTION_NO_SAMPLES:
            # 0: the scheduler zeroes the whole row here (`groups.iloc[method_none]...`),
            # so a method-0 step consumes no samples at all. The `# all groups` comment on
            # that line is wrong; the measurement is in the module docstring.
            return [False] * group_count
        if selection_method == SELECTION_ODD:
            return [position % 2 == 1 for position in range(group_count)]
        if selection_method == SELECTION_EVEN:
            return [position % 2 == 0 for position in range(group_count)]

        # 1, and every value outside 0..5: the masking above never touches them, so the
        # row keeps every group. (`edit-step` refuses >5 now; a row written before that
        # guard existed is still read this way, which is what the scheduler does.)
        return [True] * group_count

    flags = [False] * group_count

    # A bitmask, and `selected_groups` can hold `None` on an ORM-written row; `bin(None)`
    # is a TypeError, which is what both old copies did with it.
    mask = int(selected_groups or 0)

    # Only the bits that name a group are read: bit `n` is group `n`, and a bit at or
    # beyond `group_count` names a group that does not exist (§5.2).
    for position in range(min(group_count, mask.bit_length())):
        if (mask >> position) & 1:
            flags[position] = True

    if selection_method != SELECTION_RANGE:
        return flags

    first_set = False
    first = 0
    last = 0

    # Find the first and the last selected group of the range.
    for position, selected in enumerate(flags):
        if selected and not first_set:
            first = position
            first_set = True
        elif selected:
            last = position

    if first == last:
        # One selected group is not a range; both copies answer "nothing".
        return [False] * group_count
    if last < group_count:
        # `range(first, last)` - the range stops short of `last`, and it is *unioned*
        # with the bitmask rather than replacing it, so a bit set at `last` survives.
        # Both old copies did exactly this; measured in the module docstring's table.
        for position in range(first, last):
            flags[position] = True

    # `last` beyond the group count: both copies left the raw bitmask in place.
    return flags


class GroupsWorker(object):
    """Freezes the groups a step consumed into `Step.stop_groups` when it is stopped."""

    def process_groups_data(self, step_instance):
        # One query, then a plain list: the old code indexed the queryset
        # (`groups[i].label`), which fetches the whole result set anyway and hides the
        # fact that it is one query. `order_by('id')` is the bitmask's own ordering.
        groups = list(Group.objects.filter(header_id=step_instance.header_id).order_by('id'))

        flags = select_group_flags(step_instance.selection_method,
                                   step_instance.selected_groups, len(groups))

        json_object = [{'label': group.label, 'description': group.description,
                        'sample_type': group.sample_type, 'size': group.size}
                       for group, selected in zip(groups, flags, strict=True) if selected]

        # A JSON *string* inside a JSONField (defect C21 / prompt 13 §1): the client
        # decodes twice. Changing the shape here changes the wire response, so it stays.
        return json.dumps(json_object)
