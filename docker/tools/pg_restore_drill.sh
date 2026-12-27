#!/usr/bin/env bash
# The pg_dump leg of the restore drill (VALIDATION.md 8.1), next to backup_drill.py.
#
# The API drill proves the application can restore what it exported. This proves the other
# half: that a plain `pg_dump` of the live database reloads into an empty one - the archive
# an operator actually keeps - and that the result is the same data. It dumps, loads into a
# scratch database in the same cluster, compares row counts table by table, and drops the
# scratch database again. Nothing here touches the live database except to read it.
#
#   bash docker/tools/pg_restore_drill.sh
#
# Run as a user that can reach the Docker daemon; on a host where that needs the `docker`
# group, wrap the call:  sg docker -c 'bash docker/tools/pg_restore_drill.sh'
#
# Measured 2026-12-27 on the validation cluster (a small, freshly restored database): dump
# 75 424 bytes in ~1 s, 35 CREATE TABLE, reload 0 s with zero errors, every row count equal,
# 29 rows in django_migrations on both sides.
set -euo pipefail

COMPOSE="${COMPOSE:-docker compose}"
DB_SERVICE="${DB_SERVICE:-db}"
DB_USER="${DB_USER:-azura}"
DB_NAME="${DB_NAME:-azura}"
SCRATCH="${SCRATCH:-azura_drill}"
DUMP="${DUMP:-/tmp/azura-drill.sql}"
TABLES="${TABLES:-shared_user shared_globals shared_message django_session
resources_sampletype resources_processcategory resources_tool
runsheets_header scheduling_schedulingeventlog django_migrations}"

psql_db() {  # psql_db <database> <statement>
    ${COMPOSE} exec -T "${DB_SERVICE}" psql -U "${DB_USER}" -d "$1" -tAc "$2" | tr -d '\r'
}

echo "== dump =="
start=$(date +%s)
${COMPOSE} exec -T "${DB_SERVICE}" pg_dump -U "${DB_USER}" "${DB_NAME}" > "${DUMP}"
echo "   $(wc -c < "${DUMP}") bytes in $(( $(date +%s) - start ))s, "\
"$(grep -c 'CREATE TABLE' "${DUMP}") tables"

echo "== load into ${SCRATCH} =="
start=$(date +%s)
${COMPOSE} exec -T "${DB_SERVICE}" psql -U "${DB_USER}" -d postgres \
    -qc "DROP DATABASE IF EXISTS ${SCRATCH}" > /dev/null
${COMPOSE} exec -T "${DB_SERVICE}" psql -U "${DB_USER}" -d postgres \
    -qc "CREATE DATABASE ${SCRATCH} OWNER ${DB_USER}" > /dev/null
if ! ${COMPOSE} exec -T "${DB_SERVICE}" psql -U "${DB_USER}" -d "${SCRATCH}" \
        -q -v ON_ERROR_STOP=1 < "${DUMP}" > /tmp/azura-drill-load.log 2>&1; then
    echo "   LOAD FAILED - the reload log is the diagnosis:"
    tail -20 /tmp/azura-drill-load.log
    exit 1
fi
echo "   reloaded in $(( $(date +%s) - start ))s, errors: \
$(grep -ci 'error' /tmp/azura-drill-load.log || true)"

echo "== row counts, live vs reloaded =="
status=0
for table in ${TABLES}; do
    live=$(psql_db "${DB_NAME}" "SELECT count(*) FROM ${table}")
    copy=$(psql_db "${SCRATCH}" "SELECT count(*) FROM ${table}")
    if [[ ${live} == "${copy}" ]]; then
        echo "   ${table}: ${live} ok"
    else
        echo "   ${table}: live=${live} reloaded=${copy} MISMATCH"
        status=1
    fi
done

echo "== drop ${SCRATCH} =="
${COMPOSE} exec -T "${DB_SERVICE}" psql -U "${DB_USER}" -d postgres \
    -qc "DROP DATABASE ${SCRATCH}" > /dev/null && echo "   dropped"

exit "${status}"
