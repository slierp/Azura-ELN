# Azura ELN

Electronic Lab Notebook (ELN) and Advanced Planning and Scheduling (APS) software

Azura ELN integrates experiment management and task scheduling into one collaboration platform. Its functionalities are:
* Electronic Lab Notebook (ELN)
* Advanced Planning and Scheduling (APS)
* Facilities management
* Data export and reporting
* Support for internationalization
* Access security and data encryption

# How to deploy Azura ELN
Azura ELN uses a combination of Angular, Django and Postgres and can be deployed in any environment that is supported by these technologies. Two routes are supported:

* **Docker (recommended)** - a single hardened container that runs nginx, the Django/uwsgi backend and the JWT auth gate, and serves both the portal and the frontend. Only Docker needs to be installed on the host; the quick start is below and the full reference is [docker/README.md](docker/README.md).
* **Manual installation** - a Linux Ubuntu server environment, UWSGI for deploying the backend and Apache for deploying the frontend, built by hand. The sections from [Server requirements](#server-requirements) onwards describe this route.

## Deploying with Docker

The image builds both Angular applications, compiles the scheduler with Cython and collects the static files in three stages, then runs one container with a read-only root filesystem, all capabilities dropped except a short justified list, a default-deny nftables input policy and a loopback-only bind for the backend. Only nginx publishes a port.

### Quick start

```bash
cd docker
cp conf/azura.env.example .env       # then fill in the blanks
docker compose build
docker compose run --rm azura check  # env + `nginx -t` + `manage.py check --deploy`, no server
docker compose up -d
docker compose logs -f azura
```

`check` is worth running before `up`: it is the only place that reports a missing environment variable, an unrenderable nginx template and a Django deployment warning in one pass, without the container restarting underneath you.

The first thing to do once it answers is create a login:

```bash
docker compose run --rm azura manage createsuperuser
```

That account cannot sign in yet. `createsuperuser` never sets `email_verified` - the model default is false (`backend/shared/models.py:16`) - and `login` refuses an unverified account with `403 Email address not verified!` (`backend/shared/views.py:483-485`, pinned by `tests/test_shared_auth.py:376`). So the step after `createsuperuser` is to activate the account with `backend/scripts/activate_user.py`, which prints the row it matched, asks for confirmation and then sets `email_verified` and `is_active` to true in one transaction. The entrypoint only accepts `serve`, `manage` and `check`, so run it by replacing the entrypoint of a one-off container; `.env` is still loaded, which means the `AZURA_DB_*` prompts arrive pre-filled and only the address is really asked for:

```bash
docker compose run --rm --entrypoint /opt/azura/venv/bin/python azura \
    /opt/azura/backend/scripts/activate_user.py --email you@example.org
```

The script imports no Django and reads no settings file; it asks for host, port, database, user and password (un echoed) and takes `AZURA_DB_*` as the defaults. Add `--yes` to skip the confirmation. See [docker/README.md](docker/README.md), "Activating the account you just created", for the same step and what it does to outstanding activation tokens.

### Settings

Everything lives in `docker/.env` and is documented in `docker/conf/azura.env.example`. The container refuses to start without `AZURA_SECRET_KEY`, `AZURA_ALLOWED_HOSTS`, `AZURA_BACKUP_ENCRYPTION_KEY` and the `AZURA_DB_*` database settings. Note that `AZURA_SERVER_NAMES` (nginx) and `AZURA_ALLOWED_HOSTS` (Django) have to list the same names, and that `AZURA_BACKUP_ENCRYPTION_KEY` is not free to change once backups exist.

For a trial install, a throw-away PostgreSQL container comes with the image and is started with a compose profile:

```bash
docker compose --profile local-db up -d
```

It has no backup job, no tuning and no TLS, so it is not for real data. Otherwise leave the profile alone and point `AZURA_DB_HOST` at the PostgreSQL you already run; the entrypoint waits for that host and port to accept connections before it runs migrations.

### Certificates

`AZURA_TLS` selects the mode: `on` serves the site on 443 and redirects port 80, `off` serves plain HTTP only, and `auto` (the default) decides at boot by whether a certificate exists. A first deployment therefore comes up over plain HTTP, obtains a certificate through the `letsencrypt` and `certbot-webroot` volumes it shares with certbot, and is https after the next `docker compose up -d`. The certbot issue and renewal commands are in [docker/README.md](docker/README.md).

### Upgrades, logs and day to day

A deploy is `docker compose build && docker compose up -d`; migrations run at boot. Uploads and the application log live in named volumes (`azura-files`, `azura-logs`), so a rebuild cannot lose them.

```bash
docker compose logs -f azura                    # nginx, uwsgi and the gate, interleaved
docker compose exec azura supervisorctl -c /etc/azura/supervisord.conf status
docker compose run --rm azura check             # validate a config change before shipping it
```

[docker/README.md](docker/README.md) covers the architecture, the auth gate, the firewall, health checks and a troubleshooting table; `docker/VALIDATION.md` is the dated record of what has been measured.

## Manual deployment

The rest of this README describes the manual route: a Linux Ubuntu server environment, UWSGI for deploying the backend and Apache or nginx for deploying the frontend, with the JWT gate in `docker/bin/auth_gate.py` verifying the session cookie in front of it.

## Server requirements
* Postgres, UWSGI and Python installed, plus a proxy for the frontend: Apache on its own, or nginx if you want the [JWT gate](#jwt-authentication-with-the-python-gate) in front of the application
* A working setup for outgoing email
* Firewall and automatic updates enabled (recommended)

## Building the frontend, portal and backend
The frontend and portal can be built using the following command

`ng build --localize`

For the backend it is recommended to compile the code using Cython, using setup.py in the cython folder.

`python3 setup.py build_ext --inplace`

## Postgres setup example
Use commands such as in the example below to setup the Postgres user and database.

`sudo -u postgres psql`

`CREATE DATABASE example;`
`CREATE USER user WITH PASSWORD 'PASSWORD';`
`ALTER ROLE user SET client_encoding TO 'utf8';`
`ALTER ROLE user SET default_transaction_isolation TO 'read committed';`
`ALTER ROLE user SET timezone TO 'UTC';`
`GRANT ALL PRIVILEGES ON DATABASE example TO user;`
`ALTER DATABASE example OWNER TO user;`

## UWSGI setup example
Create a non-sudo account for running the UWSGI daemon and create a virtualenv in which Django can run.

`python3 -m virtualenv venv`

`source venv/bin/activate`

`pip install Django psycopg2 djangorestframework django-cors-headers PyJWT django-filter django-sslserver six multiprocess`

Copy the compiled backend files to a directory accessible to the non-sudo account, change the Django settings file to match the Postgres setup and then initialize the database using the following commands.

`python manage.py makemigrations`

`python manage.py migrate`

Then create the first administrator, and activate it. `createsuperuser` never sets `email_verified` - the model default is false (`shared/models.py:16`) - and `login` refuses an unverified account with `403 Email address not verified!` (`shared/views.py:483-485`), so the second command is not optional:

`python manage.py createsuperuser`

`python scripts/activate_user.py --email you@example.org`

`scripts/activate_user.py` (run from the `backend/` directory, inside the virtualenv) is standalone - no Django, no settings import - and asks for the database host, port, name, user and password, i.e. the same values as in the Django settings, with `AZURA_DB_*` offered as the defaults. It prints the row it matched and asks before it writes; `--yes` skips that prompt for use in a provisioning script.

Create a UWGI daemon using the uwsgi.ini example to run the main Django application and a mule process for scheduling.mule. The mule daemon performs daily schedule updates.

## Apache setup example

Place the frontend and portal builds in the appropriate folder for Apache, making sure that your-domain/portal/ leads to the portal build. To prevent direct access to the frontend before user authentication has taken place, it is recommended to redirect the user if no authentication token is present. Django creates such tokens after user authentication, the values of which are set in its settings file. If the server is accessible outside the local network, then make sure that SSL is working.

## JWT authentication with the Python gate

The session cookie Django sets on login is an HS256 JWT signed with `SECRET_KEY`. `docker/bin/auth_gate.py` is what verifies it in front of the application, and it is the same service the Docker image runs - the checks it makes and the ones Django makes in `shared/views.py:check_authentication` are the same list on purpose, so the proxy and the API cannot drift apart on what a valid session means.

It replaces the third-party `mod_authnz_jwt` module the old host used: that module is not in the Debian or Ubuntu repositories, does not track modern OpenSSL, and verified the token on the frontend vhost only, while the API proxy in front of uwsgi checked nothing but a cookie name. The gate verifies the signature instead of trusting the name.

It answers nginx's `auth_request` subrequests with a status code and nothing else:

| Answer | Meaning |
| --- | --- |
| `204` | allow - the cookie is an unexpired JWT signed with `AZURA_SECRET_KEY` and carries the claims the API requires (`id`, `tag`, `exp`, `stf`, `spr`, `res`, `acc`) |
| `401` | no credentials present |
| `403` | credentials present but refused: bad signature, expired, missing claim, or a rejected access-cookie value |
| `500` | the gate is misconfigured. It never fails open |

It is standard library plus PyJWT (already in `backend/requirements.txt`), so it runs in the same virtualenv as Django, and it logs only the outcome of a decision - never the token, which is a bearer credential.

### Running it on the host

```bash
source venv/bin/activate
pip install PyJWT
python3 docker/bin/auth_gate.py --host 127.0.0.1 --port 8124
```

| Variable | Default | Purpose |
| --- | --- | --- |
| `AZURA_SECRET_KEY` | - | the signing key, i.e. Django's `SECRET_KEY`. Required: the gate refuses to start without it rather than accept everything |
| `AZURA_GATE_HOST` / `AZURA_GATE_PORT` | `127.0.0.1` / `8124` | where it listens. It refuses a non-loopback bind, because a gate reachable from outside answers "is this authenticated?" to anyone |
| `AZURA_HTTP_ONLY_COOKIE` | `http-only-insecure` | name of the session cookie |
| `AZURA_ACCESS_COOKIE` | `cookie-Zqj5YCJlIUxyKfq` | name of the second cookie the frontend carries |
| `AZURA_ACCESS_COOKIE_VALUES` | empty | values to require on that cookie. Empty - the shipped default - means the gate checks the signed JWT only, since that cookie travels in the clear and Django enforces the privilege levels itself |
| `AZURA_AUTH_REQUIRED_CLAIMS` | `id,tag,exp,stf,spr,res,acc` | claims a token must carry to be accepted |

Wrap it in a unit so it survives a reboot (`/etc/systemd/system/azura-gate.service`); it logs to stderr and exits cleanly on SIGTERM:

```ini
[Unit]
Description=Azura ELN JWT auth gate
After=network.target

[Service]
EnvironmentFile=/etc/azura/azura.env
ExecStart=/opt/azura/venv/bin/python /opt/azura/bin/auth_gate.py
User=www-data
Restart=always
NoNewPrivileges=true
ProtectSystem=strict
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

systemd reads the `EnvironmentFile` as root before dropping to `User=`, so keep that file `0600` and root-owned: it holds `AZURA_SECRET_KEY`, which is every session cookie in the deployment.

### Pointing the proxy at it

`auth_request` is compiled into the nginx packages Debian and Ubuntu ship - `nginx -V` prints `--with-http_auth_request_module` - so there is no module to install. The complete, tested policy is `docker/conf/nginx/snippets/azura-site.conf`; the shape of it is:

```nginx
upstream azura_gate    { server 127.0.0.1:8124; keepalive 16; }
upstream azura_backend { server 127.0.0.1:8000; keepalive 8;  }

# The subrequest carries the original headers and never the body.
location = /_gate/check {
    internal;
    proxy_pass http://azura_gate/check;
    proxy_pass_request_body off;
    proxy_set_header Content-Length "";
    proxy_set_header X-Original-Method $request_method;
    proxy_set_header X-Original-URI $request_uri;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
}

# The API: refusals keep Django's own error shape, so the frontend's
# session-expiry interceptor behaves as it does for a Django 401.
location /backend/ {
    auth_request /_gate/check;
    error_page 401 = @gate_unauthenticated;
    error_page 403 = @gate_forbidden;
    proxy_pass http://azura_backend/;
}

# The application shell: an ended session is sent to the login app.
location ~ ^/(?<locale>de|en|es|fr|it|nl|pt)(?<rest>/.*)?$ {
    auth_request /_gate/check;
    error_page 401 403 = @portal_login;
    root /srv/azura/frontend;
    try_files $uri $uri/index.html /$locale/index.html;
}
```

Public, because the browser cannot already have a session when it asks for them: `/portal/` (the login application), the collected static files, and the endpoints the login flow needs - `/backend/api/login`, `login-otp`, `auto-login`, `register`, `activate`, `verify`, `reset-request`, `reset-password` and `ical-feed`, which carries its own token. Everything else, including `/files/` uploads and the `/<locale>/` application itself, is behind the gate.

Two things to know when you copy that file. `auth_request` **fails closed**, so bring the gate up before the proxy or every gated path answers 500 for the window in between (the container orders this with supervisord `priority`). And the snippets include one another from `/run/nginx/snippets/` because the container runs a read-only root filesystem; on a host, place them where nginx can read them and adjust the include paths.

The decision logic is a pure function with no server, sockets or database in it, so it can be checked on the spot after an install:

```bash
python3 docker/tests/test_auth_gate.py    # signature, exp, claims, alg=none, fail-closed
```

`docker/README.md` has the reasoning behind the policy - which paths are gated, why `/` is not, and what the gate does differently from the host it replaced.
