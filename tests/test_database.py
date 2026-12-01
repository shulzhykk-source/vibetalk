"""Тесты базы данных. Нужен работающий PostgreSQL: адрес берётся из DATABASE_URL.
В CI он поднимается как service container; локально без DATABASE_URL тесты пропускаются."""
import os
import time

import pytest

pytest.importorskip("psycopg")

if not os.getenv("DATABASE_URL"):
    pytest.skip("DATABASE_URL не задан (нужен PostgreSQL)", allow_module_level=True)

import database as db  # noqa: E402


@pytest.fixture(autouse=True)
def fresh():
    """Перед каждым тестом: таблицы существуют и пустые, счётчики id начинаются заново."""
    db.init_db()
    with db.connect() as c:
        c.execute(
            "TRUNCATE users, vocabulary, missions, custom_scenarios, feedback, usage_daily "
            "RESTART IDENTITY"
        )


def test_init_is_idempotent():
    db.init_db()
    db.init_db()


def test_new_user_then_second_visit():
    assert db.touch_user(1)["is_new"] is True
    assert db.touch_user(1)["is_new"] is False


def test_telegram_ids_above_32_bits_work():
    big = 5_000_000_000
    assert db.touch_user(big)["is_new"] is True
    assert db.touch_user(big)["is_new"] is False


def test_streak_increments_and_resets():
    db.touch_user(1)
    with db.connect() as c:
        c.execute("UPDATE users SET last_active_ts = %s", (time.time() - 86400,))
    assert db.touch_user(1)["streak"] == 2
    with db.connect() as c:
        c.execute("UPDATE users SET last_active_ts = %s", (time.time() - 5 * 86400,))
    assert db.touch_user(1)["streak"] == 1


def test_limits_per_user_and_global():
    db.touch_user(1)
    db.touch_user(2)
    assert [db.consume_turn(1, 2, 3) for _ in range(3)] == ["ok", "ok", "user_limit"]
    assert db.consume_turn(2, 5, 3) == "ok"
    assert db.consume_turn(2, 5, 3) == "global_limit"


def test_vocab_dedup_and_review_schedule():
    db.touch_user(1)
    n = db.save_phrases_to_vocab(1, [
        {"en": "How much is it?", "ru": "Сколько стоит?"},
        {"en": "how much is it?", "ru": "дубль"},
        {"en": "", "ru": "пусто"},
    ])
    assert n == 1 and db.count_vocab(1) == 1
    assert db.count_due(1) == 0                      # первый повтор через день
    with db.connect() as c:
        c.execute("UPDATE vocabulary SET next_review_ts = 0")
    card = db.get_due_cards(1)[0]
    for _ in range(db.MASTERED_STAGE):
        db.review_card(card["id"], True)
    assert db.count_mastered(1) == 1
    db.review_card(card["id"], False)
    assert db.count_mastered(1) == 0                 # ошибка сбрасывает стадию


def test_mission_xp_and_week_stats():
    db.touch_user(1)
    first_id = db.record_mission(1, "A", True, 80, 38, raw={"summary": "ok"})
    db.record_mission(1, "B", False, 30, 13)
    assert first_id == 1
    w = db.get_week_stats(1)
    assert (w["missions"], w["achieved"], w["xp"]) == (2, 1, 51)
    assert db.touch_user(1)["score"] == 51
    assert db.count_achieved(1) == 1


def test_recent_titles_are_unique_and_newest_first():
    db.touch_user(1)
    for title in ("A", "B", "A"):
        db.record_mission(1, title, True, 50, 10)
    assert db.recent_mission_titles(1) == ["A", "B"]


def test_custom_scenario_limit_and_isolation():
    db.touch_user(1)
    ids = [db.add_custom_scenario(1, f"S{i}", {"i": i}) for i in range(db.MAX_CUSTOM_SCENARIOS + 1)]
    assert ids[-1] is None
    assert db.get_custom_scenario(2, ids[0]) is None  # чужой сценарий не отдаётся
    assert db.get_custom_scenario(1, ids[0]) == {"i": 0}
    db.delete_custom_scenario(1, ids[0])
    assert db.get_custom_scenario(1, ids[0]) is None


def test_feedback_rating_replaced():
    db.touch_user(1)
    mid = db.record_mission(1, "A", True, 80, 38)
    db.add_feedback(1, "up", mid)
    db.add_feedback(1, "down", mid)
    st = db.get_stats()
    assert (st["thumbs_up"], st["thumbs_down"]) == (0, 1)
    assert db.get_last_missions()[0]["thumb"] == "down"


def test_reminders():
    db.touch_user(1)
    with db.connect() as c:
        c.execute("UPDATE users SET last_active_ts = %s", (time.time() - 3 * 86400,))
    assert [u for u, _streak in db.get_users_to_remind()] == [1]
    db.mark_user_reminded(1)
    assert db.get_users_to_remind() == []


def test_stats_types():
    db.touch_user(1)
    db.record_mission(1, "A", True, 80, 38)
    st = db.get_stats()
    assert st["users"] == 1 and st["missions"] == 1 and st["achieved"] == 1
    assert st["avg_score"] == 80.0


def test_export_and_delete():
    db.touch_user(1)
    db.save_phrases_to_vocab(1, [{"en": "Hi", "ru": "Привет"}])
    db.record_mission(1, "A", True, 80, 38, raw={"summary": "ok"})
    data = db.export_user_data(1)
    assert data["vocabulary"][0]["en"] == "Hi" and data["missions"][0]["analysis"]["summary"] == "ok"
    db.delete_user_data(1)
    assert db.export_user_data(1)["profile"] is None and db.count_vocab(1) == 0
