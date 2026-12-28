#!/usr/bin/env python
"""Activate one Azura ELN account by e-mail: force `email_verified` and `is_active` to true.

Standalone operator tool - one PostgreSQL driver, no Django, no settings import. It uses
`psycopg` (v3), the driver the project pins in `requirements.in` / `requirements.txt`,
through its DB-API 2.0 interface (`connect` / `cursor` / `execute` / `commit`), which is
the psycopg2 calling style; nothing is read from `backend/settings_local.py`, and the
`AZURA_DB_*` environment variables serve ONLY as the defaults offered at the prompts. So
it runs against any database carrying the Azura schema (`shared_user` with `email`,
`is_active` and `email_verified` - see `shared/models.py`).

Usage::

    cd /home/ronald/git/Azura-ELN/backend
    python scripts/activate_user.py                    # every detail is asked for
    python scripts/activate_user.py --email jdoe@lab.example --yes
    AZURA_DB_HOST=192.168.2.25 AZURA_DB_NAME=localhostdb AZURA_DB_PASSWORD=*** \\
        python scripts/activate_user.py --email jdoe@lab.example

A `--password` flag exists but is hidden from `--help`: a password on the command line
lands in the shell history and in the process list, so prefer the un-echoed prompt
(`getpass`) or `AZURA_DB_PASSWORD`.

Order of operations: connect, check the database really is the one named and really has
the columns, resolve the address (exact match, then case-insensitive, then - if nothing
matches - a partial search that is only *shown*, never written to), print the row as it
stands, ask for confirmation, and only then run

    UPDATE shared_user SET is_active = true, email_verified = true WHERE id = %s

in one transaction, re-read the row to prove the write landed, and commit.

Note the case asymmetry between resolving an address here and typing it at the login form:
`login` matches `email` exactly (`shared/views.py`, no `iexact`), so if the address was found
by the case-insensitive pass, the user has to sign in with the spelling this script prints.

Two consequences worth knowing before running it (`docs/api/shared.md`):

  * `TokenGenerator` hashes `is_active` and `EmailTokenGenerator` hashes
    `email_verified`, so flipping the flags invalidates any activation or verification
    link outstanding for that account. That is the wanted behaviour - an active,
    verified account has no business holding a pending token.
  * `password`, `otp_base32` and `openid` are untouched, so a user who set a password
    before being deactivated keeps it, and every existing session cookie still works.

Exit code: 0 when the account is active and verified afterwards (including "it already
was, nothing to do"), 1 when nothing could be done (unreachable database, unknown or
ambiguous address, write refused), 2 on misuse (no driver importable, cancelled at a
prompt, Ctrl-C).
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable
from getpass import getpass
from typing import Any

USER_TABLE = "shared_user"

# The columns the script cannot work without. A database missing one of them is not an
# Azura database, and the UPDATE would otherwise fail with a bare ProgrammingError.
REQUIRED_COLUMNS = frozenset({"email", "is_active", "email_verified"})

SELECT_COLUMNS = """
    id, name, username, email, is_staff, is_superuser,
    is_active, email_verified, date_joined, last_login
"""

COLUMNS_SQL = """
    select column_name
    from information_schema.columns
    where table_schema = current_schema() and table_name = %s
"""

SELECT_BY_EMAIL_SQL = f"select {SELECT_COLUMNS} from {USER_TABLE} where email = %s"
# `email` is only unique case-sensitively (models.py also constrains the *pair*
# (lower(name), lower(email))), so a case-insensitive lookup can still return several
# rows. `activate()` refuses to guess in that case and lists the candidates instead.
SELECT_BY_EMAIL_CI_SQL = f"select {SELECT_COLUMNS} from {USER_TABLE} where lower(email) = lower(%s)"
SELECT_SIMILAR_SQL = f"select {SELECT_COLUMNS} from {USER_TABLE} where email ilike %s order by email limit 20"
UPDATE_SQL = f"update {USER_TABLE} set is_active = true, email_verified = true where id = %s"

STATE_LABELS = (
    ("id", "id"),
    ("name", "name"),
    ("username", "username"),
    ("email", "e-mail"),
    ("is_active", "is_active"),
    ("email_verified", "email_verified"),
    ("is_staff", "is_staff"),
    ("is_superuser", "is_superuser"),
    ("date_joined", "date_joined"),
    ("last_login", "last_login"),
)


def load_driver() -> tuple[Any, str]:
    """Return the DB-API module to connect with and a label naming it.

    psycopg 3 is the only driver used: it is what `requirements.in` pins
    (`psycopg[binary]>=3.1.12,<4`). psycopg2 is deliberately NOT imported - the guard
    `tests/test_dependencies.py::test_every_third_party_import_is_declared` rejects an
    import of a package no manifest declares, and a second driver for a nine-statement
    script is not worth declaring. psycopg 3 speaks the same DB-API 2.0 dialect this
    script needs, so the code below is psycopg2-shaped throughout.
    """
    try:
        import psycopg
    except ModuleNotFoundError:
        print(
            "psycopg is not importable. The project pins it in requirements.txt; install "
            'with `pip install -r requirements.txt` (or `pip install "psycopg[binary]"`).',
            file=sys.stderr,
        )
        raise SystemExit(2) from None
    return psycopg, f"psycopg {psycopg.__version__}"


def ask(label: str, default: str = "", secret: bool = False) -> str:
    """Prompt for one value. A set `default` is shown in brackets and used on an empty answer.

    When stdin is not a terminal there is nobody to answer, so a default that came from a
    flag or an `AZURA_DB_*` variable is taken as-is and echoed back (masked when secret) -
    that is what keeps the script usable from a pipe or a cron entry.
    """
    if default and not sys.stdin.isatty():
        print(f"{label}: {'*' * 8 if secret else default}")
        return default
    prompt_func: Callable[[str], str] = getpass if secret else input
    value = prompt_func(f"{label}{f' [{default}]' if default else ''}: ").strip()
    return value or default


def ask_required(label: str, default: str = "") -> str:
    """Prompt until a non-empty answer is given."""
    while True:
        value = ask(label, default=default)
        if value:
            return value
        print("  a value is required here - this one has no safe default.", file=sys.stderr)


def connection_details(args: argparse.Namespace) -> dict[str, str]:
    """Collect the five login values, preferring flags, then `AZURA_DB_*`, then the prompt."""
    env = os.environ.get
    password = args.password if args.password is not None else env("AZURA_DB_PASSWORD", "")
    return {
        "host": ask("Database host", default=args.host or env("AZURA_DB_HOST", "localhost")),
        "port": ask("Database port", default=args.port or env("AZURA_DB_PORT", "5432")),
        "database": ask("Database name", default=args.database or env("AZURA_DB_NAME", "localhostdb")),
        "user": ask("Database user", default=args.dbuser or env("AZURA_DB_USER", "postgres")),
        # An empty password is legitimate (peer / trust auth), so this one is not required.
        "password": ask("Database password", default=password, secret=True),
    }


def fetch_rows(cursor: Any, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
    """Run one SELECT and return it keyed by column name (the order comes from the driver)."""
    cursor.execute(sql, params)
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def print_state(row: dict[str, Any]) -> None:
    for key, label in STATE_LABELS:
        print(f"    {label:<16} {row[key]}")


def print_candidates(rows: list[dict[str, Any]]) -> None:
    for row in rows:
        print(f"    {row['email']:<40} name={row['name']}  id={row['id']}")


def check_schema(cursor: Any) -> str | None:
    """Return None when the connected schema holds an Azura `shared_user`, else what is wrong."""
    cursor.execute("select current_database(), version()")
    database = cursor.fetchone()[0]
    print(f"  connected to database '{database}'")
    cursor.execute(COLUMNS_SQL, (USER_TABLE,))
    present = {row[0] for row in cursor.fetchall()}
    if not present:
        return f"table '{USER_TABLE}' does not exist in the connected schema"
    missing = sorted(REQUIRED_COLUMNS - present)
    if missing:
        return f"table '{USER_TABLE}' has no column(s): {', '.join(missing)}"
    return None


def find_user(cursor: Any, email: str) -> tuple[list[dict[str, Any]], str]:
    """Resolve `email` to rows - exact match first, then case-insensitive. Returns (rows, how)."""
    rows = fetch_rows(cursor, SELECT_BY_EMAIL_SQL, (email,))
    if rows:
        return rows, "exact address match"
    rows = fetch_rows(cursor, SELECT_BY_EMAIL_CI_SQL, (email,))
    return rows, "case-insensitive address match"


def confirm(email: str) -> bool:
    answer = input(f"\n  Set is_active = true and email_verified = true for {email}? [y/N] ").strip().lower()
    return answer in {"y", "yes"}


def activate(connection: Any, email: str, assume_yes: bool) -> int:
    """Point at one row, show it, confirm, then flip the two flags and commit."""
    with connection.cursor() as cursor:
        problem = check_schema(cursor)
        if problem:
            print(f"  refusing to write: {problem}", file=sys.stderr)
            connection.rollback()
            return 1
        rows, how = find_user(cursor, email)

    if len(rows) > 1:
        print(f"\n  {len(rows)} accounts match '{email}' ({how}); refusing to pick one:", file=sys.stderr)
        print_candidates(rows)
        connection.rollback()
        print("  nothing was written.", file=sys.stderr)
        return 1

    if not rows:
        print(f"\n  no account matches '{email}'.")
        local_part = email.split("@", 1)[0] or email
        with connection.cursor() as cursor:
            similar = fetch_rows(cursor, SELECT_SIMILAR_SQL, (f"%{local_part}%",))
        if similar:
            print("  accounts whose address contains that text:")
            print_candidates(similar)
        connection.rollback()
        print("  nothing was written.")
        return 1

    row = rows[0]
    print(f"\n  found ({how}):")
    print_state(row)

    if row["is_active"] and row["email_verified"]:
        connection.rollback()  # close the read-only transaction cleanly
        print("\n  already active and verified - nothing to do.")
        return 0

    if not assume_yes and not confirm(row["email"]):
        connection.rollback()
        print("\n  cancelled - nothing was written.")
        return 2

    with connection.cursor() as cursor:
        cursor.execute(UPDATE_SQL, (row["id"],))
        updated = cursor.rowcount
    if updated != 1:
        connection.rollback()
        print(f"  expected to update exactly 1 row, updated {updated}; rolled back.", file=sys.stderr)
        return 1
    connection.commit()

    with connection.cursor() as cursor:
        after = fetch_rows(cursor, SELECT_BY_EMAIL_SQL, (row["email"],))
    print("\n  committed. The row now reads:")
    print_state(after[0] if after else row)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Set is_active = true and email_verified = true on one Azura ELN account.",
        epilog=(
            "Anything not passed as a flag is asked for; AZURA_DB_HOST / _PORT / _NAME / "
            "_USER / _PASSWORD only supply the defaults shown in brackets."
        ),
    )
    parser.add_argument("--email", default="", help="address of the account to activate (asked for if omitted)")
    parser.add_argument("--host", default="", help="database host (asked for if omitted)")
    parser.add_argument("--port", default="", help="database port (asked for if omitted)")
    parser.add_argument("--database", default="", help="database name (asked for if omitted)")
    parser.add_argument("--dbuser", default="", help="database user (asked for if omitted)")
    parser.add_argument("--password", default=None, help=argparse.SUPPRESS)
    parser.add_argument("-y", "--yes", action="store_true", help="skip the confirmation prompt")
    args = parser.parse_args(argv)

    driver, driver_label = load_driver()

    try:
        details = connection_details(args)
        email = ask_required("E-mail of the account to activate", default=args.email)
    except (EOFError, KeyboardInterrupt):
        print("\naborted at a prompt - nothing was written.", file=sys.stderr)
        return 2

    target = f"{details['user']}@{details['host']}:{details['port']}/{details['database']}"
    print(f"\nconnecting to {target} with {driver_label} ...")
    try:
        connection = driver.connect(
            host=details["host"],
            port=details["port"],
            dbname=details["database"],
            user=details["user"],
            password=details["password"],
            connect_timeout=15,
        )
    except driver.Error as exc:
        print(f"  connection failed: {str(exc).strip()}", file=sys.stderr)
        return 1

    try:
        return activate(connection, email, assume_yes=args.yes)
    except driver.Error as exc:
        connection.rollback()
        print(f"  database error, rolled back: {str(exc).strip()}", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        connection.rollback()
        print("\n  cancelled - transaction rolled back, nothing was written.", file=sys.stderr)
        return 2
    finally:
        connection.close()


if __name__ == "__main__":
    sys.exit(main())
