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
from kids.daily import phrase_of_the_day
from kids.helpers import (caption, format_report, format_skills, is_russian, phrase_match, safe, same_word,
                          speakable, split_reply)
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
MIN_GOAL_TURNS = 3  # задание не может закончиться раньше, чем ребёнок ответил хотя бы 3 раза
ALIVE_FILE = os.path.join(LOG_DIR, ".alive")

dp = Dispatcher()
bot: Bot | None = None

# Состояние живёт в памяти: после перезапуска ребёнок просто выбирает игру заново.
STATE: dict[int, dict] = {}
_global = {"day": None, "count": 0}

WELCOME = (
    "Привет! 👋 Я <b>мисс Лили</b>, твоя учительница английского 👩‍🏫\n\n"
    "Мы будем слушать, играть и говорить по-английски, каждый день понемногу. "
    "Отвечай мне голосом 🎤. Если не знаешь, как сказать, скажи по-русски, "
    "и я подскажу, как это будет по-английски!\n\n"
    "👨‍👩‍👧 <b>Родителям:</b> бот не спрашивает фамилию, адрес, школу и телефон и не хранит переписку. "
    "В играх про знакомство можно назвать любое, даже придуманное имя. "
    "Хранится только возрастная группа и прогресс (звёзды, слова). Всё удаляется командой /delete_me. "
    "Малышам 4–6 лет лучше заниматься вместе со взрослым.\n\n"
    "Сколько лет ученику?"
)
PRIVACY = (
    "🔒 <b>Что хранит бот</b>\n"
    "• Номер Telegram, возрастную группу, звёзды, дни подряд, изученные слова.\n"
    "• Не хранит текст переписки, голосовые, фото. Не спрашивает фамилию, адрес, школу, телефон.\n"
    "• В играх про знакомство имя можно назвать придуманное.\n"
    "• Реплики ребёнка отправляются в ИИ (Google Gemini), чтобы получить ответ.\n"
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
    kb.button(text="🌟 Занятие дня (5 минут)", callback_data="menu:daily")
    for s in list_scenarios(age_key):
        kb.button(text=s["title"], callback_data=f"sc:{s['id']}")
    kb.button(text="📚 Повторить слова", callback_data="menu:words")
    kb.button(text="🏅 Я умею", callback_data="menu:skills")
    kb.button(text="⭐ Мои звёзды", callback_data="menu:stars")
    kb.button(text="👪 Отчёт родителю", callback_data="menu:report")
    games = len(list_scenarios(age_key))
    kb.adjust(1, *([2] * (games // 2) + ([1] if games % 2 else [])), 1, 1, 1, 1)
    return kb.as_markup()


def lesson_keyboard() -> InlineKeyboardMarkup:
    """Кнопки под сообщением мисс Лили."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💡 Что сказать?", callback_data="tool:hint")],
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


@dp.message(Command("today"))
async def cmd_today(message: types.Message):
    await start_daily(message, message.from_user.id)


@dp.message(Command("skills"))
async def cmd_skills(message: types.Message):
    kid = storage.get_kid(message.from_user.id)
    if not kid or not kid["age_group"]:
        return await cmd_start(message)
    await message.answer(skills_text(message.from_user.id, kid["age_group"]),
                         reply_markup=games_keyboard(kid["age_group"]))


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
    slow = is_slow(kid["age_group"])
    last = st["last"]["en"]
    if q.data == "tool:hear":  # кнопка из старых сообщений
        return await send_voice(q.message, last, slow=slow)
    if "hint" not in st:
        if not global_turn_ok():
            return await q.message.answer("Я сегодня очень устала 😴 Приходи завтра!")
        try:
            st["hint"] = await ai.explain(last, get_group(kid["age_group"]).title)
        except Exception:
            log.warning("Подсказка не удалась", exc_info=True)
            return await q.message.answer("Не получилось, попробуй ещё раз 🙏")
    say = [(safety.check_bot_reply(x["en"]), x["ru"]) for x in st["hint"]["say"]]
    if not say:
        return await q.message.answer("Подсказки пока нет 🙈 Скажи по-русски, что хочешь сказать, я помогу!")
    text = "💡 <b>Можно ответить так</b> (повтори голосом 🎤):\n\n" + "\n\n".join(
        f"🇬🇧 {safe(en)}\n🇷🇺 {safe(ru)}" for en, ru in say)
    await send_voice(q.message, ". ".join(en for en, _ in say), caption=text, slow=True)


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
        STATE[uid] = {"mode": "lesson", "scenario_id": scenario["id"],
                      "last": {"en": scenario["opening"], "ru": scenario["opening_ru"]},
                      "history": [{"role": "assistant", "content": scenario["opening"]}]}
        await q.message.edit_text(f"{scenario['title']}\n\nНачинаем! 🎉 Отвечай голосом 🎤. "
                                  "Можно и по-русски: скажи, что хочешь сказать, я подскажу, как это по-английски.")
        await send_voice(q.message, scenario["opening"], caption=caption(scenario["opening"], scenario["opening_ru"]),
                         slow=is_slow(age_key), markup=lesson_keyboard())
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
    elif value == "daily":
        await start_daily(q.message, uid)
    elif value == "skills":
        await q.message.edit_text(skills_text(uid, age_key), reply_markup=games_keyboard(age_key))


# ---------------------------------------------------------------- повторение слов

def skills_text(uid: int, age_key: str) -> str:
    done = set(storage.completed_scenarios(uid))
    can_dos = [sc["can_do"] for sc in list_scenarios(age_key) if sc["id"] in done and sc.get("can_do")]
    total, learned = storage.word_counts(uid)
    return format_skills(can_dos, total, learned)


async def start_review(message: types.Message, uid: int, after: str | None = None):
    """Повторение слов. after='phrase': это разминка «Занятия дня», потом идёт фраза дня."""
    kid = storage.get_kid(uid)
    if not kid or not kid["age_group"]:
        return await message.answer("Сначала выбери возраст 👇", reply_markup=age_keyboard())
    words = storage.due_words(uid, 3 if after else 5, today())
    if not words:
        if after == "phrase":
            return await start_phrase(message, uid)
        return await message.answer("Сегодня повторять нечего 🎉 Сыграй в игру и появятся новые слова!",
                                    reply_markup=games_keyboard(kid["age_group"]))
    STATE[uid] = {"mode": "review", "queue": [w["word"] for w in words], "right": 0, "after": after,
                  "tr": {w["word"]: w["translation"] or "" for w in words}, "age": kid["age_group"]}
    await ask_next_word(message, uid)


async def ask_next_word(message: types.Message, uid: int):
    st = STATE[uid]
    word = st["queue"][0]
    ru = st["tr"].get(word, "")
    text = f"🔁 Повтори за мной (голосом 🎤):\n\n{caption(word, ru)}"
    await send_voice(message, word, caption=text, slow=True, markup=stop_keyboard())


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
    if st.get("after") == "phrase":
        await message.answer(f"Слова повторили! +{st['right'] * 2} ⭐")
        return await start_phrase(message, uid)
    STATE.pop(uid, None)
    await message.answer(f"🏁 Готово! Верно: {st['right']}. +{st['right'] * 2} ⭐",
                         reply_markup=games_keyboard(kid["age_group"]))


# ---------------------------------------------------------------- занятие дня

async def start_daily(message: types.Message, uid: int):
    """5 минут: разминка из старых слов, потом фраза дня, потом можно выбрать игру."""
    kid = storage.get_kid(uid)
    if not kid or not kid["age_group"]:
        return await message.answer("Сначала выбери возраст 👇", reply_markup=age_keyboard())
    await message.answer("🌟 <b>Занятие дня</b>: слова, фраза и игра, всего 5 минут!")
    await start_review(message, uid, after="phrase")


async def start_phrase(message: types.Message, uid: int):
    kid = storage.get_kid(uid)
    age_key = kid["age_group"]
    en, ru = phrase_of_the_day(age_key, today())
    STATE[uid] = {"mode": "phrase", "phrase": (en, ru), "tries": 0}
    await send_voice(message, en, caption=f"🌟 <b>Фраза дня</b>. Повтори голосом 🎤\n\n{caption(en, ru)}",
                     slow=is_slow(age_key), markup=stop_keyboard())


async def phrase_answer(message: types.Message, uid: int, heard: str):
    st = STATE[uid]
    en, ru = st["phrase"]
    kid = storage.get_kid(uid)
    age_key = kid["age_group"]
    if phrase_match(en, heard):
        bonus = 3 if storage.claim_daily(uid, today()) else 0
        if bonus:
            storage.add_stars(uid, bonus, today())
        STATE.pop(uid, None)
        await message.answer("✅ Отлично, у тебя получилось!" + (f" +{bonus} ⭐" if bonus else ""))
        return await message.answer("Занятие дня готово 🎉 Теперь можно выбрать игру 👇",
                                    reply_markup=games_keyboard(age_key))
    st["tries"] += 1
    if st["tries"] >= 2:
        STATE.pop(uid, None)
        return await message.answer(f"Ничего, повторим завтра! Правильно так: <b>{safe(en)}</b> 🙂\n"
                                    "Выбери игру 👇", reply_markup=games_keyboard(age_key))
    await send_voice(message, en, caption=f"Почти! Послушай ещё раз и повтори 🎤\n\n{caption(en, ru)}",
                     slow=True, markup=stop_keyboard())


# ---------------------------------------------------------------- диалог

def is_slow(age_key: str | None) -> bool:
    """Малышам и младшим школьникам говорим медленнее."""
    return age_key in ("4_6", "7_9")


async def send_voice(message: types.Message, text: str, caption: str = "", slow: bool = True,
                     markup: InlineKeyboardMarkup | None = None):
    """Голосовое с подписью. Если озвучка не вышла, шлём подпись обычным текстом (кнопки сохраняются)."""
    clean = speakable(text)
    path = os.path.join(tempfile.gettempdir(), f"kids_{message.chat.id}_{int(time.time() * 1000)}.mp3")
    try:
        if not clean:
            raise ValueError("нечего озвучивать")
        await ai.speak(clean, path, slow=slow)
        if len(caption) > 1000:  # лимит Telegram на подпись
            await message.answer_voice(FSInputFile(path))
            await message.answer(caption, reply_markup=markup)
        else:
            await message.answer_voice(FSInputFile(path), caption=caption or None, reply_markup=markup)
    except Exception:
        log.warning("Озвучка не удалась", exc_info=True)
        if caption:
            await message.answer(caption, reply_markup=markup)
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
        return await message.answer("🙉 Не расслышала. Попробуй ещё раз!")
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
    if st["mode"] == "phrase":
        return await phrase_answer(message, uid, text)

    age_key = kid["age_group"]
    if not storage.use_turn(uid, DAILY_LIMIT, today()):
        STATE.pop(uid, None)
        return await message.answer("На сегодня хватит! 🌙 Ты молодец. Приходи завтра, я буду ждать 👩‍🏫")
    if not global_turn_ok():
        return await message.answer("Я сегодня очень устала 😴 Приходи завтра!")

    scenario = get_scenario(age_key, st["scenario_id"])
    group = get_group(age_key)

    if is_russian(text):  # ребёнок говорит по-русски: подсказываем, как это сказать по-английски
        try:
            en = safety.check_bot_reply(await ai.say_in_english(text[:300], st["last"]["en"], group.title))
        except Exception:
            log.exception("Ошибка ИИ (перевод фразы ребёнка)")
            return await message.answer("👩‍🏫 Ой, я задумалась… Скажи ещё раз!")
        if not en:
            return await message.answer("Давай попробуем по-другому 🙂 Нажми «💡 Что сказать?»")
        cap = f"🇷🇺 Ты хочешь сказать: «{safe(text[:200])}»\n\n🇬🇧 Скажи так: <b>{safe(en)}</b>\n\nПовтори голосом 🎤"
        return await send_voice(message, en, caption=cap, slow=True, markup=lesson_keyboard())

    history = st["history"]
    history.append({"role": "user", "content": text[:500]})
    del history[:-MAX_HISTORY]

    await bot.send_chat_action(message.chat.id, "typing")
    try:
        raw = await ai.ask_ai(build_system_prompt(age_key, scenario), history)
    except Exception:
        log.exception("Ошибка ИИ")
        return await message.answer("👩‍🏫 Ой, я задумалась… Скажи ещё раз!")

    user_turns = sum(1 for m in history if m["role"] == "user")
    goal_done = "[GOAL_DONE]" in raw and user_turns >= MIN_GOAL_TURNS  # слишком ранний «конец» не засчитываем
    en, ru, tip = split_reply(raw)
    safe_en = safety.check_bot_reply(en)
    if safe_en != en:  # фильтр сработал: перевод к подменённой фразе не годится
        en, ru, tip = safe_en, "", ""
    if ru and safety.check_bot_reply(ru) != ru:
        ru = ""
    if tip and safety.check_bot_reply(tip) != tip:
        tip = ""
    history.append({"role": "assistant", "content": en})
    st["last"] = {"en": en, "ru": ru}
    st.pop("hint", None)

    stars = storage.add_stars(uid, group.stars_per_answer, today())
    await send_voice(message, en, caption=f"{caption(en, ru, tip)}\n\n⭐ {stars}", slow=is_slow(age_key),
                     markup=lesson_keyboard())
    if goal_done:
        await finish(message, uid, age_key, completed=True)


async def finish(message: types.Message, uid: int, age_key: str, completed: bool):
    st = STATE.pop(uid, None) or {}
    scenario = get_scenario(age_key, st.get("scenario_id", "")) if st.get("mode") == "lesson" else None
    if scenario:
        storage.log_session(uid, scenario["id"], completed, today())
        if completed:
            try:
                tr = await ai.translate_words(scenario["words"])
            except Exception:
                log.warning("Перевод слов не удался", exc_info=True)
                tr = {}
            storage.add_words(uid, [(w, tr.get(w.lower())) for w in scenario["words"]], today())
            storage.add_stars(uid, 5, today())
            words = "\n".join(f"• {safe(w)}" + (f" — {safe(tr[w.lower()])}" if w.lower() in tr else "")
                              for w in scenario["words"])
            await message.answer(f"🏆 Ура! Задание выполнено! +5 ⭐\n\n📚 Новые слова:\n{words}")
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
