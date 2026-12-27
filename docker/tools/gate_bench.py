#!/usr/bin/env python3
"""Gate throughput and log-growth probe (VALIDATION.md 8.2).

Runs **inside** the app container (the gate binds loopback only), hammering it the way
nginx's `auth_request` subrequest does: `GET /` with `X-Original-URI`, plus the cookies the
real request carried. It answers two operational questions:

* how many authorisations per second the gate costs the request path - measured 2026-12-27:
  3 582/s in a 12 000-request burst, ~1 400/s sustained over 72 000 (three runs within 1%);
* how many bytes of stdout one decision produces - measured 126 B including the nginx line
  beside it, which is what makes compose's 200 MB `json-file` cap a two-day window at
  roughly ten requests a second.

    # cookies: paste the session cookie (and the access cookie, if the deployment uses
    # AZURA_ACCESS_COOKIE_VALUES) from a browser session or a login call
    docker exec -i -e GATE_COOKIES='http-only-insecure=…' <app-container> \\
        python3 - < tools/gate_bench.py

Set GATE_THREADS / GATE_REQUESTS to change the shape of the load. Token material stays in
the environment; nothing here writes a cookie anywhere.
"""
import http.client
import os
import threading
import time

GATE = ("127.0.0.1", int(os.environ.get("GATE_PORT", "8124")))
COOKIES = os.environ.get("GATE_COOKIES", "")
THREADS = int(os.environ.get("GATE_THREADS", "8"))
REQUESTS = int(os.environ.get("GATE_REQUESTS", "1500"))

# Gated paths only: a public one would not exercise the gate at all.
TARGETS = ("/backend/api/get-profiles", "/en/workflows", "/backend/api/get-globals")

outcomes: dict[int, int] = {}
lock = threading.Lock()


def worker() -> None:
    conn = http.client.HTTPConnection(*GATE, timeout=10)
    seen: dict[int, int] = {}
    for index in range(REQUESTS):
        conn.request("GET", "/", headers={
            "X-Original-URI": TARGETS[index % len(TARGETS)],
            "X-Original-Method": "GET",
            "Cookie": COOKIES,
            "Host": "localhost",
        })
        response = conn.getresponse()
        response.read()
        seen[response.status] = seen.get(response.status, 0) + 1
    conn.close()
    with lock:
        for status, count in seen.items():
            outcomes[status] = outcomes.get(status, 0) + count


def main() -> None:
    if not COOKIES:
        raise SystemExit("GATE_COOKIES is empty: without a session cookie every decision is "
                         "a refusal, which measures the wrong path")
    start = time.time()
    threads = [threading.Thread(target=worker) for _ in range(THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    elapsed = time.time() - start
    total = sum(outcomes.values())
    print(f"gate: {total} decisions in {elapsed:.1f}s = {total / elapsed:.0f}/s "
          f"({THREADS} threads x {REQUESTS}); statuses {outcomes}")
    print(f"bytes of stdout per decision: measure with "
          f"'docker logs --since <when-this-ran> <container> | wc -c' and divide by {total}")


if __name__ == "__main__":
    main()
