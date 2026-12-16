#!/usr/bin/env bash
# Make sure the VibeTalk Kids database and its role exist. Safe to run any number of times.
#
# What it does (inside the running vibetalk-db container, as its admin user):
#   - creates the role from KIDS_DATABASE_URL in .env.kids, or only updates its password if it exists
#   - creates the database from the same URL, owned by that role, if it does not exist
#   - takes the database away from everybody except its owner
# The tables are NOT created here: the kids bot creates them itself on start (CREATE TABLE IF NOT EXISTS).
# The password is read from .env.kids on the server and sent to psql on stdin: it is never printed
# and never appears in the process list.
#
# Usage (from ~/vibetalk):  bash init-kids-db.sh
# Optional: ENV_FILE (default .env.kids), DB_CONTAINER (default vibetalk-db), DB_ADMIN (default vibetalk)
set -euo pipefail

ENV_FILE="${ENV_FILE:-.env.kids}"
DB_CONTAINER="${DB_CONTAINER:-vibetalk-db}"
DB_ADMIN="${DB_ADMIN:-vibetalk}"

if [ ! -s "$ENV_FILE" ]; then
  echo "init-kids-db: $ENV_FILE is empty or missing, nothing to do"
  exit 0
fi

# Build the SQL from the URL. Nothing secret goes to stdout of this helper except into the pipe below.
build_sql() {
  ENV_FILE="$ENV_FILE" MASK_PASSWORD="${MASK_PASSWORD:-}" python3 - <<'PY'
import os
import sys
from urllib.parse import unquote, urlparse

url = ""
for line in open(os.environ["ENV_FILE"], encoding="utf-8"):
    line = line.strip()
    for key in ("KIDS_DATABASE_URL=", "DATABASE_URL="):
        if line.startswith(key):
            url = line[len(key):].strip().strip("'\"")
            break
    if url:
        break
if not url:
    sys.exit("init-kids-db: no KIDS_DATABASE_URL (or DATABASE_URL) in " + os.environ["ENV_FILE"])

p = urlparse(url)
user = unquote(p.username or "")
password = unquote(p.password or "")
dbname = (p.path or "").lstrip("/")
if not (user and password and dbname):
    sys.exit("init-kids-db: the URL must look like postgresql://user:password@host:5432/dbname")


def lit(s):
    return "'" + s.replace("'", "''") + "'"


# Test mode (--print-sql) hides the password completely.
pw = lit("***") if os.environ.get("MASK_PASSWORD") else lit(password)


print("\\set ON_ERROR_STOP on")
print("SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', " + lit(user) + ", " + pw + ")")
print("  WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = " + lit(user) + ") \\gexec")
print("SELECT format('ALTER ROLE %I PASSWORD %L', " + lit(user) + ", " + pw + ")")
print("  WHERE EXISTS (SELECT FROM pg_roles WHERE rolname = " + lit(user) + ") \\gexec")
print("SELECT format('CREATE DATABASE %I OWNER %I', " + lit(dbname) + ", " + lit(user) + ")")
print("  WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = " + lit(dbname) + ") \\gexec")
print("SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', " + lit(dbname) + ") \\gexec")
print("SELECT format('GRANT ALL ON DATABASE %I TO %I', " + lit(dbname) + ", " + lit(user) + ") \\gexec")
print("SELECT 'kids role and database are in place: ' || " + lit(user) + " || ' / ' || " + lit(dbname) + " AS result;")
PY
}

if [ "${1:-}" = "--print-sql" ]; then
  # For tests only: shows the SQL with the password hidden.
  MASK_PASSWORD=1 build_sql
  exit 0
fi

build_sql | docker exec -i "$DB_CONTAINER" psql -U "$DB_ADMIN" -d postgres -X -q -t -A
