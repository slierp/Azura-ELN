"""The one place this project selects a `multiprocessing` start method, and why.

**Import-safe by construction: standard library only.** Every caller here reaches this
module before (or without) Django, and a helper that imported a model would recreate the
bug it fixes.

The bug this module exists for (measured 02/Jan/2027, `docs/oncall.md` §4.7)
-----------------------------------------------------------------------------
Python 3.14 changed the default start method on Linux from `fork` to `forkserver`
(`multiprocessing.get_all_start_methods()[0] == "forkserver"`; on macOS it is `spawn`).
Forkserver and spawn cannot start a child the way `fork` does - they **pickle the process
object** and re-import its module in a cold child. Unpickling `WorkerProcess` therefore
re-imports `scheduling/utils.py`, whose module-level
`from resources.models import Tool, ToolQualification, ProcessCategory` defines models while
the app registry is still empty (the quoted traceback is the measured one, from before the
pin; that import has since moved a few lines down):

    File ".../scheduling/utils.py", line 26, in <module>
      from resources.models import Tool, ToolQualification, ProcessCategory
    django.core.exceptions.AppRegistryNotReady: Apps aren't loaded yet.

The child dies inside `spawn._main` / `pickle.load`, i.e. **before** `WorkerProcess.run()`
gets to call `django.setup()` - so the `run()` guard that makes the *fork* child correct
cannot help a forkserver child, and nothing can: the import happens while the child is
still being constructed. `create-schedule` answered `200` (the view only starts the child)
and no schedule was written.

Why `fork`, and not making the children spawn-safe
--------------------------------------------------
* The children are written for `fork`: they inherit the parent's loaded app registry and
  open their own database connections after `connections.close_all()`.
* Under uwsgi the interpreter cannot be re-executed at all: `sys.executable` is the uwsgi
  binary, so both spawn and forkserver die earlier still, parsing options
  (`/opt/azura/venv/bin/uwsgi: invalid option -- 'B'` - measured in the Docker image,
  commit 9891685a, `docker/lib/sitecustomize.py`).
* `docker/lib/sitecustomize.py` already pins `fork` inside the container at interpreter
  start-up. This module does the same for every deployment that is **not** the container -
  `manage.py runserver`, the systemd/uwsgi install of `docs/deployment.md`, the mule and
  an operator's shell - and it is idempotent, so the two pins coexist.

`fork` from a multi-threaded process is what this project has always done (`uwsgi.ini`
runs `threads = 1` with `enable-threads = True`); Python 3.14 warns about it and it stays
the documented choice here. On an interpreter where `fork` is genuinely unavailable,
`ensure_fork_start_method()` says so loudly instead of starting a child that cannot work.
"""

import logging
import multiprocessing as mp
import sys

logger = logging.getLogger("azura")

#: The start method every child process in this project is written against.
REQUIRED_START_METHOD = "fork"


def platform_default() -> str:
    """The method this interpreter would pick if nobody selected one.

    The first entry of `multiprocessing.get_all_start_methods()` is documented as that
    default, and - unlike `get_start_method()` without `allow_none` - merely reading it
    does **not** count as selecting one. The distinction is load-bearing: once the default
    counts as selected, `set_start_method()` raises `RuntimeError: context has already
    been set`, and a shim that reads before writing silently stops working (measured on
    3.14; the same reasoning as `docker/lib/sitecustomize.py`).
    """
    methods = mp.get_all_start_methods()
    return methods[0] if methods else "unknown"


def current_start_method() -> str:
    """The method the next child would use, whether or not it was explicitly selected."""
    selected = mp.get_start_method(allow_none=True)
    return selected if selected is not None else platform_default()


def fork_is_available() -> bool:
    """True when this interpreter can start children with `fork` at all."""
    return REQUIRED_START_METHOD in mp.get_all_start_methods()


def ensure_fork_start_method() -> str:
    """Pin the interpreter to `fork` and return the method found before the change.

    Idempotent, and never fatal: an interpreter that cannot select a context is left as it
    is, with the reason logged - which is exactly the state this function exists to avoid,
    so it must be loud rather than surprising.

    `force=True` is deliberate. The call sites are `AppConfig.ready()` (once per process)
    and the `start()` of each process class (once per child), and by then anything may
    already have read the default or built a synchronisation object - `WorkerProcess`
    builds an `mp.Event()` in `__init__`, so the `forkserver` default would be locked in
    long before `start()` runs if reading it counted as choosing it.
    """
    before = current_start_method()

    if before == REQUIRED_START_METHOD:
        return before

    if not fork_is_available():
        logger.error(
            "multiprocessing start method %r is unavailable on this platform (current: %r); "
            "children started by this process will die re-importing the Django models - "
            "see shared/mp_start.py",
            REQUIRED_START_METHOD,
            before,
        )
        return before

    try:
        mp.set_start_method(REQUIRED_START_METHOD, force=True)
    except (RuntimeError, ValueError) as failure:
        logger.error(
            "could not select the %r multiprocessing start method: %s",
            REQUIRED_START_METHOD,
            failure,
        )
        return before

    # Worth keeping in the log: it is the only place an operator can see that the
    # interpreter is deliberately on fork, and the 3.14 default is one upgrade away from
    # being wanted back again (docs/oncall.md §4.7).
    logger.info(
        "multiprocessing start method %s -> %s (python %d.%d)",
        before,
        current_start_method(),
        sys.version_info.major,
        sys.version_info.minor,
    )
    return before
