#!/usr/bin/env python
"""Compare two PostgreSQL schemas of the Azura ELN database, alias by alias.

Phase 2 of the rebuild (prompts/03-phase-2-migrations.md §6). It exists because the
repo carried no migration files at all (00-CONTEXT.md §6.1 B9), so the schema Django
now generates from the models has never been compared with the schema that was really
deployed. Run it as::

    cd /home/ronald/git/Azura-ELN/backend
    python scripts/schema_diff.py --a azura_scratch --b azura_prodcopy > .tmp/schema-diff.log 2>&1

Both aliases inherit everything from `settings.DATABASES["default"]` (host, port, user
and password come from backend/settings_local.py / AZURA_* env vars, never from this
file) and differ ONLY in NAME. Nothing here writes: every statement is a SELECT against
information_schema / pg_catalog, and the script refuses to run against a database whose
name is not in the allow-list below, so a typo cannot point it at `localhostdb`.

Exit code: 0 when the two schemas are identical, 1 when they differ, 2 on misuse.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Guard rails. `localhostdb` is the developer database shared on 192.168.2.25 and
# `postgres` is the maintenance database; this script has no business reading either
# (prompts/03 §0: ask before connecting to anything that is not a scratch database).
FORBIDDEN_DB_NAMES = {"localhostdb", "postgres", "template0", "template1"}
ALLOWED_DB_PREFIXES = ("azura_",)

TABLES_SQL = """
    select table_name
    from information_schema.tables
    where table_schema = 'public' and table_type = 'BASE TABLE'
    order by table_name
"""

COLUMNS_SQL = """
    select table_name, column_name, data_type, udt_name,
           character_maximum_length, numeric_precision, numeric_scale,
           datetime_precision, is_nullable, column_default, is_identity
    from information_schema.columns
    where table_schema = 'public'
    order by table_name, column_name
"""

CONSTRAINTS_SQL = """
    select tc.table_name, tc.constraint_name, tc.constraint_type,
           coalesce(ka.columns, '') as columns
    from information_schema.table_constraints tc
    left join (
        select constraint_name, table_schema,
               string_agg(column_name, ',' order by ordinal_position) as columns
        from (
            select distinct constraint_name, table_schema, column_name, ordinal_position
            from information_schema.key_column_usage
            where table_schema = 'public'
        ) dedup
        group by constraint_name, table_schema
    ) ka on ka.constraint_name = tc.constraint_name
        and ka.table_schema = tc.table_schema
    where tc.table_schema = 'public'
    order by tc.table_name, tc.constraint_name
"""

PRIMARY_KEYS_SQL = """
    select tc.table_name, kcu.column_name, c.data_type, c.udt_name,
           c.is_identity, c.column_default
    from information_schema.table_constraints tc
    join information_schema.key_column_usage kcu
      on kcu.constraint_name = tc.constraint_name and kcu.table_schema = tc.table_schema
    join information_schema.columns c
      on c.table_schema = tc.table_schema and c.table_name = kcu.table_name
     and c.column_name = kcu.column_name
    where tc.table_schema = 'public' and tc.constraint_type = 'PRIMARY KEY'
    order by tc.table_name
"""

INDEXES_SQL = """
    select tablename, indexname, indexdef
    from pg_indexes
    where schemaname = 'public'
    order by tablename, indexname
"""

# A column's "shape": everything a migration would have to change. `column_default` is
# deliberately excluded - PostgreSQL renders sequence/identity defaults differently
# between major versions and that noise hides the real drift. Defaults are reported
# separately, and never counted as a structural difference.
TYPE_FIELDS = (
    "data_type",
    "udt_name",
    "character_maximum_length",
    "numeric_precision",
    "numeric_scale",
    "datetime_precision",
)


def _fetch(connection, sql: str) -> list[tuple]:
    with connection.cursor() as cursor:
        cursor.execute(sql)
        return [tuple(row) for row in cursor.fetchall()]


def introspect(connection, expected_db: str) -> dict:
    """Snapshot one database. Verifies it really is `expected_db` before reading it."""
    with connection.cursor() as cursor:
        cursor.execute("select current_database(), version()")
        current_db, version = cursor.fetchone()
    if current_db != expected_db:
        raise SystemExit(
            f"refusing to introspect: alias is connected to '{current_db}', "
            f"expected '{expected_db}'"
        )
    columns: dict[str, dict[str, dict]] = {}
    for row in _fetch(connection, COLUMNS_SQL):
        table, column = row[0], row[1]
        columns.setdefault(table, {})[column] = {
            "shape": tuple(row[2 + i] for i in range(len(TYPE_FIELDS))),
            "is_nullable": row[8],
            "column_default": row[9],
            "is_identity": row[10],
        }
    return {
        "db": current_db,
        "version": version,
        "tables": {t[0] for t in _fetch(connection, TABLES_SQL)},
        "columns": columns,
        "constraints": {
            (r[0], r[1]): (r[2], r[3]) for r in _fetch(connection, CONSTRAINTS_SQL)
        },
        "primary_keys": {
            r[0]: (r[1], r[2], r[3], r[4], r[5])
            for r in _fetch(connection, PRIMARY_KEYS_SQL)
        },
        "indexes": {r[1]: (r[0], r[2]) for r in _fetch(connection, INDEXES_SQL)},
    }


def _header(title: str) -> None:
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


def _dump(label: str, items) -> None:
    if not items:
        print(f"  (none in {label})")
        return
    for item in items:
        print(f"  - {item}")


def diff(a: dict, b: dict, la: str, lb: str) -> int:
    """Print the drift between two introspected schemas; return the difference count."""
    differences = 0

    _header("1. TABLES")
    only_a = sorted(a["tables"] - b["tables"])
    only_b = sorted(b["tables"] - a["tables"])
    print(f"  tables in {la}: {len(a['tables'])}   tables in {lb}: {len(b['tables'])}   "
          f"shared: {len(a['tables'] & b['tables'])}")
    print(f"  only in {la}: {len(only_a)}   only in {lb}: {len(only_b)}")
    _dump(la, only_a)
    _dump(lb, only_b)
    differences += len(only_a) + len(only_b)

    _header("2. COLUMNS")
    shared_tables = sorted(a["tables"] & b["tables"])
    missing_a: list[str] = []
    missing_b: list[str] = []
    shape_diff: list[str] = []
    nullable_diff: list[str] = []
    default_diff: list[str] = []
    for table in shared_tables:
        ca, cb = a["columns"].get(table, {}), b["columns"].get(table, {})
        for column in sorted(set(ca) - set(cb)):
            missing_a.append(f"{table}.{column} = {ca[column]['shape']}")
        for column in sorted(set(cb) - set(ca)):
            missing_b.append(f"{table}.{column} = {cb[column]['shape']}")
        for column in sorted(set(ca) & set(cb)):
            if ca[column]["shape"] != cb[column]["shape"]:
                shape_diff.append(
                    f"{table}.{column}: {la}={ca[column]['shape']}  "
                    f"{lb}={cb[column]['shape']}"
                )
            if ca[column]["is_nullable"] != cb[column]["is_nullable"]:
                nullable_diff.append(
                    f"{table}.{column}: {la}={ca[column]['is_nullable']}  "
                    f"{lb}={cb[column]['is_nullable']}"
                )
            if ca[column]["column_default"] != cb[column]["column_default"]:
                default_diff.append(
                    f"{table}.{column}: {la}={ca[column]['column_default']!r}  "
                    f"{lb}={cb[column]['column_default']!r}"
                )
    print(f"  compared over {len(shared_tables)} shared table(s)")
    print(f"\n  columns only in {la}: {len(missing_a)}")
    _dump(la, missing_a)
    print(f"\n  columns only in {lb}: {len(missing_b)}")
    _dump(lb, missing_b)
    print(f"\n  TYPE / LENGTH DIFFERENCES (migration-relevant): {len(shape_diff)}")
    _dump("diff", shape_diff)
    print(f"\n  NULLABILITY DIFFERENCES: {len(nullable_diff)}")
    _dump("diff", nullable_diff)
    print(f"\n  DEFAULT-VALUE DIFFERENCES (informational only, not counted): "
          f"{len(default_diff)}")
    _dump("diff", default_diff)
    differences += len(missing_a) + len(missing_b) + len(shape_diff) + len(nullable_diff)

    _header("3. PRIMARY KEY TYPES (checked explicitly, prompts/03 §6)")
    print(f"  {'table':<38} {'column':<12} {la:<20} {lb:<20} match")
    for table in sorted(set(a["primary_keys"]) | set(b["primary_keys"])):
        pa, pb = a["primary_keys"].get(table), b["primary_keys"].get(table)
        if pa is None or pb is None:
            where = lb if pa is None else la
            print(f"  {table:<38} {'?':<12} {pa and pa[1]!s:<20} "
                  f"{pb and pb[1]!s:<20} MISSING in {where}")
            differences += 1
            continue
        same = pa[1] == pb[1]
        differences += 0 if same else 1
        print(f"  {table:<38} {pa[0]:<12} {pa[1]:<20} {pb[1]:<20} {'yes' if same else 'NO'}")

    _header("4. CONSTRAINTS (primary key / foreign key / unique / check)")
    keys = sorted(set(a["constraints"]) | set(b["constraints"]))
    only_a = [k for k in keys if k not in b["constraints"]]
    only_b = [k for k in keys if k not in a["constraints"]]
    changed = [
        k for k in keys
        if k in a["constraints"] and k in b["constraints"]
        and a["constraints"][k] != b["constraints"][k]
    ]
    print(f"  constraints in {la}: {len(a['constraints'])}   in {lb}: {len(b['constraints'])}")
    print(f"\n  only in {la}: {len(only_a)}")
    _dump(la, [f"{table} :: {cname} :: {a['constraints'][(table, cname)][0]} "
               f"({a['constraints'][(table, cname)][1]})" for table, cname in only_a])
    print(f"\n  only in {lb}: {len(only_b)}")
    _dump(lb, [f"{table} :: {cname} :: {b['constraints'][(table, cname)][0]} "
               f"({b['constraints'][(table, cname)][1]})" for table, cname in only_b])
    print(f"\n  defined differently: {len(changed)}")
    _dump("diff", [f"{table} :: {cname}: {la}={a['constraints'][(table, cname)]}  "
                   f"{lb}={b['constraints'][(table, cname)]}"
                   for table, cname in changed])
    differences += len(only_a) + len(only_b) + len(changed)

    _header("5. INDEXES")
    names = sorted(set(a["indexes"]) | set(b["indexes"]))
    only_a = [n for n in names if n not in b["indexes"]]
    only_b = [n for n in names if n not in a["indexes"]]

    def _normalise(indexdef: str) -> str:
        # PostgreSQL emits extra `text_pattern_ops` btree indexes and adds the operator
        # class inside the definition depending on the database collation. Those are not
        # model-level differences, so they are normalised away here and reported in the
        # `only in ...` lists instead.
        return " ".join(indexdef.replace("varchar_pattern_ops", "").split())

    changed = [
        n for n in names
        if n in a["indexes"] and n in b["indexes"]
        and _normalise(a["indexes"][n][1]) != _normalise(b["indexes"][n][1])
    ]
    print(f"  indexes in {la}: {len(a['indexes'])}   in {lb}: {len(b['indexes'])}")
    print(f"\n  only in {la}: {len(only_a)}")
    _dump(la, [f"{a['indexes'][n][0]} :: {n} :: {a['indexes'][n][1]}" for n in only_a])
    print(f"\n  only in {lb}: {len(only_b)}")
    _dump(lb, [f"{b['indexes'][n][0]} :: {n} :: {b['indexes'][n][1]}" for n in only_b])
    print(f"\n  defined differently (collation-operator-class noise normalised): "
          f"{len(changed)}")
    _dump("diff", [
        f"{a['indexes'][n][0]} :: {n}\n      {la}: {a['indexes'][n][1]}\n"
        f"      {lb}: {b['indexes'][n][1]}"
        for n in changed
    ])
    differences += len(only_a) + len(only_b) + len(changed)

    _header("SUMMARY")
    print(f"  {la} = {a['version']}")
    print(f"  {lb} = {b['version']}")
    print(f"  structural differences counted: {differences}")
    return differences


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--a", required=True, help="database name of the first schema")
    parser.add_argument("--b", required=True, help="database name of the second schema")
    parser.add_argument(
        "--allow",
        default=",".join(ALLOWED_DB_PREFIXES),
        help="comma-separated database-name prefixes a target must match "
             f"(default: {','.join(ALLOWED_DB_PREFIXES)})",
    )
    args = parser.parse_args(argv)

    allowed = tuple(p.strip() for p in args.allow.split(",") if p.strip())
    for name in (args.a, args.b):
        if name in FORBIDDEN_DB_NAMES or not name.startswith(allowed):
            print(
                f"refusing to touch database '{name}': it is either on the forbidden list "
                f"or not prefixed by one of {allowed}. Pass --allow deliberately if you "
                f"really mean it.",
                file=sys.stderr,
            )
            return 2

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
    sys.path.insert(0, str(REPO))
    import django

    django.setup()
    from django.conf import settings
    from django.db import connections

    base = dict(settings.DATABASES["default"])
    for alias, name in (("schema_a", args.a), ("schema_b", args.b)):
        settings.DATABASES[alias] = {**base, "NAME": name, "TEST": {}}
    # The connection handler caches the settings it was built from; drop the cache so
    # the two new aliases are picked up. Ignored if Django's internals change.
    with contextlib.suppress(AttributeError):  # pragma: no cover - depends on Django internals
        del connections.settings

    try:
        a = introspect(connections["schema_a"], args.a)
        b = introspect(connections["schema_b"], args.b)
    finally:
        for alias in ("schema_a", "schema_b"):
            if alias in connections:
                connections[alias].close()

    return 0 if diff(a, b, args.a, args.b) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
