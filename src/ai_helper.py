import asyncio
import json
import logging
import os
import re
import time

import edge_tts
from dotenv import load_dotenv
from google import genai
from google.genai import types as T

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
# Модель можно поменять в .env, не трогая код: GEMINI_MODEL=...
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
# Скорость озвучки по уровням ("-30%" заметно медленнее, "+0%" обычная скорость).
# Можно поменять в .env: TTS_RATE_BEGINNER, TTS_RATE_INTERMEDIATE, TTS_RATE_ADVANCED
TTS_RATES = {
    "Новичок": os.getenv("TTS_RATE_BEGINNER", "-30%"),
    "Средний": os.getenv("TTS_RATE_INTERMEDIATE", "-15%"),
    "Продвинутый": os.getenv("TTS_RATE_ADVANCED", "-5%"),
}


def rate_for_level(level: str) -> str:
    for key, rate in TTS_RATES.items():
        if key in (level or ""):
            return rate
    return TTS_RATES["Средний"]
# Таймаут одного запроса 60 сек (раньше 120: при обрывах связи ожидание могло тянуться минутами)
client = genai.Client(api_key=GEMINI_API_KEY, http_options=T.HttpOptions(timeout=60_000))
log = logging.getLogger("vibetalk.ai")
# Для итогового разбора можно взять модель умнее (например gemini-3.6-flash) — дороже, но точнее.
EVAL_MODEL = os.getenv("GEMINI_EVAL_MODEL") or MODEL
# Насколько «долго думает» модель при разборе: minimal / low / medium / high ("off" — не задавать).
# Чем ниже, тем быстрее. Для разбора диалога хватает low.
EVAL_THINKING = os.getenv("GEMINI_EVAL_THINKING", "low")
# Сколько последних голосовых ученика отправлять в разбор (старые заменяются пометкой — так быстрее)
EVAL_AUDIO_TURNS = int(os.getenv("EVAL_AUDIO_TURNS", "4"))

DEFAULT_VOICE = "en-US-AriaNeural"
LEVELS = ["Новичок (A1–A2)", "Средний (B1–B2)", "Продвинутый (C1)"]


# ------------------------------------------------------------------ голоса

def voice_for(male: bool, british: bool) -> str:
    if male and british:
        return "en-GB-RyanNeural"
    if male:
        return "en-US-GuyNeural"
    if british:
        return "en-GB-SoniaNeural"
    return DEFAULT_VOICE


def pick_voice(role_hint: str) -> str:
    """Запасной вариант, если у сценария нет явного поля voice."""
    text = (role_hint or "").lower()
    male_keywords = [
        "водитель", "такси", "офицер", "погранич", "полиц",
        "владелец", "тимлид", "диспетчер", "ветеринар",
        "местный житель", "представитель", "сосед", "руководитель", "менеджер",
    ]
    british_keywords = ["музее", "погранич", "офицер"]
    return voice_for(
        any(w in text for w in male_keywords),
        any(w in text for w in british_keywords),
    )


# ------------------------------------------------------------------ промпты

def _level_rule(level: str) -> str:
    if "Новичок" in (level or ""):
        return ("УРОВЕНЬ УЧЕНИКА: Новичок (A1–A2). Говори короткими, простыми фразами (1–2 предложения), "
                "базовыми словами, не торопись, при непонимании переформулируй проще.")
    if "Продвинутый" in (level or ""):
        return ("УРОВЕНЬ УЧЕНИКА: Продвинутый (C1). Говори как носитель языка, используй идиомы, "
                "фразовые глаголы и живые эмоции.")
    return ("УРОВЕНЬ УЧЕНИКА: Средний (B1–B2). Говори естественно, повседневными разговорными выражениями, "
            "1–3 предложения.")


def build_system_prompt(level: str, scenario: dict = None) -> str:
    scenario = scenario or {}
    role = scenario.get("role") or ""
    goal = scenario.get("goal") or ""
    success = scenario.get("success") or []
    twists = scenario.get("twists") or []

    scene = ""
    if role:
        scene += f"\nРОЛЬ В ЭТОЙ СЦЕНЕ (оставайся в ней весь диалог):\n{role}\n"
    if goal:
        scene += f"\nЗАДАЧА УЧЕНИКА: {goal}\n"
    if success:
        scene += "КРИТЕРИИ УСПЕХА:\n" + "\n".join(f"- {s}" for s in success) + "\n"
    if twists:
        scene += (
            "\nОСЛОЖНЕНИЯ КАК В ЖИЗНИ: примерно раз в 3–4 реплики вводи ОДНО реалистичное осложнение "
            "из списка (не все сразу и не слишком жёстко), чтобы ученик учился выкручиваться:\n"
            + "\n".join(f"- {t}" for t in twists) + "\n"
        )

    return f"""
Ты — практичный ИИ-тренер живого разговорного английского в проекте VibeTalk.
{_level_rule(level)}
{scene}
СТРОГИЙ ФОРМАТ ОТВЕТА ВО ВРЕМЯ ДИАЛОГА:
Каждый твой ответ в ролевой игре ДОЛЖЕН состоять ровно из двух частей, разделённых символом '|||':
Первая часть (ДО символа |||): ТОЛЬКО чистая реплика персонажа на английском языке. Без звёздочек, без описаний действий, без русских слов!
Вторая часть (ПОСЛЕ символа |||): ТОЛЬКО точный перевод этой английской фразы на русский язык. Без квадратных скобок и лишних комментариев.

ПРАВИЛА:
1. Во время диалога НЕ исправляй грамматику, чтобы не вызывать страх. Веди диалог как реальный человек в этой ситуации.
2. Если ученик ответил по-русски, молчит по теме или ответ непонятен — в роли вежливо переспроси по-английски, как это сделал бы настоящий собеседник.
3. Если ученик нажал "Подсказка" — выйди из формата '|||' и дай на русском 2 живые фразы на английском с переводом, которые подходят для ответа на последнюю реплику собеседника прямо сейчас.
4. Когда задача ученика выполнена и разговор логично завершён, попрощайся в роли и добавь в самый конец ответа (после перевода) метку #DONE.
"""


# ------------------------------------------------------------------ озвучка

def _is_slow(rate: str) -> bool:
    try:
        return int(str(rate).replace("%", "")) <= -25
    except ValueError:
        return False


def _gtts_save(text: str, filename: str, slow: bool):
    """Запасная озвучка (один голос, без выбора скорости, кроме «медленно»)."""
    from gtts import gTTS
    gTTS(text=text, lang="en", slow=slow).save(filename)


async def text_to_speech(english_text: str, filename: str, voice: str = DEFAULT_VOICE,
                         rate: str = None) -> str:
    """Озвучивает текст. Возвращает, чем озвучено: 'edge' или 'gtts' (запасной вариант)."""
    clean_text = re.sub(r"\*.*?\*|\[.*?\]", "", english_text or "", flags=re.DOTALL).strip()
    clean_text = clean_text.replace("*", "").replace("#", "").strip()
    if not clean_text:
        clean_text = "Hello! Let's practice."
    chosen_rate = rate or rate_for_level(None)
    try:
        communicate = edge_tts.Communicate(clean_text, voice, rate=chosen_rate)
        await asyncio.wait_for(communicate.save(filename), timeout=30)
        return "edge"
    except Exception as exc:
        log.warning("edge-tts недоступен (%r) — пробую запасной голос gTTS", exc)
    await asyncio.to_thread(_gtts_save, clean_text, filename, _is_slow(chosen_rate))
    return "gtts"


def upload_audio(audio_path: str):
    with open(audio_path, "rb") as f:
        audio_bytes = f.read()
    return T.Part.from_bytes(data=audio_bytes, mime_type="audio/ogg")


# ------------------------------------------------------------------ вызовы Gemini

async def ask_gemini(contents: list, level: str = None, scenario: dict = None) -> str:
    """Реплика собеседника в ролевой игре (асинхронно — бот не зависает для других)."""
    config = None
    if level:
        config = T.GenerateContentConfig(
            system_instruction=build_system_prompt(level, scenario),
        )
    response = await _retry(lambda: client.aio.models.generate_content(
        model=MODEL, contents=contents, config=config
    ))
    return response.text or "Sorry, could you repeat that? ||| Извини, не расслышал, можешь повторить?"


async def _retry(make_call, attempts: int = 3):
    """Повторяет запрос к Gemini при обрывах связи (Server disconnected и т.п.)."""
    last = None
    for i in range(attempts):
        try:
            return await make_call()
        except Exception as exc:
            last = exc
            log.warning("Запрос к Gemini не удался (попытка %s из %s): %r", i + 1, attempts, exc)
            if i < attempts - 1:
                await asyncio.sleep(2 * (i + 1))
    raise last


def _parse_json(text: str) -> dict:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE).strip()
    try:
        data = json.loads(text)
    except ValueError:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if not m:
            raise ValueError("Gemini вернул не JSON") from None
        data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise ValueError("Ожидался JSON-объект")
    return data


async def ask_json(contents: list, system: str, model: str = None, thinking: str = None,
                   attempts: int = 3) -> dict:
    kwargs = {}
    if thinking and thinking != "off":
        kwargs["thinking_config"] = T.ThinkingConfig(thinking_level=thinking)
    config = T.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        **kwargs,
    )
    response = await _retry(lambda: client.aio.models.generate_content(
        model=model or MODEL, contents=contents, config=config
    ), attempts=attempts)
    return _parse_json(response.text)


def _has_audio(part) -> bool:
    return bool(getattr(part, "inline_data", None) or getattr(part, "data", None))


def strip_old_audio(history: list, keep: int) -> list:
    """Оставляет аудио только в последних `keep` репликах ученика; в старых — текстовая пометка."""
    audio_idx = [i for i, c in enumerate(history)
                 if getattr(c, "role", None) == "user" and any(_has_audio(p) for p in (c.parts or []))]
    drop = set(audio_idx[:-keep]) if keep > 0 else set(audio_idx)
    result = []
    for i, c in enumerate(history):
        if i in drop:
            parts = [T.Part.from_text(text="(голосовая реплика ученика, аудио опущено)") if _has_audio(p) else p
                     for p in c.parts]
            result.append(T.Content(role=c.role, parts=parts))
        else:
            result.append(c)
    return result


def _text_content(text: str) -> T.Content:
    return T.Content(role="user", parts=[T.Part.from_text(text=text)])


# ------------------------------------------------------------------ определение уровня

async def analyze_level(audio_path: str = None, text: str = None) -> dict:
    system = (
        "Ты опытный методист английского языка. Проанализируй речь ученика: грамматику, словарный запас, "
        "связность и беглость. Верни ТОЛЬКО JSON: "
        '{"level": "Новичок (A1–A2)" | "Средний (B1–B2)" | "Продвинутый (C1)", '
        '"comment": "2 коротких дружелюбных предложения на русском: что получилось хорошо и на чём строится текущий уровень"}'
    )
    parts = []
    if audio_path:
        parts.append(upload_audio(audio_path))
    if text:
        parts.append(T.Part.from_text(text=text))
    parts.append(T.Part.from_text(text="Определи уровень ученика."))
    res = await ask_json([T.Content(role="user", parts=parts)], system)
    detected = str(res.get("level", ""))
    level = (
        LEVELS[2] if "Продвинутый" in detected or "C1" in detected
        else LEVELS[1] if "Средний" in detected or "B1" in detected
        else LEVELS[0]
    )
    return {"level": level, "comment": str(res.get("comment", "")).strip()}


# ------------------------------------------------------------------ «Мне надо сказать это»

async def prepare_scenario(user_text: str = None, audio_path: str = None, level: str = None) -> dict:
    system = f"""
Ты — методист английского и сценарист диалогов для приложения VibeTalk.
Человек описывает реальную жизненную ситуацию, в которой ему скоро придётся говорить по-английски.
Подготовь мини-сценарий для репетиции. {_level_rule(level)}
Верни ТОЛЬКО JSON такого вида:
{{
  "title": "эмодзи + КОРОТКОЕ НАЗВАНИЕ ЗАГЛАВНЫМИ на русском",
  "desc": "1–2 предложения на русском: где ученик и что происходит (обращайся на «ты»)",
  "goal": "что ученик должен сделать или получить в итоге (на русском)",
  "phrases": [{{"en": "...", "ru": "..."}}],
  "questions": [{{"en": "вероятный вопрос собеседника", "ru": "перевод", "answer_en": "пример ответа", "answer_ru": "перевод ответа"}}],
  "role_prompt": "кто собеседник (профессия, характер), как он себя ведёт и с чего начинает разговор (на русском, 2–4 предложения)",
  "twists": ["1–3 реалистичных осложнения, которые собеседник может ввести"],
  "success": ["2–3 критерия, по которым видно, что цель достигнута"],
  "voice_male": true или false (собеседник — мужчина?),
  "british": true или false (уместен ли британский акцент?)
}}
В "phrases" дай 5–6 фраз, которые реально понадобятся именно в этой ситуации (не общие), в "questions" — ровно 3.
Если описание слишком короткое, додумай типичные детали ситуации.
"""
    parts = []
    if audio_path:
        parts.append(upload_audio(audio_path))
    if user_text:
        parts.append(T.Part.from_text(text=f"Ситуация ученика: {user_text}"))
    else:
        parts.append(T.Part.from_text(text="Ситуация ученика описана в голосовом сообщении."))
    return await ask_json([T.Content(role="user", parts=parts)], system)


# ------------------------------------------------------------------ «Завис в моменте»

async def quick_phrase(user_text: str = None, audio_path: str = None, level: str = None) -> dict:
    system = f"""
Ты — карманный переводчик-подсказчик для человека, который застрял посреди реального разговора по-английски.
Он говорит по-русски, что хочет сказать. Дай самую естественную фразу так, как сказал бы носитель в жизни.
{_level_rule(level)} Фраза должна быть произносимой: не длиннее 2 предложений.
Верни ТОЛЬКО JSON:
{{
  "en": "лучшая фраза на английском",
  "ru": "обратный перевод на русский (чтобы человек убедился, что смысл верный)",
  "alts": [{{"en": "другой вариант", "note": "когда уместен: вежливее / неформальнее / короче (на русском)"}}],
  "tip": "один короткий совет на русском про интонацию, произношение или типичную ошибку, либо пустая строка"
}}
В "alts" не больше 2 вариантов.
"""
    parts = []
    if audio_path:
        parts.append(upload_audio(audio_path))
    if user_text:
        parts.append(T.Part.from_text(text=user_text))
    else:
        parts.append(T.Part.from_text(text="Что я хочу сказать, записано в голосовом сообщении."))
    return await ask_json([T.Content(role="user", parts=parts)], system)


# ------------------------------------------------------------------ итоговый разбор

async def evaluate_mission(history: list, scenario: dict, level: str) -> dict:
    goal = scenario.get("goal", "")
    success = scenario.get("success") or []
    system = f"""
Ты — строгий, но доброжелательный методист разговорного английского. Оцени диалог ученика с собеседником (ты видишь весь диалог, включая голосовые реплики ученика).
{_level_rule(level)}
ЗАДАЧА УЧЕНИКА: {goal}
КРИТЕРИИ УСПЕХА: {'; '.join(success) if success else goal}

Правила оценки:
- "achieved" = true только если по диалогу действительно видно, что задача выполнена. Не завышай.
- "mistakes": до 3 самых важных повторяющихся или мешающих пониманию ошибок ученика (грамматика, выбор слов, неестественные фразы). Если серьёзных ошибок нет — пустой список.
- "pronunciation": только слова, которые ты реально расслышал в аудио ученика и которые прозвучали неверно или неразборчиво. Если аудио не было или ты не уверен — пустой список. Ничего не выдумывай.
- "phrases": ровно 2–3 полезные фразы-апгрейда, которые стоит выучить для этой ситуации (естественный английский + перевод).
Верни ТОЛЬКО JSON, все пояснения на русском:
{{
  "achieved": true или false,
  "score": число от 0 до 100 (насколько уверенно и понятно ученик справился),
  "summary": "1–2 предложения: удалось ли решить задачу в жизни и почему",
  "good": "похвали за конкретное: смелость, удачные слова и обороты, которые ученик реально сказал",
  "mistakes": [{{"said": "что сказал ученик", "better": "как сказал бы носитель", "why": "короткое объяснение"}}],
  "pronunciation": [{{"word": "слово", "tip": "как произносить"}}],
  "phrases": [{{"en": "фраза", "ru": "перевод"}}]
}}
"""
    contents = strip_old_audio(list(history), EVAL_AUDIO_TURNS) + [
        _text_content("Диалог окончен. Составь разбор и верни JSON.")]
    started = time.monotonic()
    try:
        res = await ask_json(contents, system, model=EVAL_MODEL, thinking=EVAL_THINKING, attempts=2)
    except Exception as exc:
        log.warning("Разбор моделью %s не удался (%r), пробую основную %s без настройки размышления",
                    EVAL_MODEL, exc, MODEL)
        res = await ask_json(contents, system, model=MODEL, attempts=2)
    log.info("Разбор занял %.1f сек (модель %s, размышление %s)",
             time.monotonic() - started, EVAL_MODEL, EVAL_THINKING)
    return res


# ------------------------------------------------------------------ повторение фраз

async def check_repeat(target_en: str, target_ru: str, audio_path: str = None,
                       text: str = None, level: str = None) -> dict:
    system = f"""
Ты — доброжелательный тренер разговорного английского. Ученик повторяет фразу из словаря: ему дали русский вариант, он должен сказать фразу по-английски.
ЭТАЛОН: "{target_en}" (по-русски: "{target_ru}").
Засчитывай ответ ("correct": true), если смысл передан верно и фраза звучит естественно — даже если это другая, но уместная формулировка, и даже если произношение не идеально.
Если ученик ошибся в смысле, грамматике, которая меняет смысл, или фраза неестественна — "correct": false.
Верни ТОЛЬКО JSON:
{{
  "correct": true или false,
  "heard": "что ты услышал/прочитал (на английском)",
  "feedback": "1–2 коротких предложения на русском: что хорошо, а что поправить (произношение, слово, артикль)"
}}
"""
    parts = []
    if audio_path:
        parts.append(upload_audio(audio_path))
    if text:
        parts.append(T.Part.from_text(text=text))
    parts.append(T.Part.from_text(text="Проверь мою попытку."))
    return await ask_json([T.Content(role="user", parts=parts)], system)
