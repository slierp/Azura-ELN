#!/usr/bin/env python3
"""docker/bin/entrypoint.sh's bootstrap order on a fresh database.

Measured 2026-12-27 (VALIDATION.md §2.5): the first live boot died in a restart
loop because `manage migrate` runs system checks (requires_system_checks =
"__all__") and azura.E001 (backend/checks.py) fails while the DatabaseCache
table is missing - and `createcachetable` is the only thing that creates it.
The docs' order (deployment.md §11: migrate, then createcachetable) works only
on an existing database; the entrypoint now runs createcachetable first.

This test pins that order for real, not structurally: it extracts
run_migrations() from entrypoint.sh and runs it under bash with a stubbed
manage() that records the calls.

Runnable two ways, like the sibling tests:

    python3 docker/tests/test_boot_order.py
    python3 -m pytest docker/tests/test_boot_order.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ENTRYPOINT = Path(__file__).resolve().parent.parent / "bin" / "entrypoint.sh"

# The function, extracted verbatim from the script under test - if the name or
# the brace style ever change, the extraction fails here rather than the test
# silently pinning nothing.
_FUNCTION = re.compile(r"^run_migrations\(\) \{.*?^\}", re.M | re.S)

def run_boot(auto_migrate: str = "on") -> subprocess.CompletedProcess:
    match = _FUNCTION.search(ENTRYPOINT.read_text(encoding="utf-8"))
    assert match, "run_migrations() not found in entrypoint.sh - the harness broke"
    # Plain concatenation, not .format(): the extracted function body is full of
    # bash braces that a format string would try to interpret.
    script = (
        "set -u\n"
        "log() { :; }\n"
        "warn() { :; }\n"
        'die() { echo "DIE: $*" >&2; exit 1; }\n'
        'manage() { echo "MANAGE $*"; }\n'
        f'AZURA_AUTO_MIGRATE="{auto_migrate}"\n'
        f"{match.group(0)}\n"
        "run_migrations\n"
    )
    return subprocess.run(["bash", "-"], input=script, capture_output=True, text=True)


# --------------------------------------------------------------------------------------
# The order, for real
# --------------------------------------------------------------------------------------

def test_cache_table_is_created_before_migrate_on_a_fresh_database() -> None:
    result = run_boot("on")
    assert result.returncode == 0, result.stderr
    calls = result.stdout.splitlines()
    assert calls == ["MANAGE createcachetable", "MANAGE migrate --noinput"], (
        "run_migrations must create the cache table BEFORE migrate: azura.E001 "
        "fails `migrate`'s system checks while the table is missing, so the docs' "
        "order deadlocks a fresh database (VALIDATION.md §2.5, measured 2026-12-27)")


def test_auto_migrate_off_runs_neither_command() -> None:
    result = run_boot("off")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "", (
        f"AZURA_AUTO_MIGRATE=off must not touch the database, got {result.stdout!r}")


def main() -> int:
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    failures = 0
    for test in tests:
        try:
            test()
        except AssertionError as error:
            failures += 1
            print(f"FAIL {test.__name__}: {error}")
        except Exception as error:  # noqa: BLE001 - a crash is a failure, not a skip
            failures += 1
            print(f"ERROR {test.__name__}: {type(error).__name__}: {error}")
        else:
            print(f"ok   {test.__name__}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())