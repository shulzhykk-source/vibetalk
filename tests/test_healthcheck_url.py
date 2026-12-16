"""Health check: which database it asks (the kids bot follows the replica after a failover)."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "healthcheck_script", Path(__file__).resolve().parents[1] / "scripts" / "healthcheck.py"
)
healthcheck = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(healthcheck)

URL = "postgresql://kids:p%40ss@db:5432/vibetalk_kids"


def test_main_bot_uses_database_url():
    assert healthcheck.db_url({"DATABASE_URL": "postgresql://u:p@db:5432/x"}) == "postgresql://u:p@db:5432/x"


def test_kids_url_is_preferred():
    env = {"KIDS_DATABASE_URL": URL, "DATABASE_URL": "postgresql://other@db/other"}
    assert healthcheck.db_url(env) == URL


def test_kids_host_override_after_failover():
    env = {"KIDS_DATABASE_URL": URL, "KIDS_DB_HOST": "db-replica"}
    assert healthcheck.db_url(env) == "postgresql://kids:p%40ss@db-replica:5432/vibetalk_kids"


def test_override_works_with_database_url_only():
    env = {"DATABASE_URL": URL, "KIDS_DB_HOST": "db-replica"}
    assert healthcheck.db_url(env) == "postgresql://kids:p%40ss@db-replica:5432/vibetalk_kids"


def test_blank_override_is_ignored():
    assert healthcheck.db_url({"DATABASE_URL": URL, "KIDS_DB_HOST": " "}) == URL
