"""Cross-process mutual exclusion for scheduling runs (prompt 15 §3; defects C16, C17).

Why this module exists
----------------------

There are two schedulable processes in a deployment and up to five of them at once:
the uwsgi workers (`processes = 4` in `uwsgi/uwsgi.ini`) each hold a module-level
`WorkerProcess` that `create-schedule`/`update-schedule` can start, and the uwsgi
**mule** (`mule = scheduling.mule:run`) runs an `UpdateProcess` on a cron schedule.
None of them could see any of the others: `is_alive()` is per-object, the cache is
`LocMemCache` (per-process - `backend/settings/base.py` says so in as many words),
and nothing in the repo took a `select_for_update`, `pg_advisory_lock` or
`cache.add()` lock (measured for prompt 15 §3). A mule update firing while staff
clicked `create-schedule` on another worker meant two `run_scheduling()` passes over
the same rows.

Why a PostgreSQL advisory lock
------------------------------

* The database is the only component every process already shares - no new runtime
  dependency (Celery / django-tasks stay a *proposal*, per the prompt).
* `pg_try_advisory_lock` is non-blocking, so a second invocation **fails fast**
  instead of queueing behind the first.
* Session-level advisory locks release themselves when the holding connection dies:
  a `--harakiri` kill, an OOM or a crash leaves **no stale lock** to clear, which a
  lock *table* row would.
* `cache.add()` with a TTL was the prompt's alternative and is disqualified: the
  configured backend is per-process (and even a shared backend would need the TTL
  tuned between "longer than a run" and "short after a crash").

The lock is taken on a **dedicated psycopg connection**, not on Django's: the run
calls `django.db.connections.close_all()` at its start (and the mule calls it too),
which would drop a lock held on a Django-managed connection. The dedicated
connection is immune to that and to the fork: the child opens its own after the
fork, the parent's probe connection is closed before it returns.

Failure policy (deliberate asymmetry)
-------------------------------------

* `try_acquire_scheduler_lock()` - used by the child that is about to do the work -
  is **fail-closed**: if the lock cannot be acquired *or the database cannot be
  reached*, no run happens and the caller logs why. A schedule written without
  exclusivity is worse than a schedule written ten minutes later.
* `scheduler_run_in_progress()` - used by the views purely to fail fast - is
  **fail-open**: a database error here degrades to today's behaviour (start the
  child, let the child's fail-closed lock decide) instead of turning a transient
  blip into a refused request.
"""

import logging

import psycopg
from django.conf import settings

logger = logging.getLogger("azura.scheduling")

#: Arbitrary but stable 64-bit key for the advisory lock. Not a UUID and not derived
#: from anything editable: it only has to be unique among the lock users of this
#: database cluster, and there is exactly one - the scheduler.
SCHEDULING_LOCK_KEY = 741001

#: Message the child writes to `SchedulingEventLog` when it had to skip a run.
SKIPPED_RUN_MESSAGE = "Skipped: another scheduling run holds the scheduler lock"


def _dedicated_connection():
    """A psycopg connection of our own, outside Django's connection lifecycle.

    `DATABASES['default']` holds plain strings (`backend/settings/base.py`); an empty
    `PORT` means "server default", which is what psycopg does with `None`.
    """
    database = settings.DATABASES["default"]
    return psycopg.connect(
        host=database.get("HOST") or None,
        port=int(database["PORT"]) if database.get("PORT") else None,
        user=database.get("USER") or None,
        password=database.get("PASSWORD") or None,
        dbname=database["NAME"],
        autocommit=True,
    )


def try_acquire_scheduler_lock():
    """Try to take the scheduler lock; return the held connection, or `None`.

    `None` means "do not run": either another process holds the lock, or the
    database could not be reached (fail-closed - see the module docstring).
    The caller **must** hand the returned connection to `release_scheduler_lock()`
    in a `finally:` block.
    """
    try:
        connection = _dedicated_connection()
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", (SCHEDULING_LOCK_KEY,))
            acquired = cursor.fetchone()[0]
    except psycopg.Error:
        logger.exception("scheduler lock: could not reach the database; refusing to run "
                         "without mutual exclusion")
        return None

    if not acquired:
        connection.close()
        return None

    return connection


def release_scheduler_lock(connection) -> None:
    """Unlock and close. Never raises: a failed release still closes the connection,
    and a dead connection has already released the lock server-side."""
    if connection is None:
        return
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", (SCHEDULING_LOCK_KEY,))
    except psycopg.Error:
        logger.warning("scheduler lock: unlock failed; closing the connection anyway",
                       exc_info=True)
    finally:
        try:
            connection.close()
        except psycopg.Error:
            pass


def scheduler_run_in_progress() -> bool:
    """Fail-fast probe for the views: is any scheduler run happening right now?

    Takes the lock on a throwaway connection and releases it by closing: if the
    take succeeded, nothing was running and the close gives the lock straight
    back; if the take failed, someone else holds it. A database error answers
    `False` (fail-open): the view then starts the child, and the child's own
    fail-closed acquisition is the authority.
    """
    try:
        connection = _dedicated_connection()
    except psycopg.Error:
        logger.warning("scheduler lock probe: database unreachable; assuming idle",
                       exc_info=True)
        return False

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", (SCHEDULING_LOCK_KEY,))
            return not cursor.fetchone()[0]
    finally:
        # Closing the session releases the lock if this probe happened to take it.
        try:
            connection.close()
        except psycopg.Error:
            pass