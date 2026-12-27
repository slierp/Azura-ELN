#!/usr/bin/env python3
"""docker/bin/entrypoint.sh's tls_mode(): the certificate file set it demands.

Measured 2026-12-27 (VALIDATION.md §2.10): the rendered azura-tls.conf loads
chain.pem at nginx startup (ssl_trusted_certificate, OCSP stapling verification),
but tls_mode only checked fullchain.pem + privkey.pem - a hand-copied certificate
with those two passed the entrypoint and then crash-looped nginx with
SSL_CTX_load_verify_locations(.../chain.pem) failed. tls_mode now demands exactly
what the rendered config demands.

This test extracts tls_mode() and runs it against temporary certificate
directories - for real, not structurally.

Runnable two ways, like the sibling tests:

    python3 docker/tests/test_tls_mode.py
    python3 -m pytest docker/tests/test_tls_mode.py
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ENTRYPOINT = Path(__file__).resolve().parent.parent / "bin" / "entrypoint.sh"

_FUNCTION = re.compile(r"^tls_mode\(\) \{.*?^\}", re.M | re.S)

COMPLETE = ("fullchain.pem", "privkey.pem", "chain.pem")


def run_tls_mode(mode: str, files: tuple[str, ...]) -> subprocess.CompletedProcess:
    match = _FUNCTION.search(ENTRYPOINT.read_text(encoding="utf-8"))
    assert match, "tls_mode() not found in entrypoint.sh - the harness broke"
    cert_dir = Path(tempfile.mkdtemp(prefix="azura-tls-"))
    for name in files:
        (cert_dir / name).write_text("not a real certificate, just a file\n")
    # Plain concatenation, not .format(): the extracted function body is full of
    # bash braces that a format string would try to interpret.
    script = (
        "set -u\n"
        "log() { :; }\n"
        'warn() { echo "WARN: $*" >&2; }\n'
        'die() { echo "DIE: $*" >&2; exit 1; }\n'
        f'AZURA_TLS="{mode}"\n'
        f'AZURA_CERT_DIR="{cert_dir}"\n'
        "WEBROOT=/var/www/certbot\n"
        f"{match.group(0)}\n"
        "tls_mode\n"
    )
    return subprocess.run(["bash", "-"], input=script, capture_output=True, text=True)


# --------------------------------------------------------------------------------------
# The file set, for real
# --------------------------------------------------------------------------------------

def test_on_with_the_complete_set_serves_tls() -> None:
    result = run_tls_mode("on", COMPLETE)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "on", result.stdout


def test_on_without_chain_pem_refuses_and_names_the_file() -> None:
    result = run_tls_mode("on", ("fullchain.pem", "privkey.pem"))
    assert result.returncode == 1, f"stdout={result.stdout!r} stderr={result.stderr!r}"
    assert "chain.pem" in result.stderr, result.stderr


def test_auto_with_the_complete_set_serves_tls() -> None:
    result = run_tls_mode("auto", COMPLETE)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "on", result.stdout


def test_auto_with_a_partial_set_falls_back_to_http_and_says_what_is_missing() -> None:
    result = run_tls_mode("auto", ("fullchain.pem", "privkey.pem"))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "off", result.stdout
    assert "chain.pem" in result.stderr, result.stderr


def test_off_never_looks_at_the_certificate() -> None:
    result = run_tls_mode("off", ())
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "off", result.stdout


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