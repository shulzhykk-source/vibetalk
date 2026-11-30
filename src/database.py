import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta

DB_NAME = os.getenv("DB_PATH", "vibetalk.db")
DEFAULT_LEVEL = "Средний (B1–B2)"

# Интервалы повторения фраз (в днях): после 1-го, 2-го, 3-го... успешного повтора
REVIEW_INTERVALS_DAYS = [1, 3, 7, 14, 30]
MASTERED_STAGE = 3          # фраза считается «освоенной» после 3 успешных повторов
MAX_CUSTOM_SCENARIOS = 10   # сколько личных сценариев можно хранить


@contextmanager
def connect():
    """Соединение, которое гарантированно коммитится и закрывается."""
    conn = sqlite3.connect(DB_NAME, timeout=10)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _columns(cur, table: str) -> set:
    return {row[1] for row in cur.execute(f"PRAGMA table_info({table})")}


def _add_column(cur, table: str, name: str, ddl: str):
    if name not in _columns(cur, table):
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


_LEGACY_RE = re.compile(r'Носитель скажет:\s*[«"](.+?)[»"]\s*\((.+?)\)\s*$')


def init_db():
    with connect() as conn:
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                level TEXT DEFAULT 'Средний (B1–B2)',
                score INTEGER DEFAULT 0,
                missions INTEGER DEFAULT 0,
                streak INTEGER DEFAULT 1,
                last_active_ts REAL,
                reminded INTEGER DEFAULT 0
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS vocabulary (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                phrase_upgrade TEXT,
                created_at TEXT
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS missions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                title TEXT,
                achieved INTEGER DEFAULT 0,
                score INTEGER DEFAULT 0,
                xp INTEGER DEFAULT 0,
                created_ts REAL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS custom_scenarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                title TEXT,
                data TEXT,
                created_ts REAL
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                kind TEXT,
                mission_id INTEGER,
                text TEXT,
                created_ts REAL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS usage_daily (
                day TEXT PRIMARY KEY,
                turns INTEGER DEFAULT 0
            )
        """)

        # --- миграции для баз, созданных старой версией бота ---
        _add_column(cur, "missions", "eval_json", "TEXT")
        _add_column(cur, "users", "weekly_goal", "INTEGER DEFAULT 3")
        _add_column(cur, "users", "turns_date", "TEXT")
        _add_column(cur, "users", "turns_today", "INTEGER DEFAULT 0")
        _add_column(cur, "users", "last_weekly_ts", "REAL")
        _add_column(cur, "vocabulary", "phrase_en", "TEXT")
        _add_column(cur, "vocabulary", "phrase_ru", "TEXT")
        _add_column(cur, "vocabulary", "stage", "INTEGER DEFAULT 0")
        _add_column(cur, "vocabulary", "next_review_ts", "REAL")
        _add_column(cur, "vocabulary", "created_ts", "REAL")

        cur.execute("CREATE INDEX IF NOT EXISTS idx_vocab_user ON vocabulary(user_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_missions_user ON missions(user_id, created_ts)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_custom_user ON custom_scenarios(user_id)")

        # Старые фразы вида: Вместо "..." -> Носитель скажет: "..." (...)
        # превращаем в карточки для повторения.
        now_ts = datetime.now().timestamp()
        rows = cur.execute(
            "SELECT id, phrase_upgrade FROM vocabulary WHERE phrase_en IS NULL"
        ).fetchall()
        for vid, text in rows:
            m = _LEGACY_RE.search(text or "")
            if m:
                cur.execute(
                    "UPDATE vocabulary SET phrase_en = ?, phrase_ru = ?, stage = 0, "
                    "next_review_ts = ?, created_ts = ? WHERE id = ?",
                    (m.group(1).strip(), m.group(2).strip(), now_ts, now_ts, vid),
                )


# ---------------------------------------------------------------- пользователи

def touch_user(user_id: int) -> dict:
    now = datetime.now()
    now_ts = now.timestamp()

    with connect() as conn:
        cur = conn.cursor()
        row = cur.execute(
            "SELECT level, score, missions, streak, last_active_ts, weekly_goal "
            "FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()

        if not row:
            cur.execute(
                "INSERT INTO users (user_id, level, score, missions, streak, last_active_ts, "
                "reminded, weekly_goal) VALUES (?, ?, 0, 0, 1, ?, 0, 3)",
                (user_id, DEFAULT_LEVEL, now_ts),
            )
            return {
                "level": DEFAULT_LEVEL, "score": 0, "missions": 0,
                "streak": 1, "weekly_goal": 3, "is_new": True,
            }

        level, score, missions, streak, last_ts, goal = row
        streak = streak or 1
        if last_ts:
            days_diff = (now.date() - datetime.fromtimestamp(last_ts).date()).days
            if days_diff == 1:
                streak += 1
            elif days_diff > 1:
                streak = 1

        cur.execute(
            "UPDATE users SET streak = ?, last_active_ts = ?, reminded = 0 WHERE user_id = ?",
            (streak, now_ts, user_id),
        )
        return {
            "level": level or DEFAULT_LEVEL,
            "score": score or 0,
            "missions": missions or 0,
            "streak": streak,
            "weekly_goal": goal or 3,
            "is_new": False,
        }


def get_level(user_id: int) -> str:
    with connect() as conn:
        row = conn.execute("SELECT level FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return (row[0] if row and row[0] else DEFAULT_LEVEL)


def update_user_level(user_id: int, new_level: str):
    with connect() as conn:
        conn.execute("UPDATE users SET level = ? WHERE user_id = ?", (new_level, user_id))


def set_weekly_goal(user_id: int, goal: int):
    with connect() as conn:
        conn.execute("UPDATE users SET weekly_goal = ? WHERE user_id = ?", (goal, user_id))


def consume_turn(user_id: int, limit: int, global_limit: int = None) -> str:
    """Списывает одну AI-реплику. Возвращает 'ok', 'user_limit' или 'global_limit'."""
    today = datetime.now().strftime("%Y-%m-%d")
    with connect() as conn:
        cur = conn.cursor()
        g = cur.execute("SELECT turns FROM usage_daily WHERE day = ?", (today,)).fetchone()
        if global_limit is not None and g and g[0] >= global_limit:
            return "global_limit"
        row = cur.execute(
            "SELECT turns_date, turns_today FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        if row is not None:
            turns_date, turns_today = row
            turns_today = turns_today or 0
            if turns_date != today:
                turns_today = 0
            if turns_today >= limit:
                return "user_limit"
            cur.execute(
                "UPDATE users SET turns_date = ?, turns_today = ? WHERE user_id = ?",
                (today, turns_today + 1, user_id),
            )
        cur.execute(
            "INSERT INTO usage_daily (day, turns) VALUES (?, 1) "
            "ON CONFLICT(day) DO UPDATE SET turns = turns + 1",
            (today,),
        )
        return "ok"


# ---------------------------------------------------------------- ситуации (миссии)

def record_mission(user_id: int, title: str, achieved: bool, score: int, xp: int, raw=None) -> int:
    """Сохраняет итог ситуации (и сырой разбор для проверки качества). Возвращает id."""
    now_ts = datetime.now().timestamp()
    with connect() as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO missions (user_id, title, achieved, score, xp, created_ts, eval_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, title, 1 if achieved else 0, score, xp, now_ts,
             json.dumps(raw, ensure_ascii=False) if raw is not None else None),
        )
        mission_id = cur.lastrowid
        cur.execute(
            "UPDATE users SET score = COALESCE(score, 0) + ?, "
            "missions = COALESCE(missions, 0) + 1 WHERE user_id = ?",
            (xp, user_id),
        )
    return mission_id


def add_mission_reward(user_id: int, points: int):
    """Оставлено для совместимости со старым кодом."""
    with connect() as conn:
        conn.execute(
            "UPDATE users SET score = COALESCE(score, 0) + ?, "
            "missions = COALESCE(missions, 0) + 1 WHERE user_id = ?",
            (points, user_id),
        )


def recent_mission_titles(user_id: int, limit: int = 60) -> list:
    with connect() as conn:
        rows = conn.execute(
            "SELECT DISTINCT title FROM missions WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    return [r[0] for r in rows]


def count_achieved(user_id: int) -> int:
    with connect() as conn:
        return conn.execute(
            "SELECT COALESCE(SUM(achieved), 0) FROM missions WHERE user_id = ?", (user_id,)
        ).fetchone()[0]


def get_week_stats(user_id: int) -> dict:
    week_ago = (datetime.now() - timedelta(days=7)).timestamp()
    with connect() as conn:
        cur = conn.cursor()
        missions, achieved, xp = cur.execute(
            "SELECT COUNT(*), COALESCE(SUM(achieved), 0), COALESCE(SUM(xp), 0) "
            "FROM missions WHERE user_id = ? AND created_ts >= ?",
            (user_id, week_ago),
        ).fetchone()
        new_phrases = cur.execute(
            "SELECT COUNT(*) FROM vocabulary WHERE user_id = ? AND created_ts >= ?",
            (user_id, week_ago),
        ).fetchone()[0]
        goal_row = cur.execute(
            "SELECT weekly_goal FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
    return {
        "missions": missions,
        "achieved": achieved,
        "xp": xp,
        "new_phrases": new_phrases,
        "goal": (goal_row[0] if goal_row and goal_row[0] else 3),
    }


# ---------------------------------------------------------------- словарь и повторение

def save_phrases_to_vocab(user_id: int, phrases: list) -> int:
    """phrases: список словарей {"en": ..., "ru": ...}. Возвращает, сколько новых фраз сохранено."""
    if not phrases:
        return 0
    now = datetime.now()
    today = now.strftime("%d.%m.%Y")
    now_ts = now.timestamp()
    first_review = (now + timedelta(days=REVIEW_INTERVALS_DAYS[0])).timestamp()
    saved = 0
    with connect() as conn:
        cur = conn.cursor()
        for p in phrases:
            if not isinstance(p, dict):
                continue
            en = (p.get("en") or "").strip()
            ru = (p.get("ru") or "").strip()
            if not en or not ru:
                continue
            exists = cur.execute(
                "SELECT 1 FROM vocabulary WHERE user_id = ? AND LOWER(phrase_en) = LOWER(?)",
                (user_id, en),
            ).fetchone()
            if exists:
                continue
            cur.execute(
                "INSERT INTO vocabulary (user_id, phrase_upgrade, created_at, phrase_en, phrase_ru, "
                "stage, next_review_ts, created_ts) VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
                (user_id, f"{en} — {ru}", today, en, ru, first_review, now_ts),
            )
            saved += 1
    return saved


def get_user_vocab(user_id: int, limit: int = 20) -> list:
    """[(текст фразы, дата, стадия)], новые сверху."""
    with connect() as conn:
        return conn.execute(
            "SELECT phrase_upgrade, created_at, COALESCE(stage, 0) FROM vocabulary "
            "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()


def count_vocab(user_id: int) -> int:
    with connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM vocabulary WHERE user_id = ?", (user_id,)
        ).fetchone()[0]


def count_mastered(user_id: int) -> int:
    with connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM vocabulary WHERE user_id = ? AND stage >= ?",
            (user_id, MASTERED_STAGE),
        ).fetchone()[0]


def count_due(user_id: int) -> int:
    now_ts = datetime.now().timestamp()
    with connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM vocabulary WHERE user_id = ? AND phrase_en IS NOT NULL "
            "AND next_review_ts <= ?",
            (user_id, now_ts),
        ).fetchone()[0]


def get_due_cards(user_id: int, limit: int = 5) -> list:
    now_ts = datetime.now().timestamp()
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, phrase_en, phrase_ru, COALESCE(stage, 0) FROM vocabulary "
            "WHERE user_id = ? AND phrase_en IS NOT NULL AND next_review_ts <= ? "
            "ORDER BY next_review_ts LIMIT ?",
            (user_id, now_ts, limit),
        ).fetchall()
    return [{"id": r[0], "en": r[1], "ru": r[2], "stage": r[3]} for r in rows]


def review_card(card_id: int, correct: bool):
    """Правильно — стадия растёт и интервал увеличивается; неправильно — сброс, повтор завтра."""
    now = datetime.now()
    with connect() as conn:
        row = conn.execute("SELECT stage FROM vocabulary WHERE id = ?", (card_id,)).fetchone()
        if row is None:
            return
        stage = row[0] or 0
        if correct:
            stage += 1
            days = REVIEW_INTERVALS_DAYS[min(stage - 1, len(REVIEW_INTERVALS_DAYS) - 1)]
        else:
            stage = 0
            days = 1
        conn.execute(
            "UPDATE vocabulary SET stage = ?, next_review_ts = ? WHERE id = ?",
            (stage, (now + timedelta(days=days)).timestamp(), card_id),
        )


# ---------------------------------------------------------------- напоминания

def get_users_to_remind() -> list:
    cutoff_ts = (datetime.now() - timedelta(hours=24)).timestamp()
    with connect() as conn:
        return conn.execute(
            "SELECT user_id, streak FROM users WHERE last_active_ts < ? AND reminded = 0",
            (cutoff_ts,),
        ).fetchall()


def mark_user_reminded(user_id: int):
    with connect() as conn:
        conn.execute("UPDATE users SET reminded = 1 WHERE user_id = ?", (user_id,))


def get_week_report_users() -> list:
    """Активные за последние 2 недели, кому недельный отчёт ещё не отправляли."""
    now = datetime.now()
    active_after = (now - timedelta(days=14)).timestamp()
    sent_before = (now - timedelta(days=6)).timestamp()
    with connect() as conn:
        rows = conn.execute(
            "SELECT user_id FROM users WHERE last_active_ts > ? "
            "AND (last_weekly_ts IS NULL OR last_weekly_ts < ?)",
            (active_after, sent_before),
        ).fetchall()
    return [r[0] for r in rows]


def mark_weekly_sent(user_id: int):
    with connect() as conn:
        conn.execute(
            "UPDATE users SET last_weekly_ts = ? WHERE user_id = ?",
            (datetime.now().timestamp(), user_id),
        )


# ---------------------------------------------------------------- личные сценарии

def add_custom_scenario(user_id: int, title: str, data: dict):
    """Возвращает id или None, если достигнут лимит."""
    with connect() as conn:
        cur = conn.cursor()
        n = cur.execute(
            "SELECT COUNT(*) FROM custom_scenarios WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        if n >= MAX_CUSTOM_SCENARIOS:
            return None
        cur.execute(
            "INSERT INTO custom_scenarios (user_id, title, data, created_ts) VALUES (?, ?, ?, ?)",
            (user_id, title, json.dumps(data, ensure_ascii=False), datetime.now().timestamp()),
        )
        return cur.lastrowid


def list_custom_scenarios(user_id: int) -> list:
    with connect() as conn:
        return conn.execute(
            "SELECT id, title FROM custom_scenarios WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        ).fetchall()


def get_custom_scenario(user_id: int, scenario_id: int):
    with connect() as conn:
        row = conn.execute(
            "SELECT data FROM custom_scenarios WHERE id = ? AND user_id = ?",
            (scenario_id, user_id),
        ).fetchone()
    if not row:
        return None
    try:
        return json.loads(row[0])
    except (TypeError, ValueError):
        return None


def delete_custom_scenario(user_id: int, scenario_id: int):
    with connect() as conn:
        conn.execute(
            "DELETE FROM custom_scenarios WHERE id = ? AND user_id = ?",
            (scenario_id, user_id),
        )


# ---------------------------------------------------------------- обратная связь и статистика

def add_feedback(user_id: int, kind: str, mission_id: int = None, text: str = None):
    """kind: 'up' / 'down' (оценка разбора) или 'text' (отзыв). Оценка разбора одна на ситуацию."""
    with connect() as conn:
        if kind in ("up", "down") and mission_id is not None:
            conn.execute(
                "DELETE FROM feedback WHERE user_id = ? AND mission_id = ? AND kind IN ('up', 'down')",
                (user_id, mission_id),
            )
        conn.execute(
            "INSERT INTO feedback (user_id, kind, mission_id, text, created_ts) VALUES (?, ?, ?, ?, ?)",
            (user_id, kind, mission_id, text, datetime.now().timestamp()),
        )


def get_stats() -> dict:
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    day_ago = (now - timedelta(days=1)).timestamp()
    with connect() as conn:
        cur = conn.cursor()

        def one(query, params=()):
            return cur.execute(query, params).fetchone()[0]

        return {
            "users": one("SELECT COUNT(*) FROM users"),
            "active_24h": one("SELECT COUNT(*) FROM users WHERE last_active_ts >= ?", (day_ago,)),
            "turns_today": (cur.execute("SELECT turns FROM usage_daily WHERE day = ?", (today,)).fetchone() or [0])[0],
            "missions": one("SELECT COUNT(*) FROM missions"),
            "achieved": one("SELECT COALESCE(SUM(achieved), 0) FROM missions"),
            "avg_score": round(one("SELECT COALESCE(AVG(score), 0) FROM missions"), 1),
            "thumbs_up": one("SELECT COUNT(*) FROM feedback WHERE kind = 'up'"),
            "thumbs_down": one("SELECT COUNT(*) FROM feedback WHERE kind = 'down'"),
            "text_feedback": one("SELECT COUNT(*) FROM feedback WHERE kind = 'text'"),
            "vocab": one("SELECT COUNT(*) FROM vocabulary"),
        }


def get_last_missions(limit: int = 5) -> list:
    """Последние разборы с оценками пользователей — чтобы проверять честность Gemini."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT m.id, m.user_id, m.title, m.achieved, m.score, m.eval_json, "
            "(SELECT kind FROM feedback f WHERE f.mission_id = m.id AND f.kind IN ('up', 'down') "
            " ORDER BY f.id DESC LIMIT 1) "
            "FROM missions m ORDER BY m.id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    result = []
    for mid, uid, title, achieved, score, raw, thumb in rows:
        try:
            summary = (json.loads(raw) or {}).get("summary", "") if raw else ""
        except ValueError:
            summary = ""
        result.append({"id": mid, "user_id": uid, "title": title, "achieved": bool(achieved),
                       "score": score, "summary": summary, "thumb": thumb})
    return result


# ---------------------------------------------------------------- приватность: экспорт и удаление

def export_user_data(user_id: int) -> dict:
    with connect() as conn:
        cur = conn.cursor()
        user = cur.execute(
            "SELECT level, score, missions, streak, weekly_goal FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        vocab = cur.execute(
            "SELECT phrase_en, phrase_ru, created_at, stage FROM vocabulary WHERE user_id = ? ORDER BY id",
            (user_id,),
        ).fetchall()
        missions = cur.execute(
            "SELECT title, achieved, score, xp, created_ts, eval_json FROM missions WHERE user_id = ? ORDER BY id",
            (user_id,),
        ).fetchall()
        scenarios = cur.execute(
            "SELECT title, data FROM custom_scenarios WHERE user_id = ? ORDER BY id", (user_id,)
        ).fetchall()
        feedback = cur.execute(
            "SELECT kind, text, created_ts FROM feedback WHERE user_id = ? ORDER BY id", (user_id,)
        ).fetchall()

    def day(ts):
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else None

    def parse(raw):
        try:
            return json.loads(raw) if raw else None
        except ValueError:
            return raw

    return {
        "telegram_user_id": user_id,
        "profile": dict(zip(["level", "xp", "missions", "streak", "weekly_goal"], user, strict=True)) if user else None,
        "vocabulary": [{"en": e, "ru": r, "added": c, "stage": st} for e, r, c, st in vocab],
        "missions": [{"title": t, "goal_achieved": bool(a), "score": sc, "xp": x, "date": day(ts),
                      "analysis": parse(raw)} for t, a, sc, x, ts, raw in missions],
        "custom_scenarios": [{"title": t, "data": parse(d)} for t, d in scenarios],
        "feedback": [{"kind": k, "text": tx, "date": day(ts)} for k, tx, ts in feedback],
    }


def delete_user_data(user_id: int):
    with connect() as conn:
        for table in ("vocabulary", "missions", "custom_scenarios", "feedback", "users"):
            conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))


# ---------------------------------------------------------------- резервные копии

def backup_db(backup_dir: str, keep: int = 7) -> str:
    """Консистентная копия базы (SQLite backup API), хранит последние `keep` копий."""
    os.makedirs(backup_dir, exist_ok=True)
    dest = os.path.join(backup_dir, datetime.now().strftime("vibetalk-%Y%m%d-%H%M%S.db"))
    src = sqlite3.connect(DB_NAME, timeout=10)
    try:
        dst = sqlite3.connect(dest)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    files = sorted(f for f in os.listdir(backup_dir) if f.startswith("vibetalk-") and f.endswith(".db"))
    for old in files[:-keep]:
        os.remove(os.path.join(backup_dir, old))
    return dest
