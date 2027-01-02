"""Regression tests for the Python 3.14 `multiprocessing` default (docs/oncall.md §4.7).

Python 3.14 changed the default start method on Linux from `fork` to `forkserver`. That
method pickles the process object and re-imports its module in a cold child, so starting
`WorkerProcess` re-imports `scheduling/utils.py`, whose module-level model imports raise
`AppRegistryNotReady` before `run()` can call `django.setup()`. Measured on 02/Jan/2027:
`PUT /api/create-schedule` answered `200 0` and no schedule was written, because the view
only starts the child, and the child died inside `pickle.load`.

`shared/mp_start.py` pins the interpreter back to `fork` - once per process in
`SharedConfig.ready()`, and once per child in the `start()` of every process class this
project owns. The Docker image does the same at interpreter start-up
(`docker/lib/sitecustomize.py`, commit 9891685a); these tests cover the code, that shim
covers the container.

The subprocess probes are deliberate: the start method is process-global state, so
selecting it must not happen inside the pytest session - the same reason
`tests/test_settings.py` probes in subprocesses. The last test is the exception, and the
point: it starts a real child against a real database and reads the schedule back.
"""

import ast
import multiprocessing as mp
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parent.parent
PROBE = REPO / "tests" / "_mp_start_probe.py"

#: What this interpreter would use if nobody selected a method. Reading it through
#: `get_all_start_methods()` does not count as selecting one (shared/mp_start.py).
PLATFORM_DEFAULT = mp.get_all_start_methods()[0]

#: True where the pin actually changes something (Linux on Python 3.14+).
PIN_CHANGES_SOMETHING = PLATFORM_DEFAULT != "fork"


def _clean_env(**extra: str) -> dict[str, str]:
    """The caller's environment without `AZURA_*` overrides, as `tests/test_settings.py` does."""
    env = os.environ.copy()
    for key in [name for name in env if name.startswith("AZURA_")]:
        del env[key]
    env["DJANGO_SETTINGS_MODULE"] = "backend.settings.test"
    env.update(extra)
    return env


def _run_python(code: str, env: dict[str, str] | None = None, timeout: int = 180) -> subprocess.CompletedProcess[str]:
    """Run `code` in a fresh interpreter from the repo root (cwd is sys.path[0] for `-c`)."""
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO),
        env=env if env is not None else _clean_env(),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _run_probe(pin: bool, timeout: int = 300) -> subprocess.CompletedProcess[str]:
    """Run the child probe with or without the pin, and hand back its tokens."""
    return subprocess.run(
        [sys.executable, str(PROBE), "--pin" if pin else "--no-pin"],
        cwd=str(REPO),
        env=_clean_env(),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _tokens(result: subprocess.CompletedProcess[str]) -> dict[str, str]:
    """The probe's `TOKEN value` lines as a mapping."""
    return {line.split()[0]: line.split()[1] for line in result.stdout.splitlines() if len(line.split()) == 2}


def _method(tree: ast.Module, class_name: str, method_name: str) -> ast.FunctionDef | None:
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == method_name:
                    return item
    return None


def _calls_to(node: ast.AST, attribute: str) -> list[int]:
    """Line numbers of `<something>.<attribute>(...)` calls inside `node`."""
    return [
        call.lineno
        for call in ast.walk(node)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == attribute
    ]


# ---------------------------------------------------------------------------- the helper --


def test_the_pin_helper_imports_only_the_standard_library() -> None:
    """A helper that needed Django would recreate the bug it fixes."""
    tree = ast.parse((REPO / "shared" / "mp_start.py").read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    assert roots <= {"logging", "multiprocessing", "sys"}, f"mp_start gained an import: {sorted(roots)}"


def test_the_pin_helper_is_importable_without_django() -> None:
    """`shared/mp_start.py` must be usable before - or instead of - Django."""
    env = _clean_env()
    env.pop("DJANGO_SETTINGS_MODULE", None)
    result = _run_python("import shared.mp_start as m\nprint(m.current_start_method())\n", env=env)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() in {"fork", "forkserver", "spawn"}, result.stdout + result.stderr


_SELECT_CODE = """
import multiprocessing as mp
import shared.mp_start as m

before = m.ensure_fork_start_method()
print(before, m.current_start_method(), mp.get_start_method())
"""


def test_the_pin_selects_fork() -> None:
    result = _run_python(_SELECT_CODE)
    assert result.returncode == 0, result.stderr
    before, chosen, active = result.stdout.split()[-3:]
    assert before == PLATFORM_DEFAULT, result.stdout
    assert (chosen, active) == ("fork", "fork"), f"children would still start with {active!r}: {result.stdout}"


def test_the_pin_survives_a_context_selected_by_a_read() -> None:
    """Why `force=True`: reading the default counts as selecting it, and an unforced
    `set_start_method()` then refuses - which is how such a shim silently stops working."""
    code = """
import multiprocessing as mp
mp.get_start_method()  # marks the platform default as selected
import shared.mp_start as m
try:
    mp.set_start_method("fork")
except RuntimeError as failure:
    print("UNFORCED_REFUSED", type(failure).__name__)
m.ensure_fork_start_method()
print("AFTER", m.current_start_method())
"""
    result = _run_python(code)
    assert result.returncode == 0, result.stderr
    assert "AFTER fork" in result.stdout, result.stdout + result.stderr
    if PIN_CHANGES_SOMETHING:
        assert "UNFORCED_REFUSED" in result.stdout, f"the unforced refusal vanished: {result.stdout}"


def test_the_pin_is_idempotent() -> None:
    """Called by `ready()` and again by every `start()`; the second call must be quiet."""
    code = """
import shared.mp_start as m
first = m.ensure_fork_start_method()
second = m.ensure_fork_start_method()
print(first, second, m.current_start_method())
"""
    result = _run_python(code)
    assert result.returncode == 0, result.stderr
    first, second, current = result.stdout.split()[-3:]
    assert first == PLATFORM_DEFAULT, result.stdout
    assert (second, current) == ("fork", "fork"), result.stdout


# ------------------------------------------------------------------- the real child process --


def test_a_registry_needing_child_starts_after_the_pin() -> None:
    """The regression itself: a child whose module imports Django models must run."""
    result = _run_probe(pin=True)
    tokens = _tokens(result)
    assert result.returncode == 0, result.stdout + result.stderr
    assert tokens.get("METHOD_AFTER") == "fork", f"child started with {tokens}: {result.stderr}"
    assert tokens.get("CHILD_EXITCODE") == "0", f"the child died: {result.stdout}\n{result.stderr}"
    assert "CHILD_OK registry=True" in result.stdout, result.stdout


def test_without_the_pin_the_child_dies_reimporting_the_models() -> None:
    """The counter-test that keeps the regression real here: handed back to the 3.14
    default, the same child dies with `AppRegistryNotReady`, exactly as reported."""
    if not PIN_CHANGES_SOMETHING:
        # An interpreter that already defaults to fork cannot show the failure; do not
        # pretend it did (the guard style of docker/tests/test_multiprocessing_start_method.py).
        return
    result = _run_probe(pin=False)
    combined = result.stdout + result.stderr
    tokens = _tokens(result)
    assert tokens.get("METHOD_AFTER") == PLATFORM_DEFAULT, combined
    assert tokens.get("CHILD_EXITCODE") not in (None, "0"), f"the child survived unpinned: {combined}"
    assert "AppRegistryNotReady" in combined, f"the child died for another reason: {combined}"
    assert "CHILD_OK" not in combined, combined


def test_django_startup_already_pins_the_start_method() -> None:
    """`SharedConfig.ready()` runs before any `start()`: a fresh Django process sees `fork`
    selected even when the interpreter's own default is `forkserver`."""
    result = _run_probe(pin=False)
    tokens = _tokens(result)
    assert result.returncode == 0, result.stdout + result.stderr
    expected = "fork" if PIN_CHANGES_SOMETHING else PLATFORM_DEFAULT
    assert tokens.get("METHOD_BEFORE") == expected, f"ready() did not pin: {result.stdout}"


# ---------------------------------------------------------------------------- the wiring --


def test_the_child_classes_pin_before_starting() -> None:
    """`WorkerProcess` and `BackupRestoreProcess` select `fork` before delegating to
    `mp.Process.start`; a reordering would silently make the pin useless."""
    for rel, class_name in [("scheduling/utils.py", "WorkerProcess"), ("shared/backup.py", "BackupRestoreProcess")]:
        tree = ast.parse((REPO / rel).read_text(encoding="utf-8"))
        start = _method(tree, class_name, "start")
        assert start is not None, f"{class_name}.start is gone from {rel}"
        pins = _calls_to(start, "ensure_fork_start_method")
        delegates = _calls_to(start, "start")
        assert pins, f"{rel}: {class_name}.start() no longer pins the start method"
        assert delegates, f"{rel}: {class_name}.start() no longer starts the process"
        assert min(pins) < min(delegates), f"{rel}: {class_name}.start() pins after starting the child"


def test_the_updater_inherits_the_worker_pin() -> None:
    """`UpdateProcess` (the recurring updater and `update-schedule`) must keep inheriting
    the pin from `WorkerProcess`; an override here would drop it silently."""
    tree = ast.parse((REPO / "scheduling" / "services.py").read_text(encoding="utf-8"))
    updater = next(node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and node.name == "UpdateProcess")
    shadowed = [item.name for item in updater.body if isinstance(item, ast.FunctionDef) and item.name == "start"]
    assert not shadowed, "UpdateProcess now shadows WorkerProcess.start - it must pin there too"


def test_the_shared_app_config_pins_at_startup() -> None:
    """Every Django process pins once at app-loading, before any child could be started."""
    tree = ast.parse((REPO / "shared" / "apps.py").read_text(encoding="utf-8"))
    ready = _method(tree, "SharedConfig", "ready")
    assert ready is not None, "SharedConfig.ready is gone"
    assert _calls_to(ready, "ensure_fork_start_method"), "ready() no longer pins the start method"


def test_starting_a_child_routes_through_the_pin(monkeypatch: Any) -> None:
    """Behavioural twin of the AST guards: starting either scheduler process goes through
    the pin, without starting a real child or touching a database."""
    from shared import mp_start

    pins: list[str] = []

    def fake_pin() -> str:
        pins.append("pin")
        return "fork"

    monkeypatch.setattr(mp_start, "ensure_fork_start_method", fake_pin)

    started: list[str] = []
    monkeypatch.setattr(mp.Process, "start", lambda self, *args, **kwargs: started.append(self.name))

    from scheduling.services import UpdateProcess
    from scheduling.utils import WorkerProcess

    WorkerProcess().start()
    UpdateProcess().start()

    assert pins == ["pin", "pin"], f"children started without pinning: {started}"
    assert started == ["WorkerProcess", "UpdateProcess"], started


# ---------------------------------------------------------------------------------------
# The end of the chain. Every guard above is about a choice; this one is about the result,
# because the reported symptom ("200 and nothing scheduled") was only visible in the rows.
# ---------------------------------------------------------------------------------------


def _item_times(model: Any) -> list[tuple[int, str]]:
    """(sheet code, start) of every stored item of one model, in a comparable order."""
    return sorted(
        (code, start.isoformat()) for code, start in model.objects.values_list("step_id__header_id__code", "start")
    )


@pytest.mark.django_db(transaction=True)
def test_a_started_child_actually_writes_the_schedule(scheduling_fixture: Any) -> None:
    """Start a real child for real, against the real database, and read its rows back.

    `transaction=True` for the reason pinned in `tests/test_scheduling_worker.py`: the
    scheduler commits on its own connection, so only a non-wrapped test can see the rows.
    After the child exits, the parent has to drop the connection it shares with it:
    `run_scheduling()` opens with `django.db.connections.close_all()`, and under `fork`
    that socket *is* the parent's session - closing it server-side ends both.
    """
    from django.db import connections

    from scheduling.models import ToolItem, WaitItem
    from scheduling.utils import WorkerProcess

    fx = scheduling_fixture
    assert ToolItem.objects.count() == 0

    worker = WorkerProcess({"selected_ids": list(fx["selected_ids"])})
    worker.start()
    worker.join(180)
    assert worker.exitcode == 0, f"the started child did not finish cleanly: exitcode={worker.exitcode}"

    connections.close_all()

    assert _item_times(ToolItem) == [
        (101, "2026-01-15T08:00:00+00:00"),
        (101, "2026-01-15T08:30:00+00:00"),
        (102, "2026-01-15T08:30:00+00:00"),
    ]
    assert _item_times(WaitItem) == [
        (101, "2026-01-15T09:00:00+00:00"),
        (102, "2026-01-15T09:00:00+00:00"),
    ]
