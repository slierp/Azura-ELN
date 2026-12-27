"""Python start-up shim for every interpreter in the Azura container.

This file is picked up automatically: the Dockerfile puts its directory on `PYTHONPATH`
(`/opt/azura/lib`), and CPython's `site` imports `sitecustomize` at interpreter start-up -
in uwsgi's embedded interpreter too (measured in this image: master, worker and mule all
run it).

What it fixes
-------------
Python 3.14 changed the default `multiprocessing` start method on Linux from `fork` to
`forkserver`. Forkserver bootstraps by re-executing `sys.executable`, and inside uwsgi
`sys.executable` is the **uwsgi binary**, not python. Every attempt to start a child
therefore died parsing options it does not understand. Measured 2026-12-27 on the live
container (docker/VALIDATION.md §8.5):

    PUT /backend/api/restore-profiles-backup -> 500
        {"detail": "Backup restore was not successful!"}
    /opt/azura/venv/bin/uwsgi: invalid option -- 'B'
    getopt_long() error

`shared/backup.py::BackupRestoreProcess` is a `multiprocessing.Process`, so the restore
route of all three apps (`profiles`, `resources`, `runsheets`) could not start its worker;
the same re-exec is what put `resource_tracker: process died unexpectedly, relaunching`
into the stop log.

Why `fork`, and not something else
----------------------------------
`fork` is what this application has always run on - the old host (docker/old/) was
Python 3.12/3.13, where fork was the default - and the design depends on it:
`backend/docs/deployment.md` §5.1 reasons about children forked from a worker that is
later recycled by `max-requests`, and `scheduling/services.py` forks from the mule.
`spawn` re-imports the project in every child and re-execs the same uwsgi binary, so it
fails the same way. Nothing in `backend/` calls `set_start_method` (measured: `import
multiprocessing` in `shared/backup.py`, `scheduling/services.py`, `scheduling/utils.py`,
none of which chooses a context), so this restores the behaviour the code was written
against instead of inventing a new one.

Why here, and not in `conf/uwsgi.ini`
-------------------------------------
uwsgi's `import = <module>` option did not run a python module in this build - measured:
the line was accepted, the module never executed, no error was logged. `PYTHONPATH` +
`sitecustomize` covers every process that matters (the boot-time `manage.py` runs, the
uwsgi master, its workers, the mule, and an operator's `docker exec` shell, so a restore
rehearsed by hand behaves like the service).
"""

from __future__ import annotations

import multiprocessing as mp
import sys

TARGET = "fork"


def platform_default() -> str:
    """The method this interpreter would pick if nobody selected one.

    The first entry of `multiprocessing.get_all_start_methods()` is documented as that
    default, and - unlike the module-level `get_start_method()` without `allow_none` -
    merely reading it does not count as *selecting* one. The distinction matters: once the
    default counts as selected, `set_start_method()` raises "context has already been set"
    and this shim silently stops working (measured on 3.14.11).
    """
    methods = mp.get_all_start_methods()
    return methods[0] if methods else "unknown"


def current() -> str:
    """The start method that will be used, whether or not it was selected."""
    selected = mp.get_start_method(allow_none=True)
    return selected if selected is not None else platform_default()


def force_fork() -> str:
    """Pin the interpreter to `fork`; returns the method found before the change.

    Idempotent, and never fatal: an interpreter that cannot select a context keeps
    multiprocessing unusable, which is exactly the state this shim exists to avoid.
    """
    before = current()
    if before == TARGET:
        return before
    try:
        # force=True: in a plain interpreter the value already is the platform default, and
        # selecting it explicitly is the point - the choice must survive whatever imports
        # python next.
        mp.set_start_method(TARGET, force=True)
    except (RuntimeError, ValueError) as exc:
        print(
            f"azura-boot: could not select the '{TARGET}' multiprocessing start method: {exc}",
            file=sys.stderr,
            flush=True,
        )
        return before
    # A line worth keeping in the boot log: it is the only place the operator can see that
    # the interpreter is deliberately on fork, and the 3.14 default is one upgrade away from
    # being wanted back again.
    print(
        f"azura-boot: multiprocessing start method {before} -> {current()} "
        f"(python {sys.version_info.major}.{sys.version_info.minor})",
        file=sys.stderr,
        flush=True,
    )
    return before


# `site` imports this module before any application code, so selecting here is what puts the
# choice ahead of the first Process()/Pool() anywhere in the process tree. The name guard
# lets the tests load this same file without running the selection, to exercise the functions
# one at a time.
if __name__ == "sitecustomize":
    force_fork()

