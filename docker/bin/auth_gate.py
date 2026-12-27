#!/usr/bin/env python3
"""azura-auth-gate - the "is this user logged in?" answer nginx asks for.

What it replaces
----------------
The host deployment gated the two proxies in two different, partially redundant
places (docker/old/apache/):

* ``000-default-le-ssl.conf`` matched the *names* of the two cookies and one exact
  *value* of the access cookie, and only then rewrote ``/backend/...`` to uwsgi;
  a handful of login/registration/activation paths were ``ProxyPass``-ed ahead of
  the rule so an anonymous visitor could reach them. It also copied the JWT cookie
  into an ``Authorization: Bearer`` header so the second layer could read it.
* ``000-frontend.conf`` then ran ``mod_authnz_jwt`` on the frontend vhost, which is
  the only place the token was ever *verified* - and mod_authnz_jwt is a third-party
  module that is not in Debian's repository and does not track modern OpenSSL.

Both layers are replaced by this service plus ``auth_request`` in nginx: one place,
and it verifies the HS256 signature with Django's own ``SECRET_KEY`` instead of
trusting that a cookie with the right name must have come from us. Name-and-value
presence checks are not authentication; the old frontend vhost proved an attacker
could not skip the login page only because mod_authnz_jwt happened to be enabled
there - the backend vhost never checked the signature at all.

Contract
--------
nginx proxies every gated request through ``auth_request /_gate/check`` first (see
``docker/conf/nginx/snippets/azura-site.conf``).
The subrequest carries the original cookies (``proxy_pass_request_body off``, so
never the body) and this service answers:

    204  allow  - valid, unexpired JWT signed with SECRET_KEY (+ access cookie match)
    401  deny   - no credentials
    403  deny   - credentials present but rejected (bad signature, expired, missing claim,
                  wrong access-cookie value)
    500  misconfigured - nginx turns that into an error the operator sees; the gate
                  deliberately never fails open

Nothing is logged but the outcome: no token, no cookie value, no claim set. The
token is a bearer credential; a log file that contained it would be a session store.

Why a Python service and not njs or nginx Plus
----------------------------------------------
nginx's ``auth_jwt`` is NGINX Plus only; njs would mean learning which njs version
ships with the base image and keeping a second implementation of the JWT policy in
JavaScript. The verifier lives next to the code that *issues* the token, uses the
same library (PyJWT, already a runtime dependency in backend/requirements.txt) and
the same claim list as ``shared/views.py:check_authentication`` - so the proxy and
the API cannot drift apart on what "correct" means.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import traceback
from dataclasses import dataclass, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jwt  # PyJWT - the same library shared/views.py uses to mint and read the token

DEFAULT_HOST = "127.0.0.1"
# Port of the `upstream azura_gate` block in docker/conf/nginx/azura.conf. Loopback only;
# it is never published, so the number only has to agree with nginx.
DEFAULT_PORT = 8124

# The claim set `shared/views.py:check_authentication` requires
# (options={"require": ["id", "tag", "exp", "stf", "spr", "res", "acc"]}). A token
# the API would refuse must not be able to reach it through the proxy.
DEFAULT_CLAIMS = ("id", "tag", "exp", "stf", "spr", "res", "acc")

# Cookie names, from backend/settings/base.py. Names are wire protocol the Angular
# client hard-codes, so they are constants here too - overridable for an operator
# whose deployment still carries the old host values.
DEFAULT_SESSION_COOKIE = "http-only-insecure"
DEFAULT_ACCESS_COOKIE = "cookie-Zqj5YCJlIUxyKfq"


@dataclass(frozen=True)
class GateConfig:
    """Everything the gate needs, from the environment (no secret literals)."""

    secret_key: str
    session_cookie: str = DEFAULT_SESSION_COOKIE
    access_cookie: str = DEFAULT_ACCESS_COOKIE
    # The three values settings/base.py reads from AZURA_COOKIE_VALUE{,_STAFF,_ADMIN}:
    # the access cookie carries one per privilege level, so any of them is a match.
    access_cookie_values: tuple[str, ...] = ()
    required_claims: tuple[str, ...] = DEFAULT_CLAIMS
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    # The gate only ever listens on loopback; anything else must be a conscious edit.
    allow_public_bind: bool = False

    @property
    def checks_access_cookie(self) -> bool:
        return bool(self.access_cookie_values)

    @classmethod
    def from_env(cls, environ=None) -> "GateConfig":
        env = os.environ if environ is None else environ
        values = tuple(
            item.strip()
            for item in env.get("AZURA_ACCESS_COOKIE_VALUES", "").split(",")
            if item.strip()
        )
        claims = tuple(
            item.strip()
            for item in env.get("AZURA_AUTH_REQUIRED_CLAIMS", ",".join(DEFAULT_CLAIMS)).split(",")
            if item.strip()
        )
        return cls(
            secret_key=env.get("AZURA_SECRET_KEY", ""),
            session_cookie=env.get("AZURA_HTTP_ONLY_COOKIE", DEFAULT_SESSION_COOKIE),
            access_cookie=env.get("AZURA_ACCESS_COOKIE", DEFAULT_ACCESS_COOKIE),
            access_cookie_values=values,
            required_claims=claims,
            host=env.get("AZURA_GATE_HOST", DEFAULT_HOST),
            port=int(env.get("AZURA_GATE_PORT", DEFAULT_PORT)),
            allow_public_bind=env.get("AZURA_GATE_ALLOW_PUBLIC_BIND", "").lower()
            in {"1", "true", "yes", "on"},
        )


def parse_cookie_header(header: str | None) -> dict[str, str]:
    """Split a ``Cookie:`` header into name -> value.

    Deliberately hand-rolled rather than ``http.cookies.SimpleCookie``: the JWT is a
    long base64url string with dots, and SimpleCookie silently drops names it
    considers illegal (and, on some versions, whole cookie pairs it cannot parse).
    A dropped session cookie would answer 401 on a logged-in user, which reads like
    an application bug. The RFC shape nginx forwards is one line, ``;`` separated.
    """
    cookies: dict[str, str] = {}
    if not header:
        return cookies
    for part in header.split(";"):
        name, sep, value = part.partition("=")
        if not sep:
            continue
        name = name.strip()
        if name:
            cookies[name] = value.strip()
    return cookies


def evaluate(cookies: dict[str, str], config: GateConfig) -> tuple[int, str]:
    """The whole policy, as a pure function: (status code, reason for the log).

    Kept separate from the HTTP handler so the tests can call it directly - no
    sockets, no server, no timing dependence.
    """
    if not config.secret_key:
        # Refusing to start is the entrypoint's job; if we get here, fail closed.
        return 500, "gate_misconfigured_no_secret_key"

    token = cookies.get(config.session_cookie)
    if not token:
        return 401, "no_session_cookie"

    if config.checks_access_cookie:
        access = cookies.get(config.access_cookie)
        if not access:
            return 401, "no_access_cookie"
        if access not in config.access_cookie_values:
            return 403, "access_cookie_value_rejected"

    try:
        # algorithms is a fixed list, never taken from the token header: this is the
        # check that makes "alg: none" and algorithm-confusion forgeries fail.
        # verify_exp is on by default and `exp` is additionally in `require`, so a
        # token without an expiry is not accepted either.
        jwt.decode(
            token,
            config.secret_key,
            algorithms=["HS256"],
            options={"require": list(config.required_claims)},
        )
    except jwt.ExpiredSignatureError:
        return 403, "session_token_expired"
    except jwt.InvalidTokenError as error:
        # PyJWT reports every structural problem (bad signature, missing claim,
        # malformed segments) under this one base class. Name the subclass, never the
        # message: the message can carry a fragment of the token.
        return 403, f"session_token_rejected:{type(error).__name__}"

    return 204, "session_token_accepted"


class GateHandler(BaseHTTPRequestHandler):
    """The HTTP face of :func:`evaluate`. One decision per request, no state."""

    # Injected by serve() so the process holds exactly one policy.
    config: GateConfig

    # nginx talks HTTP/1.1 to us; keep-alive is free on loopback and saves a
    # handshake on every single application request.
    protocol_version = "HTTP/1.1"
    server_version = "azura-auth-gate"
    sys_version = ""

    def _reply(self, status: int, body: bytes = b"") -> None:
        self.send_response(status)
        if status == 204:
            # 204 must not advertise a body; send_response only adds Date/Server.
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        # Nothing here is cacheable, and a cached 204 would be an auth bypass.
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def _authorize(self) -> None:
        cookies = parse_cookie_header(self.headers.get("Cookie"))
        try:
            status, reason = evaluate(cookies, self.config)
        except Exception:  # noqa: BLE001 - a gate bug must never fail open
            # Anything unexpected here is a bug in this file. Fail closed (403), print
            # the traceback to stderr for the operator, and keep it out of the response:
            # nginx answers a client error with a page, and a page is not where a
            # stack trace belongs.
            traceback.print_exc()
            status, reason = 403, "gate_error"
        # What the original request was, so the log answers "what did this user try to
        # reach?" - nginx sends it in X-Original-URI because the auth subrequest's own
        # path is always /check.
        target = self.headers.get("X-Original-URI", self.path)
        method = self.headers.get("X-Original-Method", self.command)
        self.log_message(
            "auth event=gate_check outcome=%s status=%d method=%s uri=%s",
            reason,
            status,
            method,
            target,
        )
        if status == 204:
            self._reply(204)
            return
        # The body is a fixed string. The gate must not leak *why* to the client
        # (expired vs forged vs wrong-role all read the same from outside), while the
        # reason stays in the log for the operator.
        self._reply(status, json.dumps({"detail": ["Login credentials expired or not accepted!"]}).encode())

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler naming
        if self.path.split("?")[0] in {"/healthz", "/health"}:
            self._reply(200, json.dumps({"status": "ok"}).encode())
            return
        self._authorize()

    # The auth subrequest inherits the method of the request it authorises, so the
    # API's PUT-heavy surface (login, edit-*, create-* all arrive as PUT) must be
    # answered too - a 501 on PUT would lock every user out of the application.
    do_POST = do_GET
    do_PUT = do_GET
    do_PATCH = do_GET
    do_DELETE = do_GET
    do_HEAD = do_GET

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003 - stdlib naming
        sys.stderr.write("%s\n" % (fmt % args))


class GateServer(ThreadingHTTPServer):
    """The listener. One deviation from `ThreadingHTTPServer`, and it is about the log.

    A client that disappears mid-request is normal traffic, not an incident: nginx closes
    idle keep-alive connections, a browser tab is closed, a proxy gives up. The stdlib
    catches that in `_handle_request_noblock` and calls `handle_error`, whose default is a
    full traceback - which for this service meant a `ConnectionResetError` stack in
    `docker logs` for every aborted keep-alive, next to the one-line `auth event=...`
    records the operator is meant to read (measured on the live container, 2026-12-27:
    tracebacks with no `gate_check` line beside them).

    Expected aborts are therefore one greppable line. Anything genuinely unexpected keeps
    the traceback: silencing a real bug here would hide the reason a request was refused.
    """

    daemon_threads = True

    #: What the socket raises when the *client* hangs up. Not errors of this service.
    ABORTS = (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, TimeoutError)

    def handle_error(self, request, client_address) -> None:  # noqa: A003 - stdlib naming
        exc = sys.exc_info()[1]
        if isinstance(exc, self.ABORTS):
            # No client identity beyond the loopback peer: this is the nginx subrequest
            # path, and the original request is already in the gate_check line if there
            # was one. Never the token, never the cookie.
            sys.stderr.write(
                "auth event=connection_aborted kind=%s peer=%s\n"
                % (type(exc).__name__, client_address[0] if client_address else "?")
            )
            return
        traceback.print_exc()


def _terminate(signum, frame):  # noqa: ARG001 - signature fixed by signal.signal
    """Turn supervisord's SIGTERM into an orderly exit (see serve() for why)."""
    raise SystemExit(0)


def serve(config: GateConfig) -> None:
    if not config.secret_key:
        raise SystemExit(
            "azura-auth-gate: AZURA_SECRET_KEY is empty. The gate cannot distinguish a "
            "real session cookie from a forged one without the signing key, so it refuses "
            "to start rather than accept everything."
        )
    if not config.required_claims:
        raise SystemExit("azura-auth-gate: AZURA_AUTH_REQUIRED_CLAIMS must not be empty")
    if config.host not in {"127.0.0.1", "localhost", "::1"} and not config.allow_public_bind:
        raise SystemExit(
            f"azura-auth-gate: refusing to bind {config.host}. The gate answers 'is this "
            "request authenticated?' and must be reachable from nginx only - keep it on "
            "loopback (AZURA_GATE_ALLOW_PUBLIC_BIND=true overrides, do not use it)."
        )

    handler = type("BoundGateHandler", (GateHandler,), {"config": config})
    httpd = GateServer((config.host, config.port), handler)
    httpd.daemon_threads = True

    # supervisord stops this process with SIGTERM. Without a handler the process dies by
    # signal and supervisord logs `WARN stopped: gate (terminated by SIGTERM)` at every
    # deploy - a warning that looks like a crash in `docker logs`, for a shutdown that was
    # asked for. Exiting through SystemExit also runs the `finally` below, so the listening
    # socket is closed rather than left to the kernel.
    signal.signal(signal.SIGTERM, _terminate)

    print(
        f"azura-auth-gate listening on http://{config.host}:{config.port} "
        f"(access cookie check {'on' if config.checks_access_cookie else 'off'})",
        flush=True,
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="JWT authorization gate for nginx auth_request")
    parser.add_argument("--host", default=None, help="override AZURA_GATE_HOST")
    parser.add_argument("--port", type=int, default=None, help="override AZURA_GATE_PORT")
    args = parser.parse_args(argv)
    config = GateConfig.from_env()
    if args.host:
        config = replace(config, host=args.host)
    if args.port:
        config = replace(config, port=args.port)
    serve(config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


