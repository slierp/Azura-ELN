"""Specific exception types for the scheduling worker (prompt 16 §8).

The worker used to raise bare `Exception` for every failure the caller could
anticipate - "no intervals", "no steps", initialization errors - so a caller
could only stringify the message into `SchedulingEventLog` and report a
generic failure. Each type below keeps the **exact message string** the old
bare `Exception` carried, so the event-log text is unchanged; what changes is
that a caller can now catch `NoStepsToScheduleError` without matching on
strings. `run()`/`run_update()` still catch the broad `Exception` and log it,
which keeps today's behaviour for everything not listed here.
"""


class SchedulingError(Exception):
    """Base class for every anticipated scheduling failure."""


class SchedulerInitializationError(SchedulingError):
    """The worker could not be initialized (timezone, settings row, bad knob)."""


class NoTimeIntervalsError(SchedulingError):
    """`create_intervals` produced no intervals to schedule over."""


class NoStepsToScheduleError(SchedulingError):
    """No steps of the selected runsheets are schedulable."""


class ScheduleItemWriteError(SchedulingError):
    """A computed schedule failed serializer validation and was not written."""
