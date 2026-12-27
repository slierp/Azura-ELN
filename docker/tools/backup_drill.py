#!/usr/bin/env python3
"""Backup/restore drill through the API (VALIDATION.md 8.1).

A backup nobody has restored is a hope, and the routes are HTTP and authenticated, so this
is the drill's shape: log in, take an internal backup, restore from it, take an external one,
download it, upload it back, restore from that, and compare the data before and after.

    AZURA_URL=http://localhost AZURA_EMAIL=… AZURA_PASSWORD=… \
        python3 docker/tools/backup_drill.py [profiles|resources|runsheets]

Three API shapes this script exists to document as much as to exercise:

* login is a **PUT**, not a POST;
* `restore-<app>-backup` is a PUT whose **body is the boolean** (`true` = from the internal
  archives, `false` = from the uploaded external archive) - not an object;
* `upload-<app>-external-backup` is a DRF serializer PUT, so the archive travels as
  `multipart/form-data` in a `backup` field. A raw octet-stream body answers with the
  serializer's errors.

After it runs, check the container log for `restore_row_rejected`: a row whose serializer
refuses it is **skipped** by design, and the event log still says the restore finished
(VALIDATION.md 8.5 is the finding that taught this the hard way).
"""
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get("AZURA_URL", "http://127.0.0.1").rstrip("/")
JAR: dict[str, str] = {}
APP = sys.argv[1] if len(sys.argv) > 1 else "profiles"


def call(method: str, path: str, body=None, raw: bool = False, form=None):
    data = None
    headers = {"Origin": BASE, "User-Agent": "Mozilla/5.0 azura-drill", "Accept": "*/*",
               "Content-Type": "application/json"}
    if form is not None:
        data, headers["Content-Type"] = form["body"], form["content_type"]
    elif body is not None:
        data = json.dumps(body).encode()
    if JAR:
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in JAR.items())
    request = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            for raw_cookie in response.headers.get_all("Set-Cookie") or []:
                name, _, value = raw_cookie.split(";")[0].partition("=")
                JAR[name.strip()] = value.strip()
            payload = response.read()
            result = (response.status, payload if raw else payload.decode("utf-8", "replace"))
    except urllib.error.HTTPError as error:
        result = (error.code, error.read()[:400].decode("utf-8", "replace"))
    except Exception as error:  # noqa: BLE001
        result = ("ERR", f"{type(error).__name__}: {error}")
    print(f"{method} {path} -> {result[0]}")
    if result[0] != 200 and not raw:
        print("      ", str(result[1])[:300])
    return result


def json_call(method: str, path: str, **kwargs):
    status, body = call(method, path, **kwargs)
    try:
        return json.loads(body)
    except Exception:  # noqa: BLE001
        return None


def multipart(field: str, filename: str, blob: bytes):
    boundary = "azuradrill" + uuid.uuid4().hex
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode() + blob + f"\r\n--{boundary}--\r\n".encode()
    return {"body": body, "content_type": f"multipart/form-data; boundary={boundary}"}


def event_tail():
    rows = json_call("GET", f"/backend/api/get-{APP}-backup-event-log-data")
    if not isinstance(rows, list) or not rows:
        return 0, None
    newest = max(rows, key=lambda row: row.get("last_event", ""))
    return len(rows), newest.get("message")


def wait_for_restore(label: str, tries: int = 20) -> float:
    start = time.time()
    for _ in range(tries):
        time.sleep(3)
        rows, message = event_tail()
        print(f"   {label}: {rows} event rows, newest: {str(message)[:90]}")
        if message and any(word in str(message).lower()
                           for word in ("finished", "error", "success")):
            break
    return time.time() - start


def main() -> None:
    email = os.environ.get("AZURA_EMAIL") or sys.exit("set AZURA_EMAIL")
    password = os.environ.get("AZURA_PASSWORD") or sys.exit("set AZURA_PASSWORD")

    print("healthz:", call("GET", "/backend/healthz")[0])
    for attempt in range(1, 4):
        status, _ = call("PUT", "/backend/api/login",
                         {"email": email, "password": password, "auto_login": False})
        if status == 200:
            print(f"   logged in on attempt {attempt}")
            break
        time.sleep(2)  # VALIDATION.md 2.9: the first login after a restart can answer 403
    else:
        sys.exit("login never succeeded")

    before = json_call("GET", "/backend/api/get-profiles")
    print("create internal:", json_call("GET", f"/backend/api/create-{APP}-internal-backup"))
    if call("PUT", f"/backend/api/restore-{APP}-backup", body=True)[0] == 200:
        print(f"   internal restore finished in {wait_for_restore('internal'):.1f}s")
    after = json_call("GET", "/backend/api/get-profiles")
    identical = json.dumps(before, sort_keys=True) == json.dumps(after, sort_keys=True)
    print(f"   payload identical after restore: {identical}")

    print("create external:", json_call("GET", f"/backend/api/create-{APP}-external-backup"))
    status, blob = call("GET", f"/backend/api/download-{APP}-external-backup", raw=True)
    if status != 200:
        sys.exit("no external archive to download")
    print(f"   downloaded {len(blob)} bytes sha256={hashlib.sha256(blob).hexdigest()[:16]}")
    call("PUT", f"/backend/api/upload-{APP}-external-backup",
         form=multipart("backup", f"azura-drill-{APP}.tar.gz", blob))
    if call("PUT", f"/backend/api/restore-{APP}-backup", body=False)[0] == 200:
        print(f"   external restore finished in {wait_for_restore('external'):.1f}s")
    final = json_call("GET", "/backend/api/get-profiles")
    identical = json.dumps(before, sort_keys=True) == json.dumps(final, sort_keys=True)
    print(f"   payload identical after external restore: {identical}")
    print("\nnow check: docker compose logs azura | grep restore_row_rejected")


if __name__ == "__main__":
    main()
