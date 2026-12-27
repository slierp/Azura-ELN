#!/usr/bin/env python3
"""docker/bin/firewall.sh mode semantics, and the entrypoint's refusal mapping.

prompt-2-validation.md §4 asks for three behaviours that only the shell code decides:

  * AZURA_FIREWALL=auto   refuses to start when the ruleset is impossible
                          (no CAP_NET_ADMIN, no nft);
  * AZURA_FIREWALL=on     warns and continues;
  * AZURA_FIREWALL=off    refuses unless AZURA_ALLOW_NO_FIREWALL=yes.

firewall.sh encodes the first half in its exit code (0 = installed or deliberately
disabled, 3 = could not install, 2 = bad input); entrypoint.sh turns 3 into a refusal
for auto|required and a warning for on. Two of these are testable without a container:

  * off never touches nft, so the opt-in check runs anywhere;
  * the capability path needs `nft list ruleset` to fail, which is exactly what a
    non-root host (or a container without CAP_NET_ADMIN) does - measured on the
    validation host 2026-12-27: uid 1000, nftables 1.1.6, exit 1.

The entrypoint mapping itself cannot be run here (it needs the image), so its decision
table is pinned structurally; the behaviour that feeds it is tested above.

Runnable two ways, like the sibling tests:

    python3 docker/tests/test_firewall_modes.py
    python3 -m pytest docker/tests/test_firewall_modes.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin"
FIREWALL = BIN / "firewall.sh"
ENTRYPOINT = BIN / "entrypoint.sh"


def run_firewall(mode: str, **overrides: str) -> subprocess.CompletedProcess:
    """firewall.sh with a clean AZURA_* environment plus `overrides`.

    The clean slate matters: a developer shell that happens to export AZURA_LISTEN_PORTS
    or AZURA_ALLOW_NO_FIREWALL must not change what the test asserts.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("AZURA_")}
    env.update(overrides)
    return subprocess.run(["bash", str(FIREWALL), mode], env=env,
                          capture_output=True, text=True)


# --------------------------------------------------------------------------------------
# firewall.sh, for real
# --------------------------------------------------------------------------------------

def test_off_is_refused_without_the_explicit_opt_in() -> None:
    result = run_firewall("off")
    assert result.returncode != 0, result.stdout + result.stderr
    assert "AZURA_ALLOW_NO_FIREWALL" in result.stderr, result.stderr


def test_off_is_accepted_with_the_explicit_opt_in() -> None:
    result = run_firewall("off", AZURA_ALLOW_NO_FIREWALL="yes")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "no ruleset applied" in result.stdout, result.stdout


def test_auto_exits_3_when_the_kernel_says_no() -> None:
    # Where `nft list` succeeds (a root shell, or a container with CAP_NET_ADMIN) the
    # capability path cannot be exercised from here, and the test says so instead of
    # failing for a reason it does not control.
    if subprocess.run(["nft", "list"], capture_output=True).returncode == 0:
        print("     (nft is readable here - capability path not exercisable, skipped)")
        return
    result = run_firewall("auto")
    assert result.returncode == 3, f"stdout={result.stdout!r} stderr={result.stderr!r}"
    assert "CAP_NET_ADMIN" in result.stderr or "netfilter" in result.stderr, result.stderr


def test_unknown_mode_is_an_error_not_a_silent_pass() -> None:
    result = run_firewall("nonsense")
    assert result.returncode == 2, result.returncode


# --------------------------------------------------------------------------------------
# entrypoint.sh's mapping (structural - see the module docstring)
# --------------------------------------------------------------------------------------

def test_entrypoint_refuses_auto_and_required_but_warns_on_on() -> None:
    text = ENTRYPOINT.read_text(encoding="utf-8")
    assert "AZURA_FIREWALL == auto || $AZURA_FIREWALL == required" in text, (
        "apply_firewall must refuse for auto AND required; the README firewall table, "
        "conf/azura.env.example and prompt-2-validation.md §4 all promise it")
    assert "continuing WITHOUT the in-container firewall" in text, (
        "the warn-and-continue branch for AZURA_FIREWALL=on disappeared")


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