#!/usr/bin/env python3
"""Firewall rate-limit probe, from inside the Docker network (VALIDATION.md 4.3).

Why this script exists in a repository: the obvious way to test the container's
`limit rate 200/second burst 100` rule is to flood the published port from the host, and
that measurement is **wrong**. For a published port, Docker's `docker-proxy` completes the
TCP handshake in the host's network namespace and relays only what it admitted, so the
container's `inet azura` input chain never sees the flood. Run this from a container on the
same network, straight at the app container's bridge address, and a refused SYN is a
refused connection here.

    APP_IP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' <app-container>)
    docker run --rm --network <the-app-network> -v "$PWD:/t" python:3.14-slim \\
        python3 /t/flood_network.py "$APP_IP" 223 4

Measured 2026-12-27 (4-core host, `AZURA_FIREWALL=on`): 150/s -> 0 refused of 900,
223/s -> 98 of 900, 364/s -> 896 of 1800.

Takes <target-ip> [rate-per-second] [seconds]. The request is `/nginx-live`, which nginx
answers without touching Django or the gate, so what is measured is the connection path.
"""
import asyncio
import sys
import time

TARGET = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
RATE = int(sys.argv[2]) if len(sys.argv) > 2 else 220
SECONDS = float(sys.argv[3]) if len(sys.argv) > 3 else 4.0
PORT = int(sys.argv[4]) if len(sys.argv) > 4 else 80
TIMEOUT = 2.0
REQUEST = b"GET /nginx-live HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n"


async def one(results: list[int], start_at: float) -> None:
    writer = None
    now = time.monotonic()
    if start_at > now:
        await asyncio.sleep(start_at - now)
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(TARGET, PORT), TIMEOUT)
        writer.write(REQUEST)
        await writer.drain()
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), TIMEOUT)
        body = await asyncio.wait_for(reader.read(16), TIMEOUT)
        results.append(1 if head.split(b" ")[1] == b"200" and body.strip() == b"ok" else 0)
    except Exception:  # noqa: BLE001 - a refused or timed-out connection is the measurement
        results.append(0)
    finally:
        if writer is not None:
            try:
                writer.close()
            except Exception:  # noqa: BLE001
                pass


async def main() -> None:
    results: list[int] = []
    start = time.monotonic()
    await asyncio.gather(*[one(results, start + i / RATE) for i in range(int(RATE * SECONDS))])
    elapsed = time.monotonic() - start
    answered = sum(results)
    print(f"{TARGET}:{PORT}: {len(results)} connections in {elapsed:.1f}s "
          f"({len(results) / elapsed:.0f}/s offered) -> {answered} answered, "
          f"{len(results) - answered} refused (connect timeout or reset)")


if __name__ == "__main__":
    asyncio.run(main())
