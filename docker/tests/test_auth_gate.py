#!/usr/bin/env python3
"""Tests for docker/bin/auth_gate.py - the proxy's JWT check.

Runnable two ways, because the container image has neither pytest nor this file's
sibling imports on the path:

    python3 docker/tests/test_auth_gate.py             # standalone, no dependencies
    python3 -m pytest docker/tests/test_auth_gate.py    # in the backend venv

Needs PyJWT (a runtime dependency of the backend, `pip install pyjwt` otherwise).
"""

from __future__ import annotations

import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin"
sys.path.insert(0, str(BIN))

import jwt  # noqa: E402  - PyJWT

import auth_gate  # noqa: E402

SECRET = "unit-test-secret-key-not-used-anywhere-else-0123456789"
OTHER_SECRET = "a-different-secret-that-forgers-would-not-have-0123456789"

# Exactly what shared/views.py:LoginMixin.make_jwt puts in the token.
CLAIMS = {
    "id": "7",
    "tag": "Test User",
    "exp": int(time.time()) + 3600,
    "stf": False,
    "spr": False,
    "res": False,
    "acc": 0,
}


def config(**overrides):
    base = dict(secret_key=SECRET, access_cookie_values=())
    base.update(overrides)
    return auth_gate.GateConfig(**base)


def token(claims=None, secret=SECRET, algorithm="HS256"):
    """A token with the standard claim set, overridden by `claims`."""
    return jwt.encode({**CLAIMS, **(claims or {})}, secret, algorithm=algorithm)


def token_exact(claims, secret=SECRET):
    """A token carrying EXACTLY `claims` - for the missing-claim cases, where the
    merge in `token()` would silently add the claim back (measured: it made
    test_rejects_a_token_without_an_expiry_at_all pass for the wrong reason)."""
    return jwt.encode(claims, secret, algorithm="HS256")


def session_cookies(value=None, **extra):
    """A cookie dict carrying a valid session cookie unless `value` overrides it."""
    cookies = {auth_gate.DEFAULT_SESSION_COOKIE: token() if value is None else value}
    cookies.update(extra)
    return cookies


# --------------------------------------------------------------------------------------
# evaluate() - the policy
# --------------------------------------------------------------------------------------


def test_accepts_a_valid_session_cookie():
    assert auth_gate.evaluate(session_cookies(), config()) == (204, "session_token_accepted")


def test_rejects_when_no_session_cookie_is_present():
    assert auth_gate.evaluate({}, config())[0] == 401


def test_rejects_a_token_signed_with_another_key():
    status, reason = auth_gate.evaluate(session_cookies(token(secret=OTHER_SECRET)), config())
    assert status == 403, reason
    assert "InvalidSignature" in reason, reason


def test_rejects_an_expired_token():
    expired = auth_gate.evaluate(session_cookies(token({"exp": int(time.time()) - 60})), config())
    assert expired == (403, "session_token_expired"), expired


def test_rejects_a_token_without_an_expiry_at_all():
    claims = dict(CLAIMS)
    claims.pop("exp")
    status, reason = auth_gate.evaluate(session_cookies(token_exact(claims)), config())
    assert status == 403 and "MissingRequiredClaim" in reason, reason


def test_rejects_a_token_missing_a_claim_the_api_requires():
    # `acc` is read by the API downstream; a token without it must not reach the API
    # through the proxy - the proxy policy mirrors shared/views.py:check_authentication.
    claims = dict(CLAIMS)
    claims.pop("acc")
    status, reason = auth_gate.evaluate(session_cookies(token_exact(claims)), config())
    assert status == 403 and "MissingRequiredClaim" in reason, reason


def test_rejects_alg_none():
    unsigned = jwt.encode(CLAIMS, key=None, algorithm="none")
    status, reason = auth_gate.evaluate(session_cookies(unsigned), config())
    assert status == 403, reason
    assert "NoneAlgorithmRejected" in reason or "InvalidAlgorithm" in reason, reason


def test_rejects_garbage_tokens():
    for value in ("not-a-jwt", "a.b.c", "e30.aGVhZGVyLnBheWxvYWQ.c2ln"):  # noqa: E501
        assert auth_gate.evaluate(session_cookies(value), config())[0] == 403, value


def test_an_empty_cookie_is_read_as_no_credentials():
    # A set-but-empty session cookie is `no_session_cookie` (401), not a rejected
    # signature: the distinction is only for the operator's log, but it is pinned so
    # the gate and the frontend's "am I logged in?" logic agree on what empty means.
    assert auth_gate.evaluate(session_cookies(""), config())[0] == 401


# --------------------------------------------------------------------------------------
# The access cookie (the second cookie the old Apache rule matched on)
# --------------------------------------------------------------------------------------


def test_access_cookie_is_optional_when_no_values_are_configured():
    assert auth_gate.evaluate(session_cookies(), config())[0] == 204


def test_access_cookie_required_value_matches_any_privilege_level():
    values = ("RgcZHHLmtHvgPX6", "Bfi0yf55aVY7KDg", "zGGBLDiKyy0bKce")
    cfg = config(access_cookie_values=values)
    for value in values:
        cookies = session_cookies(**{auth_gate.DEFAULT_ACCESS_COOKIE: value})
        assert auth_gate.evaluate(cookies, cfg)[0] == 204, value


def test_access_cookie_missing_or_wrong_is_refused():
    cfg = config(access_cookie_values=("RgcZHHLmtHvgPX6",))
    assert auth_gate.evaluate(session_cookies(), cfg)[0] == 401
    wrong = session_cookies(**{auth_gate.DEFAULT_ACCESS_COOKIE: "guessed-value"})
    assert auth_gate.evaluate(wrong, cfg) == (403, "access_cookie_value_rejected")


# --------------------------------------------------------------------------------------
# Cookie header parsing
# --------------------------------------------------------------------------------------


def test_parse_cookie_header_handles_a_real_nginx_header():
    raw = (
        f"{auth_gate.DEFAULT_SESSION_COOKIE}={token()}; new_message=false; "
        f"expiration=Thu, 01 Jan 2026 00:00:00 GMT; "
        f"{auth_gate.DEFAULT_ACCESS_COOKIE}=RgcZHHLmtHvgPX6"
    )
    cookies = auth_gate.parse_cookie_header(raw)
    assert cookies[auth_gate.DEFAULT_ACCESS_COOKIE] == "RgcZHHLmtHvgPX6"
    assert cookies["new_message"] == "false"
    # The JWT must survive intact - that is the whole reason this is not SimpleCookie.
    claims = jwt.decode(cookies[auth_gate.DEFAULT_SESSION_COOKIE], SECRET, algorithms=["HS256"])
    assert claims["id"] == "7"


def test_parse_cookie_header_tolerates_nothing_or_malformed():
    assert auth_gate.parse_cookie_header(None) == {}
    assert auth_gate.parse_cookie_header("") == {}
    assert auth_gate.parse_cookie_header("noequals; =novalue; ok=1") == {"ok": "1"}


# --------------------------------------------------------------------------------------
# Over the wire, including the methods nginx's auth subrequest can carry
# --------------------------------------------------------------------------------------


def test_http_roundtrip_all_methods_and_healthz():
    cfg = config()
    handler = type("T", (auth_gate.GateHandler,), {"config": cfg})
    httpd = auth_gate.ThreadingHTTPServer((cfg.host, 0), handler)
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    cookie_line = f"{auth_gate.DEFAULT_SESSION_COOKIE}={token()}"
    try:
        for method in ("GET", "PUT", "POST", "PATCH", "DELETE"):
            status, _, _ = _request(port, method, "/check", {"Cookie": cookie_line})
            assert status == 204, (method, status)

        # No cookie: 401, and the body must not explain which check failed.
        status, body, headers = _request(port, "GET", "/check")
        assert status == 401, status
        assert json.loads(body) == {"detail": ["Login credentials expired or not accepted!"]}
        assert headers.get("Cache-Control") == "no-store"

        status, body, _ = _request(port, "GET", "/healthz")
        assert status == 200 and json.loads(body) == {"status": "ok"}
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def _request(port, method, path, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, headers=headers or {})
        response = conn.getresponse()
        # getheaders() is a list of pairs; getheaders() -> dict so callers can .get().
        return response.status, response.read(), dict(response.getheaders())
    finally:
        conn.close()


def test_serve_refuses_a_public_bind_and_an_empty_secret():
    for cfg, needle in (
        (config(host="0.0.0.0"), "refusing to bind"),
        (config(secret_key=""), "AZURA_SECRET_KEY is empty"),
    ):
        try:
            auth_gate.serve(cfg)
        except SystemExit as error:
            message = str(error.args[0]) if error.args else ""
            assert needle in message, message
        else:  # pragma: no cover - the guard firing is the assertion
            raise AssertionError(f"serve() accepted {cfg}")


def test_from_env_reads_the_documented_variables():
    cfg = auth_gate.GateConfig.from_env(
        {
            "AZURA_SECRET_KEY": "from-env",
            "AZURA_HTTP_ONLY_COOKIE": "http-only-OosXdOMdo1XRC9T",
            "AZURA_ACCESS_COOKIE": "cookie-QcGC5MwIXHy9x4V",
            "AZURA_ACCESS_COOKIE_VALUES": "RgcZHHLmtHvgPX6, Bfi0yf55aVY7KDg,",
            "AZURA_GATE_PORT": "8123",
        }
    )
    assert cfg.secret_key == "from-env"
    assert cfg.session_cookie == "http-only-OosXdOMdo1XRC9T"  # the old host values work
    assert cfg.access_cookie_values == ("RgcZHHLmtHvgPX6", "Bfi0yf55aVY7KDg")
    assert cfg.port == 8123
    assert cfg.checks_access_cookie is True
    assert cfg.required_claims == auth_gate.DEFAULT_CLAIMS


# --------------------------------------------------------------------------------------
# The log the operator reads: an aborted client is traffic, a bug is not
# --------------------------------------------------------------------------------------


def _handle_error_output(exc: Exception) -> str:
    """What `GateServer.handle_error` writes for `exc`, with the exception "in flight"
    the way socketserver calls it (it reads `sys.exc_info()`)."""
    import contextlib
    import io

    server = auth_gate.GateServer.__new__(auth_gate.GateServer)  # no socket, no thread
    buffer = io.StringIO()
    try:
        raise exc
    except type(exc):
        with contextlib.redirect_stderr(buffer):
            server.handle_error(None, ("127.0.0.1", 5599))
    return buffer.getvalue()


def test_an_aborted_client_logs_one_line_and_no_traceback():
    """nginx closes idle keep-alive connections; a browser tab goes away.

    Measured on the live container before this existed: every such abort printed a full
    ConnectionResetError traceback into `docker logs`, where an operator scans for
    `auth event=` lines. One line, greppable, in the same shape as the others.
    """
    out = _handle_error_output(ConnectionResetError(104, "Connection reset by peer"))
    assert "Traceback" not in out, out
    assert "auth event=connection_aborted kind=ConnectionResetError" in out, out
    assert len(out.strip().splitlines()) == 1, out
    # Nothing about the request itself: no cookie, no token, no path.
    for leak in ("Cookie", "eyJ", "Bearer"):
        assert leak not in out


def test_the_other_client_side_aborts_are_equally_quiet():
    """The same treatment for every way a client can disappear (the list the gate
    recognises; a `socket.timeout` on Python 3.14 IS an `OSError`, and `TimeoutError`
    is its alias, so both are covered by the entry)."""
    for kind in (ConnectionAbortedError, BrokenPipeError, TimeoutError):
        out = _handle_error_output(kind(32, "Broken pipe"))
        assert "Traceback" not in out, (kind, out)
        assert f"auth event=connection_aborted kind={kind.__name__}" in out, (kind, out)


def test_an_unexpected_error_still_prints_its_traceback():
    """Silencing the aborts must not silence a bug in the gate - a request that was
    refused for the wrong reason is exactly what the traceback is for."""
    out = _handle_error_output(ValueError("a bug in the gate"))
    assert "Traceback (most recent call last)" in out, out
    assert "ValueError: a bug in the gate" in out, out


def test_serve_uses_the_quiet_server_and_handles_supervisords_sigterm():
    """Two lines of intent, pinned because both are invisible in a passing request:

    * `serve()` must build a `GateServer`, or the abort noise comes back.
    * SIGTERM must leave through `SystemExit`, because supervisord otherwise logs
      `WARN stopped: gate (terminated by SIGTERM)` on every deploy - a warning that
      reads like a crash.
    """
    source = Path(auth_gate.__file__).read_text(encoding="utf-8")
    assert "httpd = GateServer(" in source
    assert "signal.signal(signal.SIGTERM" in source


def test_sigterm_stops_the_gate_with_exit_status_zero():
    port = _free_port()
    env = {**os.environ, "AZURA_SECRET_KEY": SECRET}
    proc = subprocess.Popen(
        [sys.executable, str(BIN / "auth_gate.py"), "--port", str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True,
    )
    try:
        line = proc.stdout.readline()  # the "listening" line, before anything is sent
        assert "azura-auth-gate listening" in line, line
        os.kill(proc.pid, signal.SIGTERM)
        assert proc.wait(timeout=15) == 0
    finally:
        if proc.poll() is None:  # pragma: no cover - only if the test fails
            proc.kill()
            proc.wait(timeout=5)
    assert "Traceback" not in (proc.stderr.read() or "")


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def main() -> int:
    tests = [(name, obj) for name, obj in sorted(globals().items())
             if name.startswith("test_") and callable(obj)]
    failures = 0
    for name, test in tests:
        try:
            test()
            print(f"PASS {name}")
        except Exception as error:  # noqa: BLE001 - the runner reports everything
            failures += 1
            print(f"FAIL {name}: {type(error).__name__}: {error}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

