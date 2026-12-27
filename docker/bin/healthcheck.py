#!/usr/bin/env python3
"""Container health check: are all three processes answering, from inside the netns?

Used by HEALTHCHECK in docker/Dockerfile. Exit 0 only when every probe answers, because
"the container is up" for this image means three separate things:

  nginx   GET  http://127.0.0.1:<http port>/nginx-live
                a static file entrypoint.sh writes into the certbot webroot. It answers
                in both TLS modes - a health check that followed the port-80 redirect to
                https would fail on a certificate it was never supposed to validate.
  uwsgi   GET  http://127.0.0.1:8000/healthz
                straight to the application server (backend/health.py: read-only, no
                versions, no settings). Reaching it here bypasses the gate on purpose:
                this probe asks "is Django alive?", not "is the proxy policy working?".
  gate    GET  http://127.0.0.1:8124/healthz
                the process that every gated request depends on. If it is down, nginx
                answers 500 for everything, which is fail-closed and therefore correct -
                but it should be reported as unhealthy rather than discovered by users.

The end ports come from the same environment the services read, so a changed
AZURA_HTTP_PORT or AZURA_GATE_PORT cannot leave the health check checking something else.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

GATE_PORT = int(os.environ.get("AZURA_GATE_PORT", "8124"))
UWSGI_PORT = int(os.environ.get("AZURA_UWSGI_PORT", "8000"))
HTTP_PORT = int(os.environ.get("AZURA_HTTP_PORT", "80"))

PROBES = (
    ("nginx", f"http://127.0.0.1:{HTTP_PORT}/nginx-live"),
    ("uwsgi", f"http://127.0.0.1:{UWSGI_PORT}/healthz"),
    ("gate", f"http://127.0.0.1:{GATE_PORT}/healthz"),
)

TIMEOUT = float(os.environ.get("AZURA_HEALTHCHECK_TIMEOUT", "5"))


def probe(name: str, url: str) -> str | None:
    """Return None when healthy, otherwise the reason."""
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as response:
            if response.status != 200:
                return f"{name}: {url} answered {response.status}"
            body = response.read(4096)
    except urllib.error.HTTPError as error:
        return f"{name}: {url} answered {error.code}"
    except (urllib.error.URLError, OSError) as error:
        return f"{name}: {url} unreachable ({error})"

    # nginx serves a plain file; the two Python services answer JSON with a status field.
    if name != "nginx":
        try:
            payload = json.loads(body)
        except ValueError:
            return f"{name}: {url} returned non-JSON body {body[:80]!r}"
        if payload.get("status") not in {"ok", "healthy", "up"}:
            return f"{name}: {url} reported {payload}"
    return None


def main() -> int:
    failures = []
    for name, url in PROBES:
        reason = probe(name, url)
        if reason:
            failures.append(reason)

    if failures:
        print("; ".join(failures))
        return 1
    print("healthy: nginx, uwsgi, gate")
    return 0


if __name__ == "__main__":
    sys.exit(main())
