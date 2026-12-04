"""Мост между детским ботом и общим ai_helper.py (Gemini, озвучка)."""

import ai_helper
from google.genai import types as T

FALLBACK = "Oops! Let's try again. ||| Ой! Давай попробуем ещё раз."


def _to_contents(history: list[dict]) -> list:
    """[{'role': 'user'|'assistant', 'content': str}] -> формат Gemini."""
    out = []
    for m in history:
        role = "model" if m["role"] == "assistant" else "user"
        out.append(T.Content(role=role, parts=[T.Part.from_text(text=m["content"])]))
    return out


async def ask_ai(system_prompt: str, history: list[dict]) -> str:
    """Ответ мисс Лили. Короткий разговор: без 'размышлений', чтобы было быстро и дёшево."""
    config = T.GenerateContentConfig(system_instruction=system_prompt, max_output_tokens=300)
    response = await ai_helper._retry(lambda: ai_helper.client.aio.models.generate_content(
        model=ai_helper.MODEL, contents=_to_contents(history), config=config))
    return (response.text or "").strip() or FALLBACK


async def transcribe(file_path: str) -> str:
    """Голосовое ребёнка -> текст (английский). Пустая строка, если не разобрали."""
    system = ("Transcribe the child's speech. Return ONLY JSON: "
              '{"text": "what the child said, in the language spoken"}. '
              'If nothing is audible, return {"text": ""}.')
    parts = [ai_helper.upload_audio(file_path), T.Part.from_text(text="Transcribe.")]
    res = await ai_helper.ask_json([T.Content(role="user", parts=parts)], system)
    return str(res.get("text", "")).strip()


async def speak(text: str, filename: str, slow: bool = True) -> str:
    """Озвучка английской фразы. Для детей по умолчанию медленно."""
    return await ai_helper.text_to_speech(text, filename, voice="en-US-AriaNeural",
                                          rate="-30%" if slow else "-10%")


async def _text(system: str, text: str) -> str:
    """Короткий текстовый ответ ИИ (как и ask_ai, без JSON: так надёжнее)."""
    config = T.GenerateContentConfig(system_instruction=system, max_output_tokens=400)
    response = await ai_helper._retry(lambda: ai_helper.client.aio.models.generate_content(
        model=ai_helper.MODEL,
        contents=[T.Content(role="user", parts=[T.Part.from_text(text=text)])],
        config=config), attempts=2)
    return (response.text or "").strip()


def _pairs(raw: str) -> list[tuple[str, str]]:
    """Строки вида 'english ||| русский' -> [(english, русский)]."""
    out = []
    for line in raw.splitlines():
        if "|||" not in line:
            continue
        en, _, ru = line.partition("|||")
        en = en.strip().lstrip("-•*0123456789.) ").strip()
        if en:
            out.append((en, ru.strip()))
    return out


async def explain(english: str, age_title: str) -> dict:
    """Что можно ответить: 2 коротких английских фразы с переводом (кнопка «Что сказать?»)."""
    system = (
        "You help a child (native language: Russian) who learns English. "
        f"Child's age group: {age_title}. Given the teacher's English message, suggest 2 very short, "
        "simple, polite English answers the child can say. Reply with exactly 2 lines, "
        "each in the format: ENGLISH ||| RUSSIAN TRANSLATION. No numbering, no other text, "
        "no personal data, no links."
    )
    return {"say": [{"en": en, "ru": ru} for en, ru in _pairs(await _text(system, english))[:2]]}


async def say_in_english(russian: str, last_en: str, age_title: str) -> str:
    """Ребёнок сказал по-русски, что хочет сказать: даём простую английскую фразу."""
    system = (
        "A Russian-speaking child wants to say something in English during a lesson. "
        f"Child's age group: {age_title}. The teacher just said: \"{last_en}\". "
        "Reply with ONLY the simplest natural English phrase the child can say, as short as possible, "
        "on one line. No quotes, no explanations, no personal data, no links."
    )
    lines = (await _text(system, russian)).splitlines()
    return lines[0].strip().strip('"«»') if lines else ""


async def translate_words(words: list[str]) -> dict[str, str]:
    """Перевод слов на русский: {'cat': 'кошка'}. Если не вышло, пустой словарь."""
    system = (
        "Translate each English word or phrase (one per line) to Russian for a child. "
        "Reply with one line per input, format: ENGLISH ||| RUSSIAN. No other text."
    )
    return {en.lower(): ru for en, ru in _pairs(await _text(system, "\n".join(words))) if ru}
