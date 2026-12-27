#!/usr/bin/env python3
"""Tests for the nginx renderer embedded in docker/bin/entrypoint.sh.

The entrypoint renders its templates with a Python heredoc, because `envsubst` cannot
express "every placeholder must have a value" - an unset one silently becomes the empty
string, and inside a nginx config that is either a confusing error three levels deep or a
`server_name` that matches nothing. `bash -n` cannot see any of that, so this file extracts
the heredoc and exercises it.

Runnable two ways, like test_auth_gate.py:

    python3 docker/tests/test_nginx_renderer.py
    python3 -m pytest docker/tests/test_nginx_renderer.py

No dependencies beyond the standard library, and no nginx binary: this checks what the
renderer decides, not whether nginx accepts the result (that is `entrypoint check`, which
runs `nginx -t`).
"""

from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys
import tempfile

ENTRYPOINT = pathlib.Path(__file__).resolve().parent.parent / "bin" / "entrypoint.sh"
TEMPLATES = pathlib.Path(__file__).resolve().parent.parent / "conf" / "nginx"

VALUES = {
    "AZURA_SERVER_NAMES": "azura.example.org",
    "AZURA_HTTP_PORT": "80",
    "AZURA_CERT_DIR": "/etc/letsencrypt/live/azura.example.org",
    "AZURA_ADMIN_EMAIL": "ops@example.org",
    "AZURA_DEFAULT_LOCALE": "en",
    "AZURA_STATIC_ROOT": "/opt/azura/static",
    "AZURA_STATICFILES_ROOT": "/opt/azura/backend/staticfiles",
    "AZURA_MEDIA_ROOT": "/opt/azura/backend/files",
    "AZURA_CERTBOT_WEBROOT": "/var/www/certbot",
}


def renderer_source() -> str:
    """The program between `python - <<'PY'` and the line that is only `PY`."""
    text = ENTRYPOINT.read_text(encoding="utf-8")
    start = text.index("<<'PY'\n") + len("<<'PY'\n")
    end = text.index("\nPY\n", start)
    program = text[start:end]
    compile(program, "entrypoint renderer", "exec")  # a syntax error fails here, loudly
    return program


PROGRAM = renderer_source()


def run(program, template_dir, out, tls, values=None):
    env = dict(os.environ,
               AZURA_TEMPLATE_DIR=str(template_dir),
               AZURA_OUTPUT_DIR=str(out),
               AZURA_TLS_MODE=tls)
    env.update(VALUES if values is None else values)
    return subprocess.run([sys.executable, "-c", program], env=env,
                          capture_output=True, text=True)


def render(tls, values=None):
    out = pathlib.Path(tempfile.mkdtemp(prefix="azura-nginx-"))
    proc = run(PROGRAM, TEMPLATES, out, tls, values)
    return out, proc.stdout, proc.stderr

# --------------------------------------------------------------------------------------
# cases
# --------------------------------------------------------------------------------------

def test_renderer_extracts_and_compiles() -> None:
    assert "AZURA_TEMPLATE_DIR" in PROGRAM and len(PROGRAM.splitlines()) > 40


def test_tls_off_writes_the_plain_site() -> None:
    out, _, err = render("off")
    assert not err, err
    names = {str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()}
    assert names == {
        "nginx.conf",
        "sites-enabled/10-azura.conf",
        "snippets/azura-site.conf",
        "snippets/azura-headers.conf",
        "snippets/azura-proxy.conf",
        "snippets/azura-http-decision.conf",
    }, names
    assert not (out / "sites-enabled" / "20-azura-tls.conf").exists()
    decision = (out / "snippets" / "azura-http-decision.conf").read_text()
    assert "include /run/nginx/snippets/azura-site.conf;" in decision
    code = "\n".join(l for l in decision.splitlines() if not l.lstrip().startswith("#"))
    assert "location" not in code, "the TLS-off decision must add no location of its own"


def test_tls_on_writes_https_and_keeps_the_probe_on_port_80() -> None:
    out, _, err = render("on")
    assert not err, err
    assert (out / "sites-enabled" / "20-azura-tls.conf").is_file()
    decision = (out / "snippets" / "azura-http-decision.conf").read_text()
    assert "include /run/nginx/snippets/azura-site.conf" not in decision
    # A server-level `return` fires in nginx's server-rewrite phase, before any location is
    # looked up, and would swallow the health check. Hence a location.
    assert re.search(r"^\s*location = /nginx-live \{", decision, re.M), decision
    assert re.search(r"^\s*location / \{\s*$", decision, re.M), decision
    assert "return 308 https://$host$request_uri;" in decision
    assert "/var/www/certbot" in decision, "the live location must point at the webroot"


def test_nginx_live_is_defined_exactly_once_per_server() -> None:
    # nginx refuses to start on a duplicate location inside one server block, so in each
    # mode exactly one of the two sources must define it for the port-80 server.
    for tls in ("off", "on"):
        out, _, err = render(tls)
        assert not err, err
        code = (out / "snippets" / "azura-http-decision.conf").read_text()
        code = "\n".join(l for l in code.splitlines() if not l.lstrip().startswith("#"))
        includes_site = "azura-site.conf;" in code
        defines_live = "location = /nginx-live" in code
        assert includes_site != defines_live, f"TLS {tls}: {includes_site=} {defines_live=}"


def test_every_placeholder_gets_a_value() -> None:
    out, _, err = render("off")
    assert not err, err
    for path in out.rglob("*.conf"):
        leftover = re.findall(r"\$\{[A-Z0-9_]+\}", path.read_text(encoding="utf-8"))
        assert not leftover, f"{path.name}: unsubstituted {leftover}"
    site = (out / "snippets" / "azura-site.conf").read_text()
    # lowercase ${...} is nginx's own braced variable syntax and must survive.
    assert "${locale}" in site, "nginx's braced $locale reference must survive rendering"


def test_unknown_placeholder_is_an_error_not_an_empty_string() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        src = pathlib.Path(tmp)
        (src / "snippets").mkdir()
        (src / "nginx.conf").write_text("pid ${AZURA_NOPE};\n", encoding="utf-8")
        (src / "snippets" / "azura-site.conf").write_text("# empty\n", encoding="utf-8")
        proc = run(PROGRAM, src, pathlib.Path(tmp) / "out", "off")
        assert proc.returncode != 0, "an unknown placeholder must abort the render"
        assert "AZURA_NOPE" in proc.stderr, proc.stderr


def test_empty_placeholder_is_an_error() -> None:
    _, _, err = render("off", dict(VALUES, AZURA_SERVER_NAMES=""))
    assert "${AZURA_SERVER_NAMES} has no value" in err, err


def test_paths_and_names_land_in_the_output() -> None:
    out, _, err = render("on")
    assert not err, err
    site = (out / "snippets" / "azura-site.conf").read_text()
    assert "root /opt/azura/static/frontend;" in site
    assert "alias /opt/azura/backend/staticfiles/;" in site
    assert "alias /opt/azura/backend/files/;" in site
    vhost = (out / "sites-enabled" / "10-azura.conf").read_text()
    assert "server_name azura.example.org;" in vhost
    assert "listen 80 default_server;" in vhost
    tls = (out / "sites-enabled" / "20-azura-tls.conf").read_text()
    assert "/etc/letsencrypt/live/azura.example.org/fullchain.pem" in tls


PUBLIC_API_ENDPOINTS = (
    "login", "login-otp", "auto-login", "register", "activate",
    "verify", "reset-request", "reset-password", "ical-feed",
)


def test_root_redirect_is_not_gated_in_the_rewrite_phase() -> None:
    # `return` runs in nginx's rewrite phase, BEFORE the access phase where auth_request
    # is evaluated, so an auth_request above a `return` is dead code - the redirect would
    # fire for every request and the 401/403 error_page would never fire. The gate stands
    # one hop away, in the /<locale>/ location (see the comment in azura-site.conf). This
    # test pins the fix so nobody "hardens" the root location back into an unreachable
    # gate without noticing it does nothing.
    out, _, err = render("off")
    assert not err, err
    site = (out / "snippets" / "azura-site.conf").read_text()
    block = site.split("location = / {", 1)[1].split("}", 1)[0]
    assert "auth_request" not in block, block
    assert "return 302 /" in block, block


def test_public_endpoints_carry_the_same_snippets_as_the_gated_backend() -> None:
    # A login POST and an authenticated API call must come back with the same headers -
    # azura-proxy.conf's own comment asks for that, and prompt-2-validation.md §3 checks
    # it. Every public endpoint therefore includes both snippets; none of them may grow
    # an auth_request (they are what makes a login page possible at all).
    out, _, err = render("off")
    assert not err, err
    site = (out / "snippets" / "azura-site.conf").read_text()
    for name in PUBLIC_API_ENDPOINTS:
        line = next((l for l in site.splitlines()
                     if l.startswith(f"location ^~ /backend/api/{name} ")), None)
        assert line is not None, f"no location for /backend/api/{name}"
        assert "azura-headers.conf" in line, name
        assert "azura-proxy.conf" in line, name
        assert "auth_request" not in line, f"{name} must stay public"
    healthz = site.split("location = /backend/healthz {", 1)[1].split("}", 1)[0]
    assert "azura-headers.conf" in healthz, healthz
    assert "azura-proxy.conf" in healthz, healthz
    gated = site.split("location ^~ /backend/ {", 1)[1].split("\n}", 1)[0]
    assert "auth_request /_gate/check;" in gated, "the gated /backend/ lost its gate"


def test_proxy_hides_the_headers_django_already_sends() -> None:
    # Django's SecurityMiddleware (HSTS, settings/prod.py:68), XFrameOptionsMiddleware
    # (X_FRAME_OPTIONS=DENY, settings/prod.py:88) and SecurityMiddleware's XCTO /
    # Referrer-Policy / COOP / CORP copies emit those headers on every proxied
    # response. If nginx adds them on top, every proxied response carries two of each
    # with disagreeing values (XFO/HSTS) or free to drift (the rest) - prompt-2-
    # validation.md §3 "no header applied twice". Measured 2026-12-27: the first live
    # run showed XCTO/Referrer-Policy/COOP/CORP still doubled until they joined the
    # hide list (docker/VALIDATION.md §2.7).
    # Vary must NOT be hidden: Django's `Vary: Cookie` is a cache key the frontend uses.
    out, _, err = render("off")
    assert not err, err
    proxy = (out / "snippets" / "azura-proxy.conf").read_text()
    for header in ("X-Frame-Options", "Strict-Transport-Security",
                   "X-Content-Type-Options", "Referrer-Policy",
                   "Cross-Origin-Opener-Policy", "Cross-Origin-Resource-Policy"):
        assert f"proxy_hide_header {header};" in proxy, f"{header} not hidden"
    assert "proxy_hide_header Vary" not in proxy


def test_gate_refusals_redirect_with_a_real_location_header() -> None:
    # `error_page 401 403 =302 /portal/;` looks right and is not: =code changes the
    # response code but the URI target is an INTERNAL redirect, so the client receives
    # a 302 with no Location and the target's body (measured 2026-12-27, nginx
    # 1.26.3 - anonymous GET /en/ answered exactly that, VALIDATION.md §2.8). The
    # named location's `return 302` produces a proper redirect; both gated shell
    # locations must use it, and @portal_login must exist to serve them.
    out, _, err = render("off")
    assert not err, err
    site = (out / "snippets" / "azura-site.conf").read_text()
    # Directive lines only - the explanatory comments above the locations quote the
    # broken form on purpose, and this pin is about what nginx will execute.
    code = "\n".join(line for line in site.splitlines()
                     if not line.strip().startswith("#"))
    assert "location @portal_login {" in code
    assert "=302 /portal/" not in code, (
        "=302 with a URI target yields a 302 without Location - use @portal_login")
    assert code.count("error_page 401 403 = @portal_login;") == 2, (
        "both the hashed-asset and the locale location must refuse via @portal_login")


def test_every_nginx_temp_path_is_under_run_in_both_modes() -> None:
    # nginx creates ALL five temp directories at startup, falling back to the
    # compiled-in default for any the config does not set - /var/lib/nginx/* on
    # Debian, which a read-only root cannot mkdir. Measured 2026-12-27: nginx
    # died with mkdir() "/var/lib/nginx/fastcgi" failed (30: Read-only file
    # system) until fastcgi/uwsgi/scgi were added to nginx.conf
    # (docker/VALIDATION.md §2.6).
    for tls in ("off", "on"):
        out, _, err = render(tls)
        assert not err, err
        conf = (out / "nginx.conf").read_text(encoding="utf-8")
        for directive in ("client_body_temp_path", "proxy_temp_path",
                          "fastcgi_temp_path", "uwsgi_temp_path", "scgi_temp_path"):
            assert re.search(rf"{directive}\s+/run/nginx/", conf), (
                f"{directive} missing or not under /run/nginx in TLS mode {tls}")


def test_health_endpoint_sends_cache_control_once() -> None:
    # Every other proxied route lets Django own Cache-Control (azura-proxy.conf says so),
    # but the health location declares its own `no-store` - and backend/health.py sends
    # `no-store` too. Measured on the live container 2026-12-27: `GET /backend/healthz`
    # answered with two identical Cache-Control headers, which is exactly the "no header
    # applied twice" rule prompt-2-validation.md §3 asks for. The location hides the
    # upstream copy, so nginx owns the header on this route and nobody gets two.
    out, _, err = render("off")
    assert not err, err
    site = (out / "snippets" / "azura-site.conf").read_text()
    healthz = site.split("location = /backend/healthz {", 1)[1].split("}", 1)[0]
    assert 'add_header Cache-Control "no-store";' in healthz, healthz
    assert "proxy_hide_header Cache-Control;" in healthz, (
        "the health location adds Cache-Control, so it must hide the upstream copy")
    # ...and only this location: on every other proxied route Django keeps its header.
    gated = site.split("location ^~ /backend/ {", 1)[1].split("\n}", 1)[0]
    assert "proxy_hide_header Cache-Control" not in gated, (
        "the gated /backend/ must not hide Django's cache headers")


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
