"""Docker health check.

The bot is healthy only if BOTH are true:
  1. its heartbeat file was touched in the last 2 minutes, and
  2. the database answers a trivial query within 3 seconds.
"""
import os
import sys
import time

import psycopg

path = os.path.join(os.getenv("LOG_DIR", "logs"), ".alive")
try:
    age = time.time() - os.path.getmtime(path)
except OSError:
    sys.exit(1)
if age >= 120:
    sys.exit(1)

try:
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=3) as conn:
        conn.execute("SELECT 1")
except Exception:
    sys.exit(1)

sys.exit(0)
