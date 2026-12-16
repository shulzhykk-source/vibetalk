"""Адрес базы детского бота: подмена хоста для аварийного переключения на реплику."""

import pytest

from kids import storage

URL = "postgresql://kids:p%40ss:w@db:5432/vibetalk_kids"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("KIDS_DB_HOST", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("KIDS_DATABASE_URL", URL)


def test_url_unchanged_without_override():
    assert storage.db_url() == URL


def test_empty_override_is_ignored(monkeypatch):
    monkeypatch.setenv("KIDS_DB_HOST", "  ")
    assert storage.db_url() == URL


def test_host_is_replaced_and_everything_else_kept(monkeypatch):
    monkeypatch.setenv("KIDS_DB_HOST", "db-replica")
    assert storage.db_url() == "postgresql://kids:p%40ss:w@db-replica:5432/vibetalk_kids"


def test_same_host_gives_same_url(monkeypatch):
    monkeypatch.setenv("KIDS_DB_HOST", "db")
    assert storage.db_url() == URL


def test_url_without_port(monkeypatch):
    monkeypatch.setenv("KIDS_DATABASE_URL", "postgresql://kids:x@db/vibetalk_kids")
    monkeypatch.setenv("KIDS_DB_HOST", "db-replica")
    assert storage.db_url() == "postgresql://kids:x@db-replica/vibetalk_kids"


def test_falls_back_to_database_url(monkeypatch):
    monkeypatch.delenv("KIDS_DATABASE_URL")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/x")
    monkeypatch.setenv("KIDS_DB_HOST", "db-replica")
    assert storage.db_url() == "postgresql://u:p@db-replica:5432/x"
