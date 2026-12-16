"""Docker health check.

The bot is healthy only if BOTH are true:
  1. its heartbeat file was touched in the last 2 minutes, and
  2. the database answers a trivial query within 3 seconds.

The kids bot uses the same check. It may point at another database host than the one written in its
secrets file: KIDS_DB_HOST (set by docker-compose.yml, changed by failover.sh) replaces the host.
"""
import os
import sys
import time


def db_url(env=None):
    """Database URL for the check; KIDS_DB_HOST, when set, replaces the host (the password is not touched)."""
    env = os.environ if env is None else env
    url = env.get("KIDS_DATABASE_URL") or env["DATABASE_URL"]
    host = env.get("KIDS_DB_HOST", "").strip()
    if not host:
        return url
    scheme, sep, rest = url.partition("://")
    netloc, slash, tail = rest.partition("/")
    userinfo, at, hostport = netloc.rpartition("@")
    _, colon, port = hostport.partition(":")
    return scheme + sep + userinfo + at + host + colon + port + slash + tail


def main():
    import psycopg

    path = os.path.join(os.getenv("LOG_DIR", "logs"), ".alive")
    try:
        age = time.time() - os.path.getmtime(path)
    except OSError:
        return 1
    if age >= 120:
        return 1

    try:
        with psycopg.connect(db_url(), connect_timeout=3) as conn:
            conn.execute("SELECT 1")
    except Exception:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
