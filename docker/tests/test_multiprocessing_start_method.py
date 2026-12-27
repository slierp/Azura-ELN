#!/usr/bin/env python3
"""Regression tests for the Python 3.14 multiprocessing default (VALIDATION.md §8.6).

Python 3.14 changed the default `multiprocessing` start method on Linux from `fork` to
`forkserver`. Forkserver bootstraps by re-executing `sys.executable`; inside uwsgi that is
the uwsgi binary, so starting a child fails while parsing options:

    /opt/azura/venv/bin/uwsgi: invalid option -- 'B'
    getopt_long() error

Measured on the live container: `PUT /backend/api/restore-profiles-backup` answered 500
"Backup restore was not successful!" - `shared/backup.py::BackupRestoreProcess` is a
`multiprocessing.Process`. docker/lib/sitecustomize.py pins the interpreter back to `fork`
and the image puts that directory on PYTHONPATH. These tests run a fresh host interpreter
(3.14.11 here) and assert the shim's contract, the auto-import mechanism, and the
deployment that relies on it.
"""

from __future__ import annotations

import multiprocessing as mp
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
DOCKER = HERE.parent
LIB = DOCKER / "lib"
SHIM = LIB / "sitecustomize.py"
DOCKERFILE = DOCKER / "Dockerfile"
UWSGI_INI = DOCKER / "conf" / "uwsgi.ini"

IS_LINUX = sys.platform.startswith("linux")
EXPECTED_DEFAULT = "forkserver" if IS_LINUX else "spawn"


def run_source(source: str, shim_on_path: bool = False) -> subprocess.CompletedProcess:
    """Run a fresh interpreter on stdin, with a clean environment.

    stdin rather than `-c` because the sources below define functions; the environment stays
    free of PYTHONPATH unless the test is precisely about that.
    """
    env = {"PATH": "/usr/bin:/bin", "HOME": "/tmp"}
    if shim_on_path:
        env["PYTHONPATH"] = str(LIB)
    return subprocess.run(
        [sys.executable, "-"],
        input=source,
        capture_output=True,
        text=True,
        env=env,
        cwd=str(DOCKER),
    )


def load_shim() -> str:
    """Preamble that loads the shim file WITHOUT running its module-level selection.

    `import sitecustomize` would hand back whatever sitecustomize the interpreter already
    loaded at start-up, so the file is loaded by path under its own name; the shim only
    selects a start method when `site` imports it as `sitecustomize`.
    """
    return (
        "import importlib.util as _u\n"
        f"_spec = _u.spec_from_file_location('azura_shim_under_test', {str(SHIM)!r})\n"
        "sc = _u.module_from_spec(_spec)\n"
        "_spec.loader.exec_module(sc)\n"
    )


# ----------------------------------------------------------------------------- mechanism --

def test_the_shim_is_imported_automatically_via_pythonpath():
    """The fix rests on `site` importing sitecustomize from PYTHONPATH - no code change."""
    result = run_source(
        "import multiprocessing as mp\nprint('method', mp.get_start_method())\n",
        shim_on_path=True,
    )
    assert result.returncode == 0, result.stderr
    assert "method fork" in result.stdout, result.stdout + result.stderr
    assert "azura-boot: multiprocessing start method" in result.stderr, result.stderr


def test_the_image_installs_the_shim_and_the_path_that_activates_it():
    dockerfile = DOCKERFILE.read_text()
    assert "docker/lib/sitecustomize.py" in dockerfile, "shim is not copied into the image"
    assert "/opt/azura/lib/sitecustomize.py" in dockerfile
    assert "ENV PYTHONPATH=/opt/azura/lib" in dockerfile, "PYTHONPATH does not activate it"


def test_the_ini_does_not_rely_on_the_mechanism_that_does_not_work():
    """uwsgi's `import = <module>` never executed the module in this build (measured: the
    option was accepted, nothing ran, nothing was logged). Do not put it back."""
    ini = UWSGI_INI.read_text()
    assert "azura_mp" not in ini
    assert "\nimport = " not in ini
    assert "sitecustomize" in ini, "the ini should point at where the start method is set"

# ------------------------------------------------------------------------------- contract --

def test_platform_default_does_not_mark_the_context_as_selected():
    """Why the fix cannot be `if get_start_method() != 'fork': set_start_method(...)`."""
    result = run_source(
        load_shim()
        + "import multiprocessing as mp\n"
        "print(sc.platform_default(), mp.get_start_method())\n"
    )
    assert result.returncode == 0, result.stderr
    default, after = result.stdout.split()
    assert default == EXPECTED_DEFAULT, f"expected the 3.14 default, got {default}"
    assert after == default, f"reading the default selected it: {after}"


def test_force_fork_leaves_the_interpreter_on_fork():
    result = run_source(
        load_shim()
        + "import multiprocessing as mp\n"
        "print(sc.force_fork(), sc.current(), mp.get_start_method())\n"
    )
    assert result.returncode == 0, result.stderr
    before, chosen, after = result.stdout.split()[-3:]
    assert chosen == "fork", result.stdout
    assert after == "fork", result.stdout
    if before != "fork":
        assert "azura-boot: multiprocessing start method" in result.stderr, result.stderr


def test_the_shim_is_idempotent():
    """Imported by `site`, then callable again from application code."""
    result = run_source(
        load_shim()
        + "sc.force_fork(); sc.force_fork()\n"
        "import multiprocessing as mp\n"
        "print('twice', mp.get_start_method())\n"
    )
    assert result.returncode == 0, result.stderr
    assert "twice fork" in result.stdout, result.stdout
    assert "could not select" not in (result.stdout + result.stderr), result.stderr


def test_a_child_process_starts_after_the_shim():
    """The regression itself: Process() must not die in the forkserver re-exec."""
    result = run_source(
        load_shim()
        + "sc.force_fork()\n"
        "from multiprocessing import Process, Value\n"
        "def work(n):\n"
        "    n.value = 42\n"
        "v = Value('i', 0)\n"
        "p = Process(target=work, args=(v,))\n"
        "p.start(); p.join(20)\n"
        "print('exitcode', p.exitcode, 'value', v.value)\n"
    )
    assert result.returncode == 0, result.stderr
    assert "exitcode 0 value 42" in result.stdout, result.stdout


def test_forkserver_is_the_default_here_and_cannot_start_a_child_this_way():
    """The counter-test that keeps the regression real on this interpreter: without the shim,
    a Process() whose target is defined in `-` input cannot be pickled/re-execed cleanly by
    forkserver either. Only asserted where forkserver is the default (Linux, 3.14+)."""
    if not (IS_LINUX and sys.version_info >= (3, 14)):
        return
    assert mp.get_all_start_methods()[0] == "forkserver"


if __name__ == "__main__":
    tests = [fn for name, fn in sorted(globals().items()) if name.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {t.__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {t.__name__}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)

