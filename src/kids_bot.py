"""VibeTalk Kids: точка входа детского бота (aiogram 3).

Запуск: python kids_bot.py
Нужные переменные: KIDS_TELEGRAM_TOKEN, GEMINI_API_KEY, KIDS_DATABASE_URL (или DATABASE_URL).
"""

import asyncio
import logging
import os
import tempfile
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from kids import ai, safety, storage
from kids.age_groups import AGE_GROUPS, get_group
from kids.helpers import format_report, safe, same_word, speakable
from kids.prompts import build_system_prompt
from kids.scenarios import get_scenario, list_scenarios

LOG_DIR = os.getenv("LOG_DIR", "logs")
os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("vibetalk.kids")

TOKEN = os.getenv("KIDS_TELEGRAM_TOKEN", "")
TZ = ZoneInfo(os.getenv("REMINDER_TZ", "Europe/Minsk"))
DAILY_LIMIT = int(os.getenv("KIDS_DAILY_LIMIT", "40"))            # реплик в день на ребёнка
GLOBAL_DAILY_LIMIT = int(os.getenv("KIDS_GLOBAL_DAILY_LIMIT", "500"))  # реплик в сутки на всех
MAX_HISTORY = 12
ALIVE_FILE = os.path.join(LOG_DIR, ".alive")

dp = Dispatcher()
bot: Bot | None = None

# Состояние живёт в памяти: после перезапуска ребёнок просто выбирает игру заново.
STATE: dict[int, dict] = {}
_global = {"day": None, "count": 0}

WELCOME = (
    "Привет! 👋 Это <b>VibeTalk Kids</b>: здесь дети учат английский, играя и болтая с роботом Вибби 🤖\n\n"
    "👨‍👩‍👧 <b>Родителям:</b> бот не спрашивает и не хранит имя, фамилию, школу и адрес. "
    "Хранится только возрастная группа и прогресс. Всё можно удалить командой /delete_me. "
    "Малышам 4–6 лет лучше заниматься вместе со взрослым.\n\n"
    "Сколько лет ученику?"
)
PRIVACY = (
    "🔒 <b>Что хранит бот</b>\n"
    "• Номер Telegram, возрастную группу, звёзды, дни подряд, изученные слова.\n"
    "• Не хранит имя, фамилию, школу, адрес, фото и текст переписки.\n"
    "• Реплики ребёнка отправляются в ИИ (Google Gemini), чтобы робот мог ответить.\n"
    "• Удалить всё: /delete_me"
)


def today() -> date:
    return datetime.now(TZ).date()


def global_turn_ok() -> bool:
    d = today()
    if _global["day"] != d:
        _global["day"], _global["count"] = d, 0
    if _global["count"] >= GLOBAL_DAILY_LIMIT:
        return False
    _global["count"] += 1
    return True


# ---------------------------------------------------------------- клавиатуры

def age_keyboard() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for g in AGE_GROUPS.values():
        kb.button(text=g.title, callback_data=f"age:{g.key}")
    kb.adjust(2)
    return kb.as_markup()


def games_keyboard(age_key: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for s in list_scenarios(age_key):
        kb.button(text=s["title"], callback_data=f"sc:{s['id']}")
    kb.button(text="📚 Повторить слова", callback_data="menu:words")
    kb.button(text="⭐ Мои звёзды", callback_data="menu:stars")
    kb.button(text="👪 Отчёт родителю", callback_data="menu:report")
    kb.adjust(1)
    return kb.as_markup()


def lesson_keyboard() -> InlineKeyboardMarkup:
    """Кнопки под сообщением робота: послушать, перевод и подсказка, закончить."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔊 Послушать", callback_data="tool:hear"),
         InlineKeyboardButton(text="💡 Перевод и подсказка", callback_data="tool:hint")],
        [InlineKeyboardButton(text="🏁 Закончить", callback_data="menu:stop")],
    ])


def stop_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🏁 Закончить", callback_data="menu:stop")]])


# ---------------------------------------------------------------- команды

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    STATE.pop(message.from_user.id, None)
    await message.answer(WELCOME, reply_markup=age_keyboard())


@dp.message(Command("menu"))
async def cmd_menu(message: types.Message):
    kid = storage.get_kid(message.from_user.id)
    if not kid or not kid["age_group"]:
        return await cmd_start(message)
    STATE.pop(message.from_user.id, None)
    await message.answer("Выбери игру 👇", reply_markup=games_keyboard(kid["age_group"]))


@dp.message(Command("age"))
async def cmd_age(message: types.Message):
    await message.answer("Сколько лет ученику?", reply_markup=age_keyboard())


@dp.message(Command("privacy"))
async def cmd_privacy(message: types.Message):
    await message.answer(PRIVACY)


@dp.message(Command("report"))
async def cmd_report(message: types.Message):
    kid = storage.get_kid(message.from_user.id)
    if not kid:
        return await cmd_start(message)
    await message.answer(format_report(storage.weekly_report(message.from_user.id, today())))


@dp.message(Command("words"))
async def cmd_words(message: types.Message):
    await start_review(message, message.from_user.id)


@dp.message(Command("delete_me"))
async def cmd_delete_me(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Да, удалить всё", callback_data="del:yes"),
        InlineKeyboardButton(text="Нет", callback_data="del:no"),
    ]])
    await message.answer("Удалить все данные ученика (возраст, звёзды, слова)? Это нельзя отменить.", reply_markup=kb)


# ---------------------------------------------------------------- кнопки

@dp.callback_query(F.data.startswith("age:"))
async def on_age(q: types.CallbackQuery):
    key = q.data.split(":", 1)[1]
    if key not in AGE_GROUPS:
        return await q.answer()
    storage.set_age_group(q.from_user.id, key)
    await q.message.edit_text(f"Отлично! Группа: {get_group(key).title}\n\nВыбери игру 👇",
                              reply_markup=games_keyboard(key))
    await q.answer()


@dp.callback_query(F.data.in_({"tool:hear", "tool:hint"}))
async def on_tool(q: types.CallbackQuery):
    uid = q.from_user.id
    st = STATE.get(uid)
    kid = storage.get_kid(uid)
    if not st or not st.get("last") or not kid:
        return await q.answer("Выбери игру в /menu 🙂", show_alert=True)
    await q.answer()
    last = st["last"]
    if q.data == "tool:hear":
        return await send_voice(q.message, last)
    if "hint" not in st:
        if not global_turn_ok():
            return await q.message.answer("Я сегодня очень устал 😴 Приходи завтра!")
        try:
            data = await ai.explain(last, get_group(kid["age_group"]).title)
        except Exception:
            log.warning("Подсказка не удалась", exc_info=True)
            return await q.message.answer("Не получилось, попробуй ещё раз 🙏")
        st["hint"] = data
    data = st["hint"]
    lines = [f"🇷🇺 {safe(data['ru'])}"] if data["ru"] else []
    say = [safety.check_bot_reply(x) for x in data["say"]]
    if say:
        lines.append("\n💬 Можно ответить:\n" + "\n".join(f"• {safe(x)}" for x in say))
    await q.message.answer("\n".join(lines) or "Подсказки пока нет 🙈")


@dp.callback_query(F.data.startswith("del:"))
async def on_delete(q: types.CallbackQuery):
    if q.data == "del:yes":
        storage.delete_kid(q.from_user.id)
        STATE.pop(q.from_user.id, None)
        await q.message.edit_text("Готово: все данные удалены. Если захочешь вернуться, нажми /start 👋")
    else:
        await q.message.edit_text("Хорошо, ничего не удалено 🙂")
    await q.answer()


@dp.callback_query(F.data.startswith(("sc:", "menu:")))
async def on_menu(q: types.CallbackQuery):
    uid = q.from_user.id
    kid = storage.get_kid(uid)
    await q.answer()
    if not kid or not kid["age_group"]:
        return await q.message.edit_text("Сначала выбери возраст 👇", reply_markup=age_keyboard())
    age_key = kid["age_group"]
    kind, _, value = q.data.partition(":")

    if kind == "sc":
        scenario = get_scenario(age_key, value)
        if not scenario:
            return
        STATE[uid] = {"mode": "lesson", "scenario_id": scenario["id"], "last": scenario["opening"],
                      "history": [{"role": "assistant", "content": scenario["opening"]}]}
        hint = "\n\n🎤 Можно ответить голосом!" if get_group(age_key).voice_first else ""
        await q.message.edit_text(f"{scenario['title']}\n\n🤖 {safe(scenario['opening'])}{hint}",
                                  reply_markup=lesson_keyboard())
    elif value == "stop":
        await finish(q.message, uid, age_key, completed=False)
    elif value == "stars":
        await q.message.edit_text(f"⭐ Звёзд: {kid['stars']}\n🔥 Дней подряд: {kid['streak']}",
                                  reply_markup=games_keyboard(age_key))
    elif value == "report":
        await q.message.edit_text(format_report(storage.weekly_report(uid, today())),
                                  reply_markup=games_keyboard(age_key))
    elif value == "words":
        await start_review(q.message, uid)


# ---------------------------------------------------------------- повторение слов

async def start_review(message: types.Message, uid: int):
    kid = storage.get_kid(uid)
    if not kid or not kid["age_group"]:
        return await message.answer("Сначала выбери возраст 👇", reply_markup=age_keyboard())
    words = storage.due_words(uid, 5, today())
    if not words:
        return await message.answer("Сегодня повторять нечего 🎉 Сыграй в игру и появятся новые слова!",
                                    reply_markup=games_keyboard(kid["age_group"]))
    STATE[uid] = {"mode": "review", "queue": [w["word"] for w in words], "right": 0}
    await ask_next_word(message, uid)


async def ask_next_word(message: types.Message, uid: int):
    st = STATE[uid]
    word = st["queue"][0]
    await message.answer(f"Повтори за мной: <b>{safe(word)}</b> 🔊\nСкажи голосом или напиши.",
                         reply_markup=stop_keyboard())
    await send_voice(message, word)


async def review_answer(message: types.Message, uid: int, heard: str):
    st = STATE[uid]
    word = st["queue"].pop(0)
    ok = same_word(word, heard)
    storage.review_word(uid, word, ok, today())
    if ok:
        st["right"] += 1
        await message.answer("✅ Отлично!")
    else:
        await message.answer(f"Почти! Правильно: <b>{safe(word)}</b>. Повторим ещё 😉")
    if st["queue"]:
        return await ask_next_word(message, uid)
    kid = storage.get_kid(uid)
    if st["right"]:
        storage.add_stars(uid, st["right"] * 2, today())
    STATE.pop(uid, None)
    await message.answer(f"🏁 Готово! Верно: {st['right']}. +{st['right'] * 2} ⭐",
                         reply_markup=games_keyboard(kid["age_group"]))


# ---------------------------------------------------------------- диалог

async def send_voice(message: types.Message, text: str):
    """Озвучка английской фразы. Если не вышло, просто продолжаем без неё."""
    clean = speakable(text)
    if not clean:
        return
    path = os.path.join(tempfile.gettempdir(), f"kids_{message.chat.id}_{int(time.time())}.mp3")
    try:
        await ai.speak(clean, path)
        await message.answer_voice(FSInputFile(path))
    except Exception:
        log.warning("Озвучка не удалась", exc_info=True)
    finally:
        if os.path.exists(path):
            os.remove(path)


@dp.message(F.voice)
async def on_voice(message: types.Message):
    path = os.path.join(tempfile.gettempdir(), f"kidsin_{message.chat.id}_{message.message_id}.ogg")
    try:
        await bot.download(message.voice, destination=path)
        text = await ai.transcribe(path)
    except Exception:
        log.warning("Не удалось распознать голос", exc_info=True)
        text = ""
    finally:
        if os.path.exists(path):
            os.remove(path)
    if not text:
        return await message.answer("🙉 Не расслышал. Попробуй ещё раз или напиши текстом!")
    await message.answer(f"🎤 Ты сказал(а): <i>{safe(text)}</i>")
    await handle_input(message, text)


@dp.message(F.text & ~F.text.startswith("/"))
async def on_text(message: types.Message):
    await handle_input(message, message.text)


async def handle_input(message: types.Message, text: str):
    uid = message.from_user.id
    kid = storage.get_kid(uid)
    st = STATE.get(uid)
    if not kid or not kid["age_group"] or not st:
        return await cmd_menu(message)

    verdict = safety.check_child_message(text)
    if verdict.kind == "adult":
        log.warning("Ребёнок %s, возможно, нуждается во взрослом (текст не логируем)", uid)
        STATE.pop(uid, None)
        return await message.answer(verdict.reply)
    if verdict.kind == "personal":
        return await message.answer(verdict.reply, reply_markup=stop_keyboard())
    if verdict.kind == "concern":
        await message.answer(verdict.reply)

    if st["mode"] == "review":
        return await review_answer(message, uid, text)

    age_key = kid["age_group"]
    if not storage.use_turn(uid, DAILY_LIMIT, today()):
        STATE.pop(uid, None)
        return await message.answer("На сегодня хватит! 🌙 Ты молодец. Приходи завтра, я буду ждать 🤖")
    if not global_turn_ok():
        return await message.answer("Я сегодня очень устал 😴 Приходи завтра!")

    scenario = get_scenario(age_key, st["scenario_id"])
    history = st["history"]
    history.append({"role": "user", "content": text[:500]})
    del history[:-MAX_HISTORY]

    await bot.send_chat_action(message.chat.id, "typing")
    try:
        reply = await ai.ask_ai(build_system_prompt(age_key, scenario), history)
    except Exception:
        log.exception("Ошибка ИИ")
        return await message.answer("🤖 Ой, я задумался… Напиши ещё раз!")

    goal_done = "[GOAL_DONE]" in reply
    reply = safety.check_bot_reply(reply.replace("[GOAL_DONE]", "").strip())
    history.append({"role": "assistant", "content": reply})
    st["last"] = reply
    st.pop("hint", None)

    group = get_group(age_key)
    stars = storage.add_stars(uid, group.stars_per_answer, today())
    await message.answer(f"🤖 {safe(reply)}\n\n⭐ {stars}", reply_markup=lesson_keyboard())
    if group.voice_first:
        await send_voice(message, reply)
    if goal_done:
        await finish(message, uid, age_key, completed=True)


async def finish(message: types.Message, uid: int, age_key: str, completed: bool):
    st = STATE.pop(uid, None) or {}
    scenario = get_scenario(age_key, st.get("scenario_id", "")) if st.get("mode") == "lesson" else None
    if scenario:
        storage.log_session(uid, scenario["id"], completed, today())
        if completed:
            storage.add_words(uid, [(w, None) for w in scenario["words"]], today())
            storage.add_stars(uid, 5, today())
            await message.answer(f"🏆 Ура! Задание выполнено! +5 ⭐\n📚 Новые слова: {', '.join(scenario['words'])}")
    await message.answer("Выбери следующую игру 👇", reply_markup=games_keyboard(age_key))


# ---------------------------------------------------------------- запуск

async def heartbeat_worker():
    """Раз в полминуты отмечаемся: по этому файлу Docker понимает, что бот жив."""
    while True:
        try:
            with open(ALIVE_FILE, "w") as f:
                f.write(str(time.time()))
        except OSError:
            log.warning("Не удалось записать heartbeat")
        await asyncio.sleep(30)


async def main():
    global bot
    if not TOKEN:
        raise SystemExit("Нет KIDS_TELEGRAM_TOKEN")
    storage.init_db()
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    me = await bot.get_me()
    log.info("VibeTalk Kids запущен: @%s (лимит: %s реплик/день на ребёнка, %s всего)",
             me.username, DAILY_LIMIT, GLOBAL_DAILY_LIMIT)
    hb = asyncio.create_task(heartbeat_worker())
    try:
        await dp.start_polling(bot)
    finally:
        hb.cancel()


if __name__ == "__main__":
    asyncio.run(main())
