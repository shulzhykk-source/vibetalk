"""Отдельная база детского бота (PostgreSQL, свой пользователь и своя БД).

Храним минимум: Telegram ID, возрастную группу, прогресс. Никаких имён, школ, адресов.
Всё удаляется командой /delete_me (delete_kid).
"""

import os
from contextlib import contextmanager
from datetime import date, timedelta

import psycopg
from psycopg.rows import dict_row

from . import progress, srs


def db_url():
    """Адрес базы из KIDS_DATABASE_URL (postgresql://user:pass@host:5432/db).

    Если задан KIDS_DB_HOST, подставляем его вместо хоста из адреса. Так при аварии (failover.sh) детского
    бота можно переключить на реплику, не трогая файл с секретами. Пароль не разбираем и не меняем.
    """
    url = os.environ.get("KIDS_DATABASE_URL") or os.environ["DATABASE_URL"]
    host = os.environ.get("KIDS_DB_HOST", "").strip()
    if not host:
        return url
    scheme, sep, rest = url.partition("://")
    netloc, slash, tail = rest.partition("/")
    userinfo, at, hostport = netloc.rpartition("@")
    _, colon, port = hostport.partition(":")
    return scheme + sep + userinfo + at + host + colon + port + slash + tail


@contextmanager
def connect():
    """Коммит при успехе, откат при ошибке, закрытие в любом случае."""
    with psycopg.connect(db_url(), connect_timeout=10, row_factory=dict_row) as conn:
        yield conn


def init_db():
    """Безопасно вызывать при каждом старте."""
    with connect() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS kids (
                user_id BIGINT PRIMARY KEY,
                age_group TEXT,
                stars INTEGER NOT NULL DEFAULT 0,
                streak INTEGER NOT NULL DEFAULT 0,
                last_day DATE,
                turns_date DATE,
                turns_today INTEGER NOT NULL DEFAULT 0,
                parent_chat_id BIGINT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )""")
        c.execute("ALTER TABLE kids ADD COLUMN IF NOT EXISTS daily_day DATE")
        c.execute("""
            CREATE TABLE IF NOT EXISTS kid_words (
                user_id BIGINT NOT NULL REFERENCES kids(user_id) ON DELETE CASCADE,
                word TEXT NOT NULL,
                translation TEXT,
                box INTEGER NOT NULL DEFAULT 0,
                due DATE NOT NULL,
                added_day DATE NOT NULL,
                PRIMARY KEY (user_id, word)
            )""")
        c.execute("""
            CREATE TABLE IF NOT EXISTS kid_sessions (
                id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES kids(user_id) ON DELETE CASCADE,
                scenario_id TEXT,
                completed BOOLEAN NOT NULL DEFAULT FALSE,
                day DATE NOT NULL
            )""")
        c.execute("""
            CREATE TABLE IF NOT EXISTS kid_missions (
                user_id BIGINT NOT NULL REFERENCES kids(user_id) ON DELETE CASCADE,
                scenario_id TEXT NOT NULL,
                day DATE NOT NULL,
                PRIMARY KEY (user_id, scenario_id)
            )""")


def set_age_group(user_id: int, age_group: str):
    with connect() as c:
        c.execute("""INSERT INTO kids (user_id, age_group) VALUES (%s, %s)
                     ON CONFLICT (user_id) DO UPDATE SET age_group = EXCLUDED.age_group""",
                  (user_id, age_group))


def get_kid(user_id: int) -> dict | None:
    with connect() as c:
        return c.execute("SELECT * FROM kids WHERE user_id = %s", (user_id,)).fetchone()


def set_parent_chat(user_id: int, chat_id: int):
    """Куда слать недельный отчёт (чат родителя). Ребёнок сам указывает его через родителя."""
    with connect() as c:
        c.execute("UPDATE kids SET parent_chat_id = %s WHERE user_id = %s", (chat_id, user_id))


def add_stars(user_id: int, amount: int, today: date | None = None) -> int:
    """Добавляет звёзды и обновляет серию дней. Возвращает новое число звёзд."""
    today = today or date.today()
    with connect() as c:
        row = c.execute("SELECT stars, streak, last_day FROM kids WHERE user_id = %s FOR UPDATE",
                        (user_id,)).fetchone()
        if row is None:
            return 0
        streak = progress.next_streak(row["last_day"], today, row["streak"])
        stars = row["stars"] + amount
        c.execute("UPDATE kids SET stars = %s, streak = %s, last_day = %s WHERE user_id = %s",
                  (stars, streak, today, user_id))
        return stars


def use_turn(user_id: int, limit: int, today: date | None = None) -> bool:
    """Списывает одну реплику из дневного лимита. False, если лимит исчерпан."""
    today = today or date.today()
    with connect() as c:
        row = c.execute("SELECT turns_date, turns_today FROM kids WHERE user_id = %s FOR UPDATE",
                        (user_id,)).fetchone()
        if row is None:
            return False
        if progress.turns_left(row["turns_date"], row["turns_today"], today, limit) <= 0:
            return False
        used = row["turns_today"] if row["turns_date"] == today else 0
        c.execute("UPDATE kids SET turns_date = %s, turns_today = %s WHERE user_id = %s",
                  (today, used + 1, user_id))
        return True


def add_words(user_id: int, words: list[tuple[str, str]], today: date | None = None):
    """words: [(слово, перевод)]. Новые слова повторяем уже сегодня; известные не трогаем."""
    today = today or date.today()
    with connect() as c:
        for word, translation in words:
            c.execute("""INSERT INTO kid_words (user_id, word, translation, due, added_day)
                         VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                      (user_id, word.strip().lower(), translation, today, today))


def due_words(user_id: int, limit: int = 5, today: date | None = None) -> list[dict]:
    today = today or date.today()
    with connect() as c:
        return c.execute("""SELECT word, translation, box FROM kid_words
                            WHERE user_id = %s AND due <= %s ORDER BY due, box LIMIT %s""",
                         (user_id, today, limit)).fetchall()


def any_words(user_id: int, limit: int = 5) -> list[dict]:
    """Слова для свободной тренировки, когда по расписанию ничего не пора повторять (сначала самые слабые)."""
    with connect() as c:
        return c.execute("""SELECT word, translation, box FROM kid_words
                            WHERE user_id = %s ORDER BY box, random() LIMIT %s""", (user_id, limit)).fetchall()


def review_word(user_id: int, word: str, correct: bool, today: date | None = None):
    today = today or date.today()
    with connect() as c:
        row = c.execute("SELECT box FROM kid_words WHERE user_id = %s AND word = %s FOR UPDATE",
                        (user_id, word)).fetchone()
        if row is None:
            return
        box, due = srs.next_state(row["box"], correct, today)
        c.execute("UPDATE kid_words SET box = %s, due = %s WHERE user_id = %s AND word = %s",
                  (box, due, user_id, word))


def log_session(user_id: int, scenario_id: str, completed: bool, today: date | None = None):
    with connect() as c:
        c.execute("INSERT INTO kid_sessions (user_id, scenario_id, completed, day) VALUES (%s, %s, %s, %s)",
                  (user_id, scenario_id, completed, today or date.today()))


def weekly_report(user_id: int, today: date | None = None) -> dict:
    """Для отчёта родителю: за 7 дней."""
    today = today or date.today()
    since = today - timedelta(days=6)
    with connect() as c:
        s = c.execute("""SELECT count(*) AS sessions, count(*) FILTER (WHERE completed) AS done,
                                count(DISTINCT day) AS days
                         FROM kid_sessions WHERE user_id = %s AND day >= %s""",
                      (user_id, since)).fetchone()
        w = c.execute("""SELECT count(*) FILTER (WHERE added_day >= %s) AS new_words,
                                count(*) FILTER (WHERE box >= %s) AS learned
                         FROM kid_words WHERE user_id = %s""",
                      (since, srs.MAX_BOX, user_id)).fetchone()
        k = c.execute("SELECT stars, streak FROM kids WHERE user_id = %s", (user_id,)).fetchone()
        m = c.execute("SELECT count(*) AS missions FROM kid_missions WHERE user_id = %s AND day >= %s",
                      (user_id, since)).fetchone()
    return {**s, **w, **m, **(k or {"stars": 0, "streak": 0})}


def claim_daily(user_id: int, today: date | None = None) -> bool:
    """Награда за «Занятие дня» один раз в день. True, если сегодня её ещё не получали."""
    today = today or date.today()
    with connect() as c:
        row = c.execute("""UPDATE kids SET daily_day = %s
                           WHERE user_id = %s AND (daily_day IS NULL OR daily_day < %s) RETURNING 1 AS ok""",
                        (today, user_id, today)).fetchone()
        return row is not None


def completed_scenarios(user_id: int) -> list[str]:
    """Коды игр, которые ребёнок прошёл до конца хотя бы раз."""
    with connect() as c:
        rows = c.execute("SELECT DISTINCT scenario_id FROM kid_sessions WHERE user_id = %s AND completed",
                         (user_id,)).fetchall()
    return [r["scenario_id"] for r in rows]


def mark_mission(user_id: int, scenario_id: str, today: date | None = None) -> bool:
    """Отмечает «миссию в жизни» выполненной. True, если отметили впервые (награда один раз)."""
    with connect() as c:
        row = c.execute("""INSERT INTO kid_missions (user_id, scenario_id, day) VALUES (%s, %s, %s)
                           ON CONFLICT DO NOTHING RETURNING 1 AS ok""",
                        (user_id, scenario_id, today or date.today())).fetchone()
        return row is not None


def missions_count(user_id: int) -> int:
    with connect() as c:
        return c.execute("SELECT count(*) AS n FROM kid_missions WHERE user_id = %s", (user_id,)).fetchone()["n"]


def word_counts(user_id: int) -> tuple[int, int]:
    """(всего слов в коллекции, из них выучено)."""
    with connect() as c:
        r = c.execute("""SELECT count(*) AS total, count(*) FILTER (WHERE box >= %s) AS learned
                         FROM kid_words WHERE user_id = %s""", (srs.MAX_BOX, user_id)).fetchone()
    return r["total"], r["learned"]


def delete_kid(user_id: int):
    """Удаляет ВСЕ данные ребёнка (слова и сессии удаляются каскадом)."""
    with connect() as c:
        c.execute("DELETE FROM kids WHERE user_id = %s", (user_id,))
