import asyncio
import html
import json
import logging
import os
import random
import tempfile
import time
import urllib.request
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime
from logging.handlers import RotatingFileHandler
from zoneinfo import ZoneInfo

from aiogram import BaseMiddleware, Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from dotenv import load_dotenv
from google.genai import types as T

import ai_helper as ai
import database as db
from scenarios_ext import CATEGORIES, SCENARIOS

load_dotenv()
LOG_DIR = os.getenv("LOG_DIR", "logs")
os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        RotatingFileHandler(os.path.join(LOG_DIR, "vibetalk.log"), maxBytes=2_000_000,
                            backupCount=5, encoding="utf-8"),
    ],
)
log = logging.getLogger("vibetalk")

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
if not TELEGRAM_TOKEN:
    raise SystemExit("Не задан TELEGRAM_TOKEN в .env")

DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "60"))                    # AI-реплик в сутки на человека
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
REMINDER_TZ = os.getenv("REMINDER_TZ", "Europe/Moscow")             # часовой пояс для напоминаний
GLOBAL_DAILY_LIMIT = int(os.getenv("GLOBAL_DAILY_LIMIT", "2000"))   # общий потолок реплик в сутки (защита бюджета)
HEALTHCHECK_URL = os.getenv("HEALTHCHECK_URL", "")                   # напр. https://hc-ping.com/xxxx (healthchecks.io)
EST_COST_PER_TURN_USD = 0.0015                                        # грубая оценка стоимости одной реплики
MAX_VOICE_SEC = 120
MAX_TEXT_LEN = 1000
MAX_HISTORY = 24                                                      # реплик (user+model) в памяти
DEFAULT_VOICE = ai.DEFAULT_VOICE

bot = Bot(token=TELEGRAM_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

# ------------------------------------------------------------------ тексты кнопок
BTN_SITUATIONS = "🌍 Жизненные ситуации"
BTN_PREP = "🗣 Мне надо сказать это"
BTN_QUICK = "⚡ Завис в моменте"
BTN_REVIEW = "🔁 Повторить фразы"
BTN_VOCAB = "📚 Мой словарь фраз"
BTN_PROGRESS = "📈 Мой прогресс"
BTN_MY = "⭐ Мои сценарии"
BTN_LEVEL = "🎯 Сменить уровень"
BTN_HINT = "💡 Подсказка в диалоге"
BTN_FINISH = "🏁 Завершить и разобрать"
BTN_BACK_MAIN = "⬅️ В главное меню"
BTN_HOME = "🏠 В меню"
BTN_BACK_CATS = "⬅️ К категориям"
BTN_LEVEL_TEST = "🧪 Определить уровень за 1 минуту"
BTN_DAILY = "▶️ Занятие на 5 минут"
BTN_EXIT = "❌ Выйти из диалога"
LEVEL_BUTTONS = ["🟢 Новичок (A1–A2)", "🟡 Средний (B1–B2)", "🔴 Продвинутый (C1)"]

# Кнопки из старой версии бота (у пользователей клавиатура могла остаться прежней)
LEGACY_PREP = "⚡ Моя ситуация сегодня"
LEGACY_HINT = "💡 Подсказка (Завис)"

MENU_TEXTS = (
    {BTN_SITUATIONS, BTN_PREP, BTN_QUICK, BTN_REVIEW, BTN_VOCAB, BTN_PROGRESS, BTN_MY,
     BTN_LEVEL, BTN_HINT, BTN_FINISH, BTN_BACK_MAIN, BTN_HOME, BTN_BACK_CATS, BTN_LEVEL_TEST,
     LEGACY_PREP, LEGACY_HINT, BTN_DAILY, BTN_EXIT}
    | set(LEVEL_BUTTONS) | set(CATEGORIES) | set(SCENARIOS)
)

main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text=BTN_DAILY)],
        [KeyboardButton(text=BTN_PREP), KeyboardButton(text=BTN_QUICK)],
        [KeyboardButton(text=BTN_SITUATIONS), KeyboardButton(text=BTN_REVIEW)],
        [KeyboardButton(text=BTN_PROGRESS)],
    ],
    resize_keyboard=True,
)

# Внутри диалога показываем только то, что нужно в диалоге
dialog_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text=BTN_HINT), KeyboardButton(text=BTN_FINISH)],
        [KeyboardButton(text=BTN_EXIT)],
    ],
    resize_keyboard=True,
)

level_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text=LEVEL_BUTTONS[0])],
        [KeyboardButton(text=LEVEL_BUTTONS[1])],
        [KeyboardButton(text=LEVEL_BUTTONS[2])],
        [KeyboardButton(text=BTN_LEVEL_TEST)],
        [KeyboardButton(text=BTN_BACK_MAIN)],
    ],
    resize_keyboard=True,
)


def make_grid(titles: list) -> list:
    it = iter(titles)
    rows = []
    for first in it:
        second = next(it, None)
        if second:
            rows.append([KeyboardButton(text=first), KeyboardButton(text=second)])
        else:
            rows.append([KeyboardButton(text=first)])
    return rows


def build_categories_menu() -> ReplyKeyboardMarkup:
    rows = make_grid(list(CATEGORIES.keys()))
    rows.append([KeyboardButton(text=BTN_BACK_MAIN)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def build_sub_menu(category_name: str) -> ReplyKeyboardMarkup:
    rows = make_grid(CATEGORIES[category_name])
    rows.append([KeyboardButton(text=BTN_BACK_CATS), KeyboardButton(text=BTN_HOME)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


# ------------------------------------------------------------------ сессии (в памяти)
sessions: dict = {}
locks = defaultdict(asyncio.Lock)    # одна реплика пользователя обрабатывается за раз


def get_session(user_id: int) -> dict:
    s = sessions.get(user_id)
    if s is None:
        s = sessions[user_id] = {
            "mode": "chat",          # chat | level_test | prep | quick | review
            "history": [],           # список T.Content (user/model)
            "voice": DEFAULT_VOICE,
            "scenario": None,        # активная ситуация
            "last_scenario": None,   # для кнопки «Пройти ещё раз»
            "pending": None,         # подготовленный сценарий «Мне надо сказать это»
            "user_turns": 0,         # сколько реплик сказал ученик в активной ситуации
            "review": None,
            "last_quick": None,
        }
    s["ts"] = time.time()
    return s


def purge_sessions(max_idle_sec: int = 12 * 3600):
    now = time.time()
    for uid in [u for u, s in sessions.items() if now - s.get("ts", now) > max_idle_sec]:
        sessions.pop(uid, None)
        locks.pop(uid, None)


class ModeResetMiddleware(BaseMiddleware):
    """Нажатие любой кнопки меню сбрасывает режим ожидания (тест уровня, подготовка и т.д.)."""

    async def __call__(self, handler, event, data):
        if isinstance(event, types.Message) and event.text in MENU_TEXTS and event.from_user:
            get_session(event.from_user.id)["mode"] = "chat"
        return await handler(event, data)


dp.message.middleware(ModeResetMiddleware())


# ------------------------------------------------------------------ вспомогательное
def esc(x) -> str:
    return html.escape(str(x if x is not None else ""))


def as_text(v) -> str:
    if isinstance(v, list):
        return "; ".join(str(i) for i in v if i)
    return str(v or "").strip()


def progress_bar(done: int, goal: int) -> str:
    goal = max(goal, 1)
    filled = min(done, goal)
    return "▰" * filled + "▱" * (goal - filled)


def split_reply(raw: str):
    done = "#DONE" in raw
    raw = raw.replace("#DONE", "").strip()
    eng, _, rus = raw.partition("|||")
    return eng.strip(), rus.strip(), done


def clean_pairs(items, k1="en", k2="ru") -> list:
    out = []
    for it in items or []:
        if isinstance(it, dict):
            a, b = str(it.get(k1, "")).strip(), str(it.get(k2, "")).strip()
            if a and b:
                out.append({k1: a, k2: b})
    return out


def cheatsheet_html(phrases: list) -> str:
    return "\n".join(f"• <i>{esc(p['en'])}</i> — {esc(p['ru'])}" for p in phrases)


async def send_long(chat_id: int, text: str, reply_markup=None):
    chunks, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > 3800:
            chunks.append(cur)
            cur = ""
        cur += line + "\n"
    if cur.strip():
        chunks.append(cur)
    for i, chunk in enumerate(chunks):
        last = i == len(chunks) - 1
        await bot.send_message(chat_id, chunk.rstrip(), reply_markup=reply_markup if last else None)


def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


_alert_last: dict = {}


async def alert(key: str, text: str, cooldown: int = 1800):
    """Сообщение администраторам (не чаще раза в `cooldown` секунд для одного вида проблем)."""
    now = time.time()
    if now - _alert_last.get(key, 0) < cooldown:
        return
    _alert_last[key] = now
    for admin in ADMIN_IDS:
        try:
            await bot.send_message(admin, text)
        except Exception:
            log.warning("Не удалось отправить уведомление админу %s", admin)


async def gemini_failed(where: str):
    log.exception("Ошибка Gemini в %s", where)
    await alert("gemini", f"🚨 Ошибка Gemini ({where}). Подробности в логе. "
                          f"Если повторяется — проверьте ключ, лимиты и GEMINI_MODEL.")


tts_stats = {"edge": 0, "gtts": 0, "fail": 0}
_tts_fail_streak = 0


async def note_tts(provider: str):
    global _tts_fail_streak
    tts_stats[provider] = tts_stats.get(provider, 0) + 1
    if provider == "edge":
        _tts_fail_streak = 0
        return
    _tts_fail_streak += 1
    if _tts_fail_streak >= 3:
        what = ("работает запасной голос gTTS" if provider == "gtts"
                else "озвучка не работает совсем, люди получают только текст")
        await alert("tts", f"🔈 Основная озвучка (edge-tts) недоступна {_tts_fail_streak} раз подряд: {what}.",
                    cooldown=3600)


async def check_limit(chat_id: int, uid: int) -> bool:
    if is_admin(uid):
        return True
    result = db.consume_turn(uid, DAILY_LIMIT, GLOBAL_DAILY_LIMIT)
    if result == "ok":
        return True
    if result == "global_limit":
        await alert("global_limit", f"⚠️ Достигнут общий дневной лимит {GLOBAL_DAILY_LIMIT} реплик. "
                                    f"Новые запросы отклоняются до завтра (лимит меняется в .env: GLOBAL_DAILY_LIMIT).",
                    cooldown=6 * 3600)
        await bot.send_message(chat_id, "⏳ Сегодня тренер очень загружен. Загляни завтра — продолжим!")
        return False
    await bot.send_message(
        chat_id,
        f"⏳ На сегодня лимит {DAILY_LIMIT} реплик с тренером исчерпан. Отдыхай — завтра продолжим! "
        f"А пока можно посмотреть «{BTN_VOCAB}»."
    )
    return False


@asynccontextmanager
async def voice_file(message: types.Message):
    """Скачивает голосовое во временный файл и гарантированно удаляет его."""
    fd, path = tempfile.mkstemp(suffix=".ogg")
    os.close(fd)
    try:
        tg_file = await bot.get_file(message.voice.file_id)
        await bot.download_file(tg_file.file_path, path)
        yield path
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


async def send_tts(chat_id: int, text: str, caption: str = "", voice: str = DEFAULT_VOICE,
                   reply_markup=None, uid: int = None):
    """Озвучивает английский текст и отправляет голосовым. Если озвучка упала — шлёт текст."""
    await bot.send_chat_action(chat_id, "record_voice")
    fd, path = tempfile.mkstemp(suffix=".mp3")
    os.close(fd)
    try:
        rate = ai.rate_for_level(db.get_level(uid)) if uid else None   # темп речи зависит от уровня
        provider = await asyncio.wait_for(ai.text_to_speech(text, path, voice, rate), timeout=75)
        await note_tts(provider)
        short = len(caption) <= 1000
        await bot.send_voice(
            chat_id, FSInputFile(path),
            caption=caption if short else None,
            reply_markup=reply_markup if short else None,
        )
        if not short:
            await bot.send_message(chat_id, caption, reply_markup=reply_markup)
    except Exception:
        log.exception("Озвучка не получилась")
        await note_tts("fail")
        await bot.send_message(chat_id, caption or esc(text), reply_markup=reply_markup)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def normalize_scenario(sc: dict) -> dict:
    return {
        "title": sc["title"],
        "desc": sc["desc"],
        "goal": sc["goal"],
        "cheatsheet": sc["cheatsheet"],
        "role": sc.get("role") or sc.get("prompt", ""),
        "twists": sc.get("twists") or [],
        "success": sc.get("success") or [sc["goal"]],
        "voice": sc.get("voice"),
    }


# ------------------------------------------------------------------ напоминания
PHRASES_OF_DAY = [
    ("Could you give me a hand with this?", "Не могли бы вы помочь мне с этим?"),
    ("I'm just looking, thanks.", "Я просто смотрю, спасибо."),
    ("Could you say that again, please?", "Можете повторить, пожалуйста?"),
    ("How long will it take?", "Сколько это займёт времени?"),
    ("I'd like to return this, please.", "Я хотел бы вернуть это."),
    ("Is this seat taken?", "Это место занято?"),
    ("Sorry, I didn't catch that.", "Простите, я не расслышал."),
    ("That works for me.", "Меня это устраивает."),
]


async def safe_send(uid: int, text: str) -> bool:
    """True — сообщение обработано (отправлено или бот заблокирован, повторять не надо)."""
    try:
        await bot.send_message(uid, text)
        return True
    except TelegramForbiddenError:
        return True
    except Exception:
        log.warning("Не удалось отправить напоминание %s", uid, exc_info=True)
        return False


def week_report_text(uid: int) -> str:
    w = db.get_week_stats(uid)
    u = db.touch_user(uid)
    return (
        "📅 <b>Твоя неделя в VibeTalk</b>\n\n"
        f"🎯 Ситуаций: {progress_bar(w['missions'], w['goal'])} {w['missions']}/{w['goal']}\n"
        f"🏆 Из них с достигнутой целью: {w['achieved']}\n"
        f"📚 Новых фраз: {w['new_phrases']}\n"
        f"⚡ Очков за неделю: {w['xp']} XP\n"
        f"🔥 Ударный режим: {u['streak']} дн.\n\n"
        + ("Отличная неделя! Так держать 💪" if w["missions"] >= w["goal"]
           else "Даже одна короткая ситуация в день уже даёт результат. Начнём новую неделю? 🚀")
    )


async def reminder_worker():
    tz = ZoneInfo(REMINDER_TZ)
    while True:
        await asyncio.sleep(1800)
        try:
            purge_sessions()
            now = datetime.now(tz)
            if not (10 <= now.hour < 21):
                continue

            for uid, streak in db.get_users_to_remind():
                due = db.count_due(uid)
                if due:
                    body = (f"🔁 У тебя {due} фраз ждут повторения — это 3 минуты. "
                            f"Нажми «{BTN_REVIEW}»!")
                else:
                    en, ru = random.choice(PHRASES_OF_DAY)
                    body = (f"💡 <i>Фраза дня:</i> «{esc(en)}» — <i>{esc(ru)}</i>\n"
                            f"Попробуй применить её в «{BTN_SITUATIONS}».")
                text = (f"⏰ Время 5-минутной практики в VibeTalk!\n\n"
                        f"Твой ударный режим: {streak} дн. подряд 🔥\n{body}")
                if await safe_send(uid, text):
                    db.mark_user_reminded(uid)

            if now.weekday() == 6 and now.hour >= 18:
                for uid in db.get_week_report_users():
                    if await safe_send(uid, week_report_text(uid)):
                        db.mark_weekly_sent(uid)
        except Exception:
            log.exception("Ошибка в reminder_worker")


# ------------------------------------------------------------------ старт и меню
@dp.message(CommandStart())
async def start_cmd(message: types.Message):
    uid = message.from_user.id
    user_db = db.touch_user(uid)
    s = get_session(uid)

    if user_db.get("is_new"):
        s["mode"] = "level_test"
        s["history"] = []
        await message.answer(
            "👋 Добро пожаловать в <b>VibeTalk</b> — тренажёр живого английского для реальных жизненных ситуаций!\n\n"
            "Чтобы подстроить сложность под тебя, давай за 30 секунд определим уровень.\n\n"
            "🎙 <b>Ответь голосом на английском (3–4 предложения):</b>\n"
            "<i>Where are you from, what do you do, and what is your main goal in English?</i>\n"
            "<i>(Откуда ты, чем занимаешься и какая у тебя главная цель в английском?)</i>\n\n"
            "👇 Или просто выбери свой уровень кнопкой ниже:\n\n"
            "<i>Продолжая, ты соглашаешься на обработку голоса и текста сервисом Gemini (Google) "
            "для работы тренера. Подробнее: /privacy</i>",
            reply_markup=level_menu,
        )
    else:
        s["mode"] = "chat"
        due = db.count_due(uid)
        extra = f"\n🔁 Фраз на повторение: {due}" if due else ""
        await message.answer(
            f"👋 С возвращением в <b>VibeTalk</b>!\n\n"
            f"📊 Твой уровень: {esc(user_db['level'])}\n"
            f"🔥 Ударный режим: {user_db['streak']} дн. подряд{extra}\n\n"
            f"👇 Выбери действие в меню:",
            reply_markup=main_menu,
        )


@dp.message(F.text.in_([BTN_BACK_MAIN, BTN_HOME]))
async def back_to_main(message: types.Message):
    await message.answer("Главное меню 👇", reply_markup=main_menu)


@dp.message(F.text == BTN_LEVEL)
async def choose_level_menu(message: types.Message):
    user_db = db.touch_user(message.from_user.id)
    await message.answer(
        f"🎯 ПРОВЕРКА И НАСТРОЙКА УРОВНЯ\n\nСейчас выбран: {esc(user_db['level'])}",
        reply_markup=level_menu,
    )


@dp.message(F.text.in_(LEVEL_BUTTONS))
async def set_level(message: types.Message):
    _, new_lvl = message.text.split(" ", 1)
    db.update_user_level(message.from_user.id, new_lvl)
    await message.answer(f"✅ Установлен уровень: {esc(new_lvl)}!", reply_markup=main_menu)


@dp.message(F.text == BTN_LEVEL_TEST)
async def start_level_test(message: types.Message):
    s = get_session(message.from_user.id)
    s["mode"] = "level_test"
    await message.answer(
        "🧪 ПРОВЕРКА УРОВНЯ ЗА 1 МИНУТУ\n\n"
        "Ответь голосом на английском (3–4 предложения):\n"
        "🎙 Where are you from, what do you do, and what is your main goal in English?\n"
        "<i>(Откуда ты, чем занимаешься и какая у тебя главная цель в английском?)</i>",
        reply_markup=main_menu,
    )


@dp.message(F.text.in_([BTN_SITUATIONS, BTN_BACK_CATS]))
async def open_categories(message: types.Message):
    await message.answer("🌍 ВЫБЕРИ СФЕРУ ЖИЗНИ:", reply_markup=build_categories_menu())


@dp.message(F.text.in_(list(CATEGORIES.keys())))
async def open_category_items(message: types.Message):
    await message.answer(
        f"📂 <b>{esc(message.text)}</b>\nВыбери конкретную ситуацию:",
        reply_markup=build_sub_menu(message.text),
    )


# ------------------------------------------------------------------ ролевая игра
async def start_roleplay(chat_id: int, uid: int, sc: dict):
    s = get_session(uid)
    s.update(
        history=[], mode="chat", scenario=sc, last_scenario=sc, user_turns=0,
        voice=sc.get("voice") or ai.pick_voice(sc.get("role", "")),
    )
    intro = (
        f"<b>{esc(sc['title'])}</b>\n"
        f"📍 <b>Ситуация:</b> {esc(sc['desc'])}\n"
        f"🎯 <b>Твоя задача:</b> {esc(sc['goal'])}\n\n"
        f"🔑 <b>ШПАРГАЛКА ПЕРЕД БОЕМ:</b>\n{sc['cheatsheet']}\n\n"
        f"🎙 Слушай собеседника и отвечай голосом! Застрял — «{BTN_HINT}». "
        f"Закончил — «{BTN_FINISH}»."
    )
    await bot.send_message(chat_id, intro, reply_markup=dialog_menu)
    await roleplay_turn(chat_id, uid, kickoff=True)


async def roleplay_turn(chat_id: int, uid: int, text: str = None, audio_path: str = None,
                        kickoff: bool = False):
    s = get_session(uid)
    sc = s["scenario"]
    if not await check_limit(chat_id, uid):
        return
    user_db = db.touch_user(uid)
    await bot.send_chat_action(chat_id, "record_voice")

    if kickoff:
        parts = [T.Part.from_text(text="Начни сцену первой репликой в роли. Формат: английский ||| русский.")]
    else:
        parts = []
        if audio_path:
            parts.append(ai.upload_audio(audio_path))
            parts.append(T.Part.from_text(text="(Ученик ответил голосом. Ответь в роли. Формат: английский ||| русский.)"))
        else:
            parts.append(T.Part.from_text(text=text))
    user_turn = T.Content(role="user", parts=parts)

    try:
        raw = await ai.ask_gemini(s["history"][-8:] + [user_turn], level=user_db["level"], scenario=sc)
    except Exception:
        await gemini_failed("roleplay_turn")
        await bot.send_message(chat_id, "⏳ Собеседник задумался, повтори реплику ещё раз!")
        return

    s["history"] += [user_turn, T.Content(role="model", parts=[T.Part.from_text(text=raw)])]
    s["history"] = s["history"][-MAX_HISTORY:]
    if not kickoff:
        s["user_turns"] += 1

    eng, rus, done = split_reply(raw)
    caption = f"🇬🇧 {esc(eng)}" + (f"\n\n🇷🇺 {esc(rus)}" if rus else "")
    await send_tts(chat_id, eng or raw, caption, voice=s.get("voice", DEFAULT_VOICE), uid=uid)

    if done:
        await bot.send_message(
            chat_id,
            f"✅ Похоже, ты решил задачу! Нажми «{BTN_FINISH}» — разберу диалог и покажу, что получилось."
        )


@dp.message(F.text.in_(list(SCENARIOS.keys())))
async def start_scenario(message: types.Message):
    uid = message.from_user.id
    db.touch_user(uid)
    async with locks[uid]:
        await start_roleplay(message.chat.id, uid, normalize_scenario(SCENARIOS[message.text]))


@dp.message(F.text.in_([BTN_HINT, LEGACY_HINT]))
async def get_hint(message: types.Message):
    uid, chat_id = message.from_user.id, message.chat.id
    async with locks[uid]:
        s = get_session(uid)
        if not s["scenario"] or not s["history"]:
            await message.answer(f"💡 Подсказка работает внутри диалога. Сначала выбери ситуацию в «{BTN_SITUATIONS}».")
            return
        if not await check_limit(chat_id, uid):
            return
        user_db = db.touch_user(uid)
        await bot.send_chat_action(chat_id, "typing")
        ask = T.Content(role="user", parts=[T.Part.from_text(
            text="Ученик нажал «Подсказка». Дай на русском 2 живые фразы на английском с переводом "
                 "для ответа на последнюю реплику собеседника прямо сейчас.")])
        try:
            raw = await ai.ask_gemini(s["history"][-8:] + [ask], level=user_db["level"], scenario=s["scenario"])
        except Exception:
            await gemini_failed("подсказка")
            await message.answer("⏳ Не получилось придумать подсказку, нажми ещё раз!")
            return
        await message.answer(esc(raw.replace("|||", "\n")))


def build_report(res: dict, sc: dict, xp: int, achieved: bool, week: dict) -> str:
    lines = [
        "🏆 <b>Итог ситуации:</b> " + ("✅ цель достигнута!" if achieved else "⚠️ цель пока не достигнута"),
    ]
    if res.get("summary"):
        lines.append(esc(as_text(res["summary"])))

    if res.get("good"):
        lines += ["", "📊 <b>Что получилось хорошо:</b>", esc(as_text(res["good"]))]

    mistakes = [m for m in (res.get("mistakes") or []) if isinstance(m, dict) and m.get("better")]
    if mistakes:
        lines += ["", "🔧 <b>Над чем поработать:</b>"]
        for m in mistakes[:3]:
            said = f"«{esc(m.get('said'))}» → " if m.get("said") else ""
            lines.append(f"• {said}<b>{esc(m.get('better'))}</b>")
            if m.get("why"):
                lines.append(f"   <i>{esc(m.get('why'))}</i>")

    pron = [p for p in (res.get("pronunciation") or []) if isinstance(p, dict) and p.get("word")]
    if pron:
        lines += ["", "🎧 <b>Произношение:</b>"]
        for p in pron[:3]:
            lines.append(f"• <b>{esc(p.get('word'))}</b> — {esc(p.get('tip'))}")

    phrases = clean_pairs(res.get("phrases"))
    if phrases:
        lines += ["", "🛠 <b>Апгрейд в твой словарный запас:</b>"]
        lines += [f"✨ <b>{esc(p['en'])}</b> — {esc(p['ru'])}" for p in phrases]
        lines.append("\n💾 Сохранено в «📚 Мой словарь фраз». Через день предложу их повторить!")

    lines.append(
        f"\n⚡ +{xp} XP · 🎯 Неделя: {progress_bar(week['missions'], week['goal'])} "
        f"{week['missions']}/{week['goal']}"
    )
    return "\n".join(lines)


async def typing_loop(chat_id: int, action: str = "typing"):
    """Обновляет индикатор «печатает…» каждые 4 секунды, пока задачу не отменят."""
    while True:
        try:
            await bot.send_chat_action(chat_id, action)
        except Exception:
            pass
        await asyncio.sleep(4)


async def finish_flow(chat_id: int, uid: int):
    s = get_session(uid)
    sc = s["scenario"]
    if not sc or s["user_turns"] < 2:
        await bot.send_message(
            chat_id,
            "🏁 Чтобы разобрать диалог, нужно сказать хотя бы 2 реплики. "
            f"Выбери ситуацию в «{BTN_SITUATIONS}» и поговори с собеседником!"
        )
        return
    if not await check_limit(chat_id, uid):
        return
    user_db = db.touch_user(uid)
    await bot.send_message(chat_id, "🧐 Разбираю диалог — это может занять до минуты…", reply_markup=main_menu)

    typing = asyncio.create_task(typing_loop(chat_id))     # «печатает…» пока ждём ответ модели
    try:
        res = await ai.evaluate_mission(s["history"], sc, user_db["level"])
    except Exception:
        await gemini_failed("итоговый разбор")
        await bot.send_message(chat_id, f"⏳ Не получилось составить разбор. Нажми «{BTN_FINISH}» ещё раз — диалог сохранён.",
                               reply_markup=dialog_menu)
        return
    finally:
        typing.cancel()

    achieved = bool(res.get("achieved"))
    try:
        score = max(0, min(100, int(res.get("score", 0))))
    except (TypeError, ValueError):
        score = 0
    xp = 10 + (20 if achieved else 0) + score // 10

    db.save_phrases_to_vocab(uid, clean_pairs(res.get("phrases")))
    mission_id = db.record_mission(uid, sc["title"], achieved, score, xp, raw=res)
    week = db.get_week_stats(uid)

    s["last_scenario"] = sc
    s["scenario"], s["history"], s["user_turns"] = None, [], 0

    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🔄 Пройти ещё раз", callback_data="again"),
        InlineKeyboardButton(text="🔁 Повторить фразы", callback_data="review_start"),
    ], [
        InlineKeyboardButton(text="👍 Разбор точный", callback_data=f"fb:up:{mission_id}"),
        InlineKeyboardButton(text="👎 Неточный", callback_data=f"fb:down:{mission_id}"),
    ]])
    await send_long(chat_id, build_report(res, sc, xp, achieved, week), reply_markup=kb)


@dp.message(F.text == BTN_FINISH)
async def finish_mission(message: types.Message):
    async with locks[message.from_user.id]:
        await finish_flow(message.chat.id, message.from_user.id)


@dp.message(F.text == BTN_DAILY)
async def daily_session(message: types.Message):
    """Одна кнопка вместо выбора: повторение, если фразы ждут, иначе новая ситуация."""
    uid, chat_id = message.from_user.id, message.chat.id
    db.touch_user(uid)
    async with locks[uid]:
        due = db.count_due(uid)
        if due >= 3:
            await bot.send_message(chat_id, f"🔁 Начнём с повторения: {due} фраз ждут тебя.")
            await start_review_flow(chat_id, uid)
            return
        done = set(db.recent_mission_titles(uid))
        pool = [k for k, v in SCENARIOS.items() if v["title"] not in done] or list(SCENARIOS)
        await bot.send_message(chat_id, "🎲 Ситуация на сегодня выбрана для тебя:")
        await start_roleplay(chat_id, uid, normalize_scenario(SCENARIOS[random.choice(pool)]))


@dp.message(F.text == BTN_EXIT)
async def exit_dialog(message: types.Message):
    s = get_session(message.from_user.id)
    s["scenario"], s["history"], s["user_turns"], s["mode"] = None, [], 0, "chat"
    await message.answer("Вышли из диалога. Что дальше? 👇", reply_markup=main_menu)


# ------------------------------------------------------------------ «Мне надо сказать это»
@dp.message(F.text.in_([BTN_PREP, LEGACY_PREP]))
async def ask_prep(message: types.Message):
    get_session(message.from_user.id)["mode"] = "prep"
    await message.answer(
        "🗣 <b>Мне надо сказать это</b>\n\n"
        "Опиши по-русски, что тебе предстоит сказать по-английски — голосом или текстом. Например:\n"
        "<i>«Завтра звоню в банк, нужно заблокировать карту»</i>\n"
        "<i>«В пятницу собеседование на удалёнку»</i>\n\n"
        "Я подготовлю ключевые фразы, вероятные вопросы собеседника и сразу устрою репетицию.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="⭐ Мои сохранённые сценарии", callback_data="m_my")
        ]]),
    )


async def do_prep(chat_id: int, uid: int, text: str = None, audio_path: str = None):
    s = get_session(uid)
    if text and len(text.strip()) < 8:
        await bot.send_message(chat_id, "Расскажи чуть подробнее: где ты будешь и что нужно сделать или получить?")
        return
    if not await check_limit(chat_id, uid):
        s["mode"] = "prep"
        return
    user_db = db.touch_user(uid)
    s["mode"] = "chat"
    await bot.send_chat_action(chat_id, "typing")
    await bot.send_message(chat_id, "🛠 Готовлю сценарий под твою ситуацию…")

    try:
        res = await ai.prepare_scenario(user_text=text, audio_path=audio_path, level=user_db["level"])
        phrases = clean_pairs(res.get("phrases"))
        if not phrases or not res.get("goal"):
            raise ValueError("Пустой сценарий")
        questions = []
        for q in res.get("questions") or []:
            if isinstance(q, dict) and q.get("en") and q.get("ru"):
                questions.append({k: str(q.get(k, "")).strip()
                                  for k in ("en", "ru", "answer_en", "answer_ru")})
        sc = {
            "title": str(res.get("title") or "🗣 МОЯ СИТУАЦИЯ")[:80],
            "desc": str(res.get("desc") or "Ситуация, которую ты описал."),
            "goal": str(res["goal"]),
            "cheatsheet": cheatsheet_html(phrases),
            "role": str(res.get("role_prompt") or "Ты собеседник в этой ситуации."),
            "twists": [str(t) for t in (res.get("twists") or [])][:3],
            "success": [str(t) for t in (res.get("success") or [])][:3] or [str(res["goal"])],
            "voice": ai.voice_for(bool(res.get("voice_male")), bool(res.get("british"))),
            "phrases": phrases,
            "questions": questions,
        }
    except Exception:
        await gemini_failed("подготовка сценария")
        s["mode"] = "prep"
        await bot.send_message(chat_id, "⏳ Не получилось подготовить сценарий. Опиши ситуацию ещё раз, чуть подробнее.")
        return

    s["pending"] = sc
    lines = [
        f"🎯 <b>{esc(sc['title'])}</b>",
        f"📍 {esc(sc['desc'])}",
        f"✅ <b>Цель:</b> {esc(sc['goal'])}",
        "",
        "🔑 <b>Ключевые фразы:</b>",
        sc["cheatsheet"],
    ]
    if questions:
        lines += ["", "❓ <b>Что у тебя могут спросить:</b>"]
        for i, q in enumerate(questions, 1):
            lines.append(f"{i}. <i>{esc(q['en'])}</i> — {esc(q['ru'])}")
            if q.get("answer_en"):
                lines.append(f"   ↳ <i>{esc(q['answer_en'])}</i> — {esc(q.get('answer_ru'))}")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎭 Прорепетировать сейчас", callback_data="prep_go")],
        [InlineKeyboardButton(text="💾 Сохранить сценарий", callback_data="prep_save"),
         InlineKeyboardButton(text="📚 Фразы в словарь", callback_data="prep_vocab")],
    ])
    await send_long(chat_id, "\n".join(lines), reply_markup=kb)


@dp.callback_query(F.data == "prep_go")
async def cb_prep_go(cb: types.CallbackQuery):
    await cb.answer()
    uid = cb.from_user.id
    async with locks[uid]:
        sc = get_session(uid).get("pending")
        if not sc:
            await bot.send_message(cb.message.chat.id, f"Сценарий устарел. Нажми «{BTN_PREP}» и опиши ситуацию заново.")
            return
        await start_roleplay(cb.message.chat.id, uid, sc)


@dp.callback_query(F.data == "prep_save")
async def cb_prep_save(cb: types.CallbackQuery):
    uid = cb.from_user.id
    sc = get_session(uid).get("pending")
    if not sc:
        await cb.answer("Сценарий устарел, подготовь его заново", show_alert=True)
        return
    new_id = db.add_custom_scenario(uid, sc["title"], sc)
    if new_id is None:
        await cb.answer(f"Можно хранить до {db.MAX_CUSTOM_SCENARIOS} сценариев. Удали ненужные в «{BTN_MY}».", show_alert=True)
    else:
        await cb.answer(f"Сохранено в «{BTN_MY}» ⭐", show_alert=True)


@dp.callback_query(F.data == "prep_vocab")
async def cb_prep_vocab(cb: types.CallbackQuery):
    uid = cb.from_user.id
    sc = get_session(uid).get("pending")
    if not sc:
        await cb.answer("Сценарий устарел", show_alert=True)
        return
    saved = db.save_phrases_to_vocab(uid, sc.get("phrases", []))
    await cb.answer(f"Новых фраз в словаре: {saved} 📚", show_alert=True)


# ------------------------------------------------------------------ «Мои сценарии»
async def my_scenarios_flow(chat_id: int, uid: int):
    rows = db.list_custom_scenarios(uid)
    if not rows:
        await bot.send_message(
            chat_id,
            f"⭐ Здесь будут твои личные сценарии.\n\nНажми «{BTN_PREP}», опиши реальную ситуацию "
            f"и сохрани подготовленный сценарий — потом сможешь репетировать его когда угодно."
        )
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"▶️ {title[:38]}", callback_data=f"cs_run:{sid}"),
         InlineKeyboardButton(text="🗑", callback_data=f"cs_del:{sid}")]
        for sid, title in rows
    ])
    await bot.send_message(chat_id, "⭐ <b>Твои сценарии</b> — выбери, какой прорепетировать:", reply_markup=kb)


@dp.message(F.text == BTN_MY)
async def my_scenarios(message: types.Message):
    await my_scenarios_flow(message.chat.id, message.from_user.id)


@dp.callback_query(F.data == "m_my")
async def cb_m_my(cb: types.CallbackQuery):
    await cb.answer()
    await my_scenarios_flow(cb.message.chat.id, cb.from_user.id)


@dp.callback_query(F.data.startswith("cs_run:"))
async def cb_cs_run(cb: types.CallbackQuery):
    await cb.answer()
    uid = cb.from_user.id
    async with locks[uid]:
        data = db.get_custom_scenario(uid, int(cb.data.split(":", 1)[1]))
        if not data:
            await bot.send_message(cb.message.chat.id, "Не нашёл этот сценарий — возможно, он уже удалён.")
            return
        get_session(uid)["pending"] = data
        await start_roleplay(cb.message.chat.id, uid, data)


@dp.callback_query(F.data.startswith("cs_del:"))
async def cb_cs_del(cb: types.CallbackQuery):
    uid = cb.from_user.id
    db.delete_custom_scenario(uid, int(cb.data.split(":", 1)[1]))
    await cb.answer("Удалено 🗑")
    rows = db.list_custom_scenarios(uid)
    if not rows:
        await cb.message.edit_text("⭐ Сценариев больше нет.")
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"▶️ {title[:38]}", callback_data=f"cs_run:{sid}"),
         InlineKeyboardButton(text="🗑", callback_data=f"cs_del:{sid}")]
        for sid, title in rows
    ])
    await cb.message.edit_reply_markup(reply_markup=kb)


@dp.callback_query(F.data == "again")
async def cb_again(cb: types.CallbackQuery):
    await cb.answer()
    uid = cb.from_user.id
    async with locks[uid]:
        sc = get_session(uid).get("last_scenario")
        if not sc:
            await bot.send_message(cb.message.chat.id, f"Выбери ситуацию в «{BTN_SITUATIONS}».")
            return
        await start_roleplay(cb.message.chat.id, uid, sc)


# ------------------------------------------------------------------ «Завис в моменте»
@dp.message(F.text == BTN_QUICK)
async def ask_quick(message: types.Message):
    get_session(message.from_user.id)["mode"] = "quick"
    await message.answer(
        "⚡ <b>Завис в моменте</b>\n\n"
        "Скажи или напиши по-русски, что хочешь сказать — я мгновенно дам естественную английскую фразу "
        "с озвучкой. Можно присылать много запросов подряд.\n\n"
        "Выйти из режима — любая кнопка меню."
    )


async def do_quick(chat_id: int, uid: int, text: str = None, audio_path: str = None):
    s = get_session(uid)
    if not await check_limit(chat_id, uid):
        return
    user_db = db.touch_user(uid)
    await bot.send_chat_action(chat_id, "typing")
    try:
        res = await ai.quick_phrase(user_text=text, audio_path=audio_path, level=user_db["level"])
        en = str(res.get("en", "")).strip()
        if not en:
            raise ValueError("Пустая фраза")
    except Exception:
        await gemini_failed("быстрая фраза")
        await bot.send_message(chat_id, "⏳ Не получилось подобрать фразу. Скажи ещё раз, чуть подробнее.")
        return

    ru = str(res.get("ru", "")).strip()
    s["last_quick"] = {"en": en, "ru": ru or (text or "")}
    lines = [f"🇬🇧 <b>{esc(en)}</b>"]
    if ru:
        lines.append(f"🇷🇺 {esc(ru)}")
    alts = [a for a in (res.get("alts") or []) if isinstance(a, dict) and a.get("en")]
    if alts:
        lines += ["", "➕ <b>Ещё варианты:</b>"]
        lines += [f"• <i>{esc(a['en'])}</i> — {esc(a.get('note'))}" for a in alts[:2]]
    if res.get("tip"):
        lines += ["", f"💡 {esc(res['tip'])}"]
    lines += ["", "🎙 Повтори вслух 2–3 раза — так фраза запомнится."]
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="💾 В словарь", callback_data="quick_save")
    ]])
    await send_tts(chat_id, en, "\n".join(lines), voice=DEFAULT_VOICE, reply_markup=kb, uid=uid)


@dp.callback_query(F.data == "quick_save")
async def cb_quick_save(cb: types.CallbackQuery):
    q = get_session(cb.from_user.id).get("last_quick")
    if not q or not q.get("ru"):
        await cb.answer("Не нашёл фразу, попроси ещё раз", show_alert=True)
        return
    saved = db.save_phrases_to_vocab(cb.from_user.id, [q])
    await cb.answer("Сохранено в словарь 💾" if saved else "Эта фраза уже в словаре ✅")


# ------------------------------------------------------------------ повторение фраз
async def start_review_flow(chat_id: int, uid: int):
    s = get_session(uid)
    cards = db.get_due_cards(uid, 5)
    if not cards:
        total = db.count_vocab(uid)
        msg = ("🔁 Сейчас повторять нечего — все фразы пока «отдыхают» 🎉" if total
               else "🔁 В словаре пока нет фраз. Пройди ситуацию и нажми «🏁 Завершить и разобрать» — фразы появятся здесь.")
        await bot.send_message(chat_id, msg, reply_markup=main_menu)
        return
    s["mode"] = "review"
    s["review"] = {"queue": cards, "idx": 0, "ok": 0}
    await bot.send_message(chat_id, f"🔁 <b>Повторение</b>: {len(cards)} фраз. Отвечай голосом — так лучше запоминается!")
    await send_review_card(chat_id, uid)


async def send_review_card(chat_id: int, uid: int):
    r = get_session(uid)["review"]
    card = r["queue"][r["idx"]]
    await bot.send_message(
        chat_id,
        f"🃏 Карточка {r['idx'] + 1}/{len(r['queue'])}\n\n"
        f"Как сказать по-английски:\n<b>{esc(card['ru'])}</b>\n\n"
        f"🎙 Ответь голосом (или текстом). Не помнишь — напиши «?», покажу ответ."
    )


async def do_review_answer(chat_id: int, uid: int, text: str = None, audio_path: str = None):
    s = get_session(uid)
    r = s.get("review")
    if not r:
        s["mode"] = "chat"
        return
    card = r["queue"][r["idx"]]
    gave_up = bool(text) and text.strip() in {"?", "не помню", "Не помню"}

    if gave_up:
        correct, feedback = False, "Ничего страшного, посмотри и повтори вслух."
    else:
        if not await check_limit(chat_id, uid):
            return
        user_db = db.touch_user(uid)
        await bot.send_chat_action(chat_id, "typing")
        try:
            res = await ai.check_repeat(card["en"], card["ru"], audio_path=audio_path,
                                        text=text, level=user_db["level"])
            correct = bool(res.get("correct"))
            feedback = as_text(res.get("feedback"))
        except Exception:
            await gemini_failed("проверка повторения")
            await bot.send_message(chat_id, "⏳ Не получилось проверить. Попробуй ответить ещё раз.")
            return

    db.review_card(card["id"], correct)
    if correct:
        r["ok"] += 1
    head = "✅ <b>Верно!</b>" if correct else f"❌ <b>Почти.</b> Правильно: <b>{esc(card['en'])}</b>"
    caption = head + (f"\n{esc(feedback)}" if feedback else "")
    if correct:
        caption += f"\n🇬🇧 {esc(card['en'])}"
    await send_tts(chat_id, card["en"], caption, voice=DEFAULT_VOICE, uid=uid)

    r["idx"] += 1
    if r["idx"] < len(r["queue"]):
        await send_review_card(chat_id, uid)
    else:
        s["mode"], s["review"] = "chat", None
        left = db.count_due(uid)
        more = f"\nЕщё {left} фраз ждут повторения — нажми «{BTN_REVIEW}» снова." if left else ""
        await bot.send_message(
            chat_id,
            f"🎉 Готово! Верно: {r['ok']} из {len(r['queue'])}. "
            f"Неверные фразы вернутся завтра, верные — через несколько дней.{more}",
            reply_markup=main_menu,
        )


@dp.message(F.text == BTN_REVIEW)
async def cmd_review(message: types.Message):
    uid = message.from_user.id
    db.touch_user(uid)
    async with locks[uid]:
        await start_review_flow(message.chat.id, uid)


@dp.callback_query(F.data == "review_start")
async def cb_review_start(cb: types.CallbackQuery):
    await cb.answer()
    uid = cb.from_user.id
    async with locks[uid]:
        await start_review_flow(cb.message.chat.id, uid)


# ------------------------------------------------------------------ словарь и прогресс
async def vocab_flow(chat_id: int, uid: int):
    vocab = db.get_user_vocab(uid)
    if not vocab:
        await bot.send_message(chat_id, "📚 Твой словарь пока пуст. Пройди любую ситуацию и нажми «🏁 Завершить и разобрать»!")
        return
    total, mastered, due = db.count_vocab(uid), db.count_mastered(uid), db.count_due(uid)
    lines = [f"📚 <b>ТВОЙ СЛОВАРНЫЙ ЗАПАС</b> (всего {total}, освоено ✅ {mastered})\n"]
    for idx, (phrase, dt, stage) in enumerate(vocab, 1):
        mark = "✅" if stage >= db.MASTERED_STAGE else "▫️"
        lines.append(f"{idx}. {mark} {esc(phrase)} <i>({esc(dt)})</i>")
    if total > len(vocab):
        lines.append(f"\n…показаны последние {len(vocab)}.")
    if due:
        lines.append(f"\n🔁 На повторение: {due} — нажми «{BTN_REVIEW}»")
    await send_long(chat_id, "\n".join(lines))


@dp.message(F.text == BTN_VOCAB)
async def show_vocabulary(message: types.Message):
    await vocab_flow(message.chat.id, message.from_user.id)


@dp.callback_query(F.data == "m_vocab")
async def cb_m_vocab(cb: types.CallbackQuery):
    await cb.answer()
    await vocab_flow(cb.message.chat.id, cb.from_user.id)


@dp.callback_query(F.data == "m_level")
async def cb_m_level(cb: types.CallbackQuery):
    await cb.answer()
    user_db = db.touch_user(cb.from_user.id)
    await bot.send_message(cb.message.chat.id,
                           f"🎯 ПРОВЕРКА И НАСТРОЙКА УРОВНЯ\n\nСейчас выбран: {esc(user_db['level'])}",
                           reply_markup=level_menu)


def progress_kb(current_goal: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=("✅ " if g == current_goal else "") + f"{g} в неделю",
                             callback_data=f"goal:{g}")
        for g in (3, 5, 7)
    ], [
        InlineKeyboardButton(text="📚 Словарь", callback_data="m_vocab"),
        InlineKeyboardButton(text="⭐ Сценарии", callback_data="m_my"),
        InlineKeyboardButton(text="🎯 Уровень", callback_data="m_level"),
    ]])


def progress_text(uid: int, user_db: dict) -> str:
    w = db.get_week_stats(uid)
    return (
        "📈 <b>ТВОЙ ПРОГРЕСС В VIBETALK</b>\n\n"
        f"📊 Уровень: {esc(user_db['level'])}\n"
        f"🔥 Ударный режим: {user_db['streak']} дн. подряд\n"
        f"🏆 Ситуаций отработано: {user_db['missions']} (цель достигнута: {db.count_achieved(uid)})\n"
        f"📚 Фраз в словаре: {db.count_vocab(uid)}, освоено: {db.count_mastered(uid)}\n"
        f"⚡ Очки беглости: {user_db['score']} XP\n\n"
        f"🎯 <b>Неделя:</b> {progress_bar(w['missions'], w['goal'])} {w['missions']}/{w['goal']} ситуаций\n"
        "Выбери свою недельную цель 👇"
    )


@dp.message(F.text == BTN_PROGRESS)
async def show_progress(message: types.Message):
    uid = message.from_user.id
    user_db = db.touch_user(uid)
    await message.answer(progress_text(uid, user_db), reply_markup=progress_kb(user_db["weekly_goal"]))


@dp.callback_query(F.data.startswith("goal:"))
async def cb_goal(cb: types.CallbackQuery):
    uid = cb.from_user.id
    goal = int(cb.data.split(":", 1)[1])
    if goal not in (3, 5, 7):
        await cb.answer()
        return
    db.set_weekly_goal(uid, goal)
    await cb.answer(f"Цель: {goal} ситуаций в неделю 🎯")
    user_db = db.touch_user(uid)
    try:
        await cb.message.edit_text(progress_text(uid, user_db), reply_markup=progress_kb(goal))
    except Exception:
        pass


# ------------------------------------------------------------------ тест уровня
async def run_level_test(chat_id: int, uid: int, audio_path: str = None, text: str = None):
    await bot.send_chat_action(chat_id, "typing")
    try:
        res = await ai.analyze_level(audio_path=audio_path, text=text)
    except Exception:
        await gemini_failed("тест уровня")
        get_session(uid)["mode"] = "level_test"
        await bot.send_message(chat_id, "⏳ Не получилось определить уровень. Попробуй ещё раз через пару секунд.")
        return
    db.update_user_level(uid, res["level"])
    await bot.send_message(
        chat_id,
        f"✅ Твой уровень: {esc(res['level'])}\n\n{esc(res['comment'])}\n\n"
        f"Теперь выбери «{BTN_SITUATIONS}» или опиши свою ситуацию в «{BTN_PREP}».",
        reply_markup=main_menu,
    )


# ------------------------------------------------------------------ приватность, отзывы, админ
PRIVACY_TEXT = (
    "🔒 <b>Конфиденциальность в VibeTalk</b>\n\n"
    "<b>Что хранится:</b> твой Telegram ID, уровень, прогресс, словарь фраз, сохранённые сценарии, "
    "оценки разбора и отзывы.\n\n"
    "<b>Голос и текст:</b> твои сообщения передаются в Gemini API (Google) по условиям Google для этого сервиса — "
    "так собеседник отвечает, а тренер разбирает диалог. Файлы голосовых я не храню: они удаляются сразу "
    "после обработки. Текущий диалог лежит в памяти бота и стирается после 12 часов без активности "
    "или при перезапуске.\n\n"
    "<b>Озвучка:</b> английский текст ответов отправляется онлайн-сервису синтеза речи.\n\n"
    "<b>Твои права:</b>\n"
    "/my_data — получить свои данные файлом\n"
    "/delete_me — удалить все свои данные\n"
    "/feedback — написать отзыв разработчику\n\n"
    "Не называй в диалогах паспортные данные, пароли и другую чувствительную информацию."
)


@dp.message(Command("privacy"))
async def cmd_privacy(message: types.Message):
    await message.answer(PRIVACY_TEXT)


@dp.message(Command("my_data"))
async def cmd_my_data(message: types.Message):
    data = db.export_user_data(message.from_user.id)
    payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    await bot.send_document(message.chat.id, BufferedInputFile(payload, filename="vibetalk_my_data.json"),
                            caption="📄 Все данные, которые хранятся о тебе.")


@dp.message(Command("delete_me"))
async def cmd_delete_me(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🗑 Да, удалить всё", callback_data="del_yes"),
        InlineKeyboardButton(text="Отмена", callback_data="del_no"),
    ]])
    await message.answer(
        "Удалить все твои данные: прогресс, словарь, сохранённые сценарии и отзывы? Это нельзя отменить.",
        reply_markup=kb,
    )


@dp.callback_query(F.data == "del_yes")
async def cb_delete_yes(cb: types.CallbackQuery):
    uid = cb.from_user.id
    async with locks[uid]:
        db.delete_user_data(uid)
        log.info("User %s deleted all their data via /delete_me", uid)
        sessions.pop(uid, None)
    await cb.answer("Удалено")
    await bot.send_message(cb.message.chat.id,
                           "✅ Все твои данные удалены. Если захочешь вернуться — нажми /start.")


@dp.callback_query(F.data == "del_no")
async def cb_delete_no(cb: types.CallbackQuery):
    await cb.answer("Ничего не удаляю 👌")


@dp.message(Command("reply"))
async def cmd_reply(message: types.Message):
    # Admin only: '/reply USER_ID TEXT' sends the text to that user.
    if not is_admin(message.from_user.id):
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3 or not parts[1].isdigit():
        await message.answer("Использование: /reply НОМЕР ТЕКСТ")
        return
    target = int(parts[1])
    text = parts[2][:1000]
    try:
        await bot.send_message(target, f"💬 Ответ от разработчика:\n{esc(text)}")
    except Exception as e:
        log.warning("Reply to user %s failed: %s", target, e)
        await message.answer("Не получилось отправить: возможно, пользователь заблокировал бота.")
        return
    log.info("Admin %s replied to user %s", message.from_user.id, target)
    await message.answer("Отправлено ✅")


@dp.message(Command("feedback"))
async def cmd_feedback(message: types.Message):
    get_session(message.from_user.id)["mode"] = "feedback"
    await message.answer("💬 Напиши, что понравилось, что не работает или какой ситуации не хватает. "
                         "Это читает сам разработчик.")


@dp.callback_query(F.data.startswith("fb:"))
async def cb_rating(cb: types.CallbackQuery):
    try:
        _, kind, mission_id = cb.data.split(":")
        mission_id = int(mission_id)
    except ValueError:
        await cb.answer()
        return
    if kind not in ("up", "down"):
        await cb.answer()
        return
    db.add_feedback(cb.from_user.id, kind, mission_id)
    if kind == "down":
        await cb.answer("Спасибо! Напиши /feedback и расскажи, что было неточно — разбор станет лучше.",
                        show_alert=True)
    else:
        await cb.answer("Спасибо за оценку! 🙏")


@dp.message(Command("stats"))
async def cmd_stats(message: types.Message):
    if not is_admin(message.from_user.id):
        return
    st = db.get_stats()
    rated = st["thumbs_up"] + st["thumbs_down"]
    share = f"{st['thumbs_up'] * 100 // rated}% 👍" if rated else "оценок пока нет"
    await message.answer(
        "📊 <b>VibeTalk: статистика</b>\n\n"
        f"👥 Пользователей: {st['users']} (активны за 24 ч: {st['active_24h']})\n"
        f"💬 Реплик сегодня: {st['turns_today']} из {GLOBAL_DAILY_LIMIT} "
        f"(≈ ${st['turns_today'] * EST_COST_PER_TURN_USD:.2f})\n"
        f"🎯 Разобрано ситуаций: {st['missions']}, цель достигнута: {st['achieved']}, "
        f"средний балл: {st['avg_score']}\n"
        f"👍👎 Оценки разбора: {st['thumbs_up']}/{st['thumbs_down']} ({share})\n"
        f"💬 Текстовых отзывов: {st['text_feedback']}\n"
        f"📚 Фраз в словарях: {st['vocab']}\n"
        f"🔈 Озвучка с запуска: основная {tts_stats['edge']}, запасная {tts_stats['gtts']}, "
        f"сбоев {tts_stats['fail']}"
    )


@dp.message(Command("last"))
async def cmd_last(message: types.Message):
    if not is_admin(message.from_user.id):
        return
    rows = db.get_last_missions(5)
    if not rows:
        await message.answer("Разборов пока нет.")
        return
    lines = ["🔎 <b>Последние разборы</b> (проверь, честно ли оценивает Gemini):\n"]
    for r in rows:
        thumb = {"up": "👍", "down": "👎"}.get(r["thumb"], "—")
        lines.append(
            f"#{r['id']} · user {r['user_id']} · {esc(r['title'])}\n"
            f"{'✅' if r['achieved'] else '⚠️'} балл {r['score']} · оценка: {thumb}\n"
            f"<i>{esc(r['summary'][:200])}</i>\n"
        )
    await send_long(message.chat.id, "\n".join(lines))


async def on_error(event):
    exc = event.exception
    log.error("Необработанная ошибка: %r", exc, exc_info=exc)
    await alert("unhandled", f"🚨 Необработанная ошибка: {esc(type(exc).__name__)}: {esc(str(exc)[:200])}")
    return True


dp.errors.register(on_error)


# ------------------------------------------------------------------ общие обработчики текста и голоса
NO_SCENARIO_MSG = (
    f"Не знаешь, с чего начать? Нажми «{BTN_DAILY}» — я сам выберу занятие 👇\n"
    f"Или опиши свою ситуацию в «{BTN_PREP}», или нажми «{BTN_QUICK}», если нужна фраза прямо сейчас."
)


@dp.message(F.voice)
async def handle_voice(message: types.Message):
    uid, chat_id = message.from_user.id, message.chat.id
    db.touch_user(uid)
    if message.voice.duration and message.voice.duration > MAX_VOICE_SEC:
        await message.answer(f"🎙 Слишком длинное сообщение. Запиши голосовое покороче (до {MAX_VOICE_SEC} сек).")
        return
    async with locks[uid]:
        s = get_session(uid)
        mode = s["mode"]
        if mode == "feedback":
            await message.answer("Напиши отзыв текстом, пожалуйста 🙏")
            return
        if mode == "chat" and not s["scenario"]:
            await message.answer(NO_SCENARIO_MSG, reply_markup=main_menu)
            return
        async with voice_file(message) as path:
            if mode == "level_test":
                s["mode"] = "chat"
                await run_level_test(chat_id, uid, audio_path=path)
            elif mode == "prep":
                await do_prep(chat_id, uid, audio_path=path)
            elif mode == "quick":
                await do_quick(chat_id, uid, audio_path=path)
            elif mode == "review":
                await do_review_answer(chat_id, uid, audio_path=path)
            else:
                await roleplay_turn(chat_id, uid, audio_path=path)


@dp.message(F.text)
async def handle_text(message: types.Message):
    uid, chat_id = message.from_user.id, message.chat.id
    db.touch_user(uid)
    text = (message.text or "").strip()
    if len(text) > MAX_TEXT_LEN:
        await message.answer(f"Сообщение слишком длинное (максимум {MAX_TEXT_LEN} символов). Сократи, пожалуйста.")
        return
    async with locks[uid]:
        s = get_session(uid)
        mode = s["mode"]
        if mode == "level_test":
            s["mode"] = "chat"
            await run_level_test(chat_id, uid, text=text)
        elif mode == "prep":
            await do_prep(chat_id, uid, text=text)
        elif mode == "quick":
            await do_quick(chat_id, uid, text=text)
        elif mode == "review":
            await do_review_answer(chat_id, uid, text=text)
        elif mode == "feedback":
            s["mode"] = "chat"
            db.add_feedback(uid, "text", text=text[:500])
            await alert(f"fb{uid}", f"💬 Отзыв от {uid}:\n{esc(text[:500])}\n\n/reply {uid}", cooldown=0)
            await message.answer("Спасибо! Передал разработчику 🙏", reply_markup=main_menu)
        elif s["scenario"]:
            await roleplay_turn(chat_id, uid, text=text)
        else:
            await message.answer(NO_SCENARIO_MSG, reply_markup=main_menu)


# ------------------------------------------------------------------ фоновые задачи
ALIVE_FILE = os.path.join(LOG_DIR, ".alive")


async def liveness_worker():
    """Раз в 30 секунд обновляет файл-«пульс». По нему Docker HEALTHCHECK понимает, что бот жив."""
    while True:
        try:
            with open(ALIVE_FILE, "w") as f:
                f.write(str(time.time()))
        except OSError:
            log.warning("Не удалось записать файл liveness")
        await asyncio.sleep(30)


def _ping(url: str):
    urllib.request.urlopen(url, timeout=10).read()


async def heartbeat_worker():
    """Раз в 5 минут «пингует» сервис мониторинга. Если пинги пропали — вам придёт письмо/уведомление."""
    if not HEALTHCHECK_URL:
        return
    while True:
        try:
            await asyncio.to_thread(_ping, HEALTHCHECK_URL)
        except Exception:
            log.warning("Не удалось отправить heartbeat")
        await asyncio.sleep(300)


# ------------------------------------------------------------------ запуск
async def main():
    db.init_db()
    try:
        await bot.set_my_commands([
            BotCommand(command="start", description="Главное меню"),
            BotCommand(command="privacy", description="Конфиденциальность"),
            BotCommand(command="my_data", description="Скачать мои данные"),
            BotCommand(command="delete_me", description="Удалить мои данные"),
            BotCommand(command="feedback", description="Написать отзыв"),
        ])
    except Exception:
        log.warning("Не удалось задать список команд")
    tasks = [asyncio.create_task(w()) for w in (reminder_worker, heartbeat_worker, liveness_worker)]
    log.info("VibeTalk запущен (модель: %s, лимит: %s реплик/день на человека, %s в сутки всего)",
             ai.MODEL, DAILY_LIMIT, GLOBAL_DAILY_LIMIT)
    await alert("start", f"✅ VibeTalk запущен (модель {ai.MODEL}).", cooldown=0)
    try:
        await dp.start_polling(bot)
    finally:
        for t in tasks:
            t.cancel()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
