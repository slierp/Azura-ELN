#!/usr/bin/env python
"""Runner of the multiprocessing pin probe (asserted by test_multiprocessing_start_method.py).

    python tests/_mp_start_probe.py --pin       # select `fork` via shared.mp_start first
    python tests/_mp_start_probe.py --no-pin    # leave the interpreter on its own default

Prints one token per line, so the assertions read as facts rather than exit codes:

    PLATFORM_DEFAULT <method>    this interpreter's default (3.14 on Linux: forkserver)
    METHOD_BEFORE    <method>    selected after django.setup(): `fork` means
                                 `SharedConfig.ready()` pinned it, which is the fix
    PINNED           <yes|no>
    METHOD_AFTER     <method>    the method the child is actually started with
    CHILD_EXITCODE   <n>         exit code of the ProbeProcess child

`--no-pin` therefore does not mean "unpatched code" - the app config has already pinned
`fork` by the time this runs. It resets the selection to "nobody chose"
(`set_start_method(None, force=True)`), which is what the interpreter was on before this
project had a say, i.e. the 02/Jan/2027 situation.

`django.setup()` populates the app registry without opening a connection, so the probe
needs no database - the failure mode under test happens at unpickle time, before any query.
"""

import multiprocessing as mp
import os
import pathlib
import sys
from importlib import import_module

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings.test")


def main(argv: list[str]) -> int:
    pin = "--pin" in argv

    import django

    django.setup()

    # Imported by name on purpose: the helper module lives next to this file (sys.path
    # above) and is not a package member, while `tests/test_dependencies.py` reads a bare
    # `from _mp_start_probe_child import ...` as a third-party import root. Importing it
    # here - after `django.setup()`, so the parent has a registry - is also what lets a
    # pickling start method resolve the class by name in the child.
    probe_child = import_module("_mp_start_probe_child")

    print(f"PLATFORM_DEFAULT {mp.get_all_start_methods()[0]}", flush=True)
    print(f"METHOD_BEFORE {mp.get_start_method(allow_none=True)}", flush=True)

    if pin:
        from shared import mp_start

        mp_start.ensure_fork_start_method()
    else:
        # Undo what `SharedConfig.ready()` selected, so the child runs on the interpreter's
        # own default - the state that produced the 02/Jan/2027 traceback.
        mp.set_start_method(None, force=True)

    print(f"PINNED {'yes' if pin else 'no'}", flush=True)
    print(f"METHOD_AFTER {mp.get_start_method()}", flush=True)

    child = probe_child.ProbeProcess()
    child.start()
    child.join(120)
    print(f"CHILD_EXITCODE {child.exitcode}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
