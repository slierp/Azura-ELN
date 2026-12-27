# syntax=docker/dockerfile:1
# ---------------------------------------------------------------------------------------
# Azura ELN - one container, three processes.
#
#   nginx     the only published listener; serves the two Angular artefacts and proxies
#             everything that can touch data (docker/conf/nginx/)
#   uwsgi     Django, 4 workers + 1 scheduler mule, dropped to uid `uwsgi`
#             (docker/conf/uwsgi.ini)
#   gate      JWT verification for nginx's auth_request (docker/bin/auth_gate.py)
#
# Build context is the REPOSITORY ROOT, not this directory, because the three applications
# are siblings of docker/. From the repository root:
#
#     docker build -f docker/Dockerfile -t azura-eln:local .
#
# (docker-compose.yml does exactly this; use it instead of typing the command.)
#
# Three stages, so the compiler toolchain and the node_modules never reach what runs:
#
#   web       node 22 - `npm ci` + `npm run build` for the frontend and the portal. Both
#             emit static files: the frontend is an i18n build (dist/frontend/browser
#             with one directory per language) and the portal additionally gains the root
#             index.html its own scripts/add-root-index.mjs writes.
#   backend   CPython 3.14 on Debian 13 - the venv, then the scheduler-only Cython pass
#             (docker/cython/setup_scheduling.py), then collectstatic.
#   runtime   the same base, plus nginx + supervisor + nftables; no compilers, no node.
#
# Assumptions worth knowing before you change anything:
#
#   * Both Python stages are FROM THE SAME BASE IMAGE, and that has to stay true: the venv
#     is built in `backend` and copied into `runtime`, and a venv is a symlink to an
#     interpreter plus a pyvenv.cfg naming its version. Same base, same interpreter, same
#     /usr/local/bin/python3.14.
#   * That interpreter is why the base is `python:3.14-slim-trixie` and not plain
#     `debian:trixie-slim`: backend/requirements.txt is resolved for CPython 3.14, and
#     cryptography 51.0.1 publishes cp314 wheels only (checked on PyPI, 2026-12-27). On
#     Debian 13's Python 3.13 pip would fall back to the sdist and want a Rust toolchain.
#     A future pin that needs another interpreter means changing PYTHON_BASE and rebuilding
#     both stages - `docker compose build` then does that, it is just not free.
#   * psycopg is installed as [binary], so no libpq is needed at runtime.
#   * Everything under /opt/azura is root-owned and not writable by the user the code runs
#     as, except files/ and logs/, which are volumes (backend/docs/deployment.md §3.1). The
#     entrypoint fixes their ownership at boot because a mounted volume arrives as root.
# ---------------------------------------------------------------------------------------

ARG PYTHON_BASE=3.14-slim-trixie
ARG NODE_RELEASE=22-bookworm-slim

# ---------------------------------------------------------------------------------------
# Stage 1: the static artefacts
# ---------------------------------------------------------------------------------------
FROM node:${NODE_RELEASE} AS web

WORKDIR /src

# Lock files first: dependency installation is then a cached layer that a source-only
# change does not invalidate. `ci` rather than `install` because a lock file is committed
# for both projects and an unlocked resolve is not reproducible.
COPY frontend/package.json frontend/package-lock.json frontend/
RUN cd frontend && npm ci --no-audit --no-fund

COPY portal/package.json portal/package-lock.json portal/
RUN cd portal && npm ci --no-audit --no-fund

COPY frontend/ frontend/
RUN cd frontend && npm run build

COPY portal/ portal/
RUN cd portal && npm run build

# The two trees nginx serves are picked up in the runtime stage:
#   /opt/azura/static/frontend/<locale>/...   base href="/nl/" (the i18n build)
#   /opt/azura/static/portal/...              mounted at /portal/

# ---------------------------------------------------------------------------------------
# Stage 2: the Python side - venv, the scheduler-only Cython pass, collectstatic
# ---------------------------------------------------------------------------------------
FROM python:${PYTHON_BASE} AS backend

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

# The base already provides CPython 3.14, pip and venv. What has to be added is a C
# compiler: uwsgi is distributed as an sdist (measured on PyPI: no wheels at all), and the
# Cython pass compiles C. Nothing else needs building - numpy, pandas, pillow, cffi and
# cryptography all publish cp314 manylinux wheels.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
         build-essential ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/azura

COPY backend/ backend/
COPY docker/conf/requirements-deploy.txt docker/conf/requirements-deploy.txt

RUN python -m venv /opt/azura/venv \
    && /opt/azura/venv/bin/pip install --upgrade pip setuptools wheel \
    && /opt/azura/venv/bin/pip install -r backend/requirements.txt \
    && /opt/azura/venv/bin/pip install -r docker/conf/requirements-deploy.txt \
    && /opt/azura/venv/bin/pip check

# ------------------------------------------------------------------------------------
# Cython: the scheduling app ONLY (prompt.txt §3). Everything else stays plain Python.
#
#   build_ext --inplace  compiles scheduling/*.py into scheduling/*.so inside the tree
#   prune                deletes the .py and generated .c of a module ONLY where the .so
#                        exists, so what is left on disk is exactly what will be imported
#
# One module is deliberately left as source: scheduling/views.py uses a starred exception
# tuple (`except (KeyError, X.DoesNotExist, Y.DoesNotExist, *LOOKUP_ERRORS)`), which CPython
# accepts since PEP 654 and Cython 3.3.2 refuses to translate (measured 2026-12-27). The
# build script detects it by parsing the module, prints it on stderr, and excludes that one
# file from the build AND from the prune - the scheduler still works, and the log says why
# one file is readable. See docker/README.md, "What is and is not compiled".
# ------------------------------------------------------------------------------------
COPY docker/cython/setup_scheduling.py docker/cython/setup_scheduling.py
# The §7 option B guard (docker/tests/test_cython_guard.py): pins the Cython skip set to
# EXACTLY scheduling/views.py and fails the build when a second module grows a starred
# exception tuple, or when views.py itself becomes compilable without the recorded
# decision (README, this comment) being updated. It runs after build_ext - while the
# .so files exist next to their sources - and before prune, which deletes the sources
# the guard needs to enumerate. Standalone by design: the image has no pytest.
COPY docker/tests/test_cython_guard.py docker/tests/test_cython_guard.py
RUN cd /opt/azura/backend \
    && /opt/azura/venv/bin/python /opt/azura/docker/cython/setup_scheduling.py build_ext --inplace \
    && /opt/azura/venv/bin/python /opt/azura/docker/tests/test_cython_guard.py /opt/azura/backend \
    && /opt/azura/venv/bin/python /opt/azura/docker/cython/setup_scheduling.py prune \
    && rm -rf build \
    && ls -1 scheduling/*.so | wc -l

# STATIC_ROOT; backend/docs/deployment.md §3.1 says the proxy serves these, and nginx's
# /static/ location does. The dev flavour is enough here: collectstatic touches no
# database and no secrets, while the prod flavour refuses to import settings without them.
RUN cd /opt/azura/backend \
    && AZURA_SETTINGS_FLAVOUR=dev /opt/azura/venv/bin/python manage.py collectstatic --noinput

# ---------------------------------------------------------------------------------------
# Stage 3: runtime
# ---------------------------------------------------------------------------------------
FROM python:${PYTHON_BASE} AS runtime

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AZURA_SETTINGS_FLAVOUR=prod

# nginx     <- the published listener. Debian's nginx build is compiled with
#              --with-http_auth_request_module, which is what the gate plugs into; `nginx -V`
#              inside the running container prints it, and there is no separate package to
#              install (unlike the old host's third-party mod_authnz_jwt).
# supervisor <- owns the three processes and their log routing; it is the Debian package
#              rather than a pip install because that is what ships /usr/bin/supervisord.
# nftables  <- docker/bin/firewall.sh.
# The interpreter itself comes from the base image, which is the point: it is the same one
# the venv in the `backend` stage was built against.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
         ca-certificates nginx nftables supervisor tzdata \
    && rm -rf /var/lib/apt/lists/*

# The user uwsgi.ini names (uid = uwsgi / gid = uwsgi) and the one the Django code runs as.
# Fixed ids so a bind-mounted volume keeps its ownership across rebuilds.
RUN groupadd --system --gid 990 uwsgi \
    && useradd --system --uid 990 --gid uwsgi --home-dir /nonexistent \
                --shell /usr/sbin/nologin --no-create-home uwsgi

# Application tree: root-owned, world-readable, writable by nobody. The two directories
# the code writes are created here and handed to uwsgi; at runtime they are volumes.
COPY --from=backend /opt/azura/venv            /opt/azura/venv
COPY --from=backend /opt/azura/backend         /opt/azura/backend
COPY --from=web     /src/frontend/dist/frontend/browser /opt/azura/static/frontend
COPY --from=web     /src/portal/dist/portal/browser     /opt/azura/static/portal

COPY docker/bin /opt/azura/bin
COPY docker/conf/uwsgi.ini          /etc/azura/uwsgi.ini
COPY docker/conf/supervisord.conf   /etc/azura/supervisord.conf

# The python start-up shim (docker/lib/sitecustomize.py): it pins multiprocessing to `fork`,
# which is what shared/backup.py's restore process and scheduling/services.py need, and which
# Python 3.14 stopped doing on its own. `site` imports `sitecustomize` from PYTHONPATH at
# interpreter start-up - including inside uwsgi's embedded interpreter (measured), so this
# covers the boot-time manage.py runs, uwsgi master/workers/mule and an operator's shell.
# Keep this directory free of anything that could shadow a stdlib or site-packages name.
COPY docker/lib/sitecustomize.py    /opt/azura/lib/sitecustomize.py
ENV PYTHONPATH=/opt/azura/lib

# The nginx templates stay in /opt/azura/conf (read-only source); the rendered, live tree
# is /run/nginx, which is what makes a read-only root filesystem workable.
COPY docker/conf/nginx /opt/azura/conf/nginx

# MEDIA_ROOT is the one writable tree that nginx also reads (the gated /files/ location),
# so its group is www-data and it carries setgid: uploads Django creates land in that group
# and stay group-readable instead of turning into 403s at the proxy. entrypoint.sh repeats
# the same two chowns at boot, because a mounted volume arrives owned by root. logs/ stays
# private to the application user - nothing else reads Django's log.
RUN chmod 0755 /opt/azura/bin/*.sh /opt/azura/bin/*.py \
    && mkdir -p /opt/azura/backend/files/backups /opt/azura/backend/logs /var/www/certbot \
    && chown -R uwsgi:uwsgi /opt/azura/backend/logs /var/www/certbot \
    && chmod 0750 /opt/azura/backend/logs \
    && chown -R uwsgi:www-data /opt/azura/backend/files \
    && chmod 2750 /opt/azura/backend/files

EXPOSE 80 443

# docker/bin/healthcheck.py asks nginx, uwsgi and the gate. start-period is generous on
# purpose: /healthz runs SELECT 1, so it stays unhealthy until the boot-time migrations
# have had their chance and the database is answering.
HEALTHCHECK --interval=30s --timeout=15s --start-period=120s --retries=3 \
    CMD /opt/azura/venv/bin/python /opt/azura/bin/healthcheck.py

ENTRYPOINT ["/opt/azura/bin/entrypoint.sh"]
CMD ["serve"]

