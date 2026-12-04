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


async def _json(system: str, text: str) -> dict:
    return await ai_helper.ask_json(
        [T.Content(role="user", parts=[T.Part.from_text(text=text)])], system, attempts=2)


async def explain(english: str, age_title: str) -> dict:
    """Что можно ответить: 2 коротких английских фразы с переводом (кнопка «Что сказать?»)."""
    system = (
        "You help a child (native language: Russian) who learns English. "
        f"Child's age group: {age_title}. Given the teacher's English message, return ONLY JSON: "
        '{"say": [{"en": "very short simple English answer", "ru": "its Russian translation"}, '
        '{"en": "another short answer", "ru": "its Russian translation"}]}. '
        "Answers must fit the message, be polite, and contain no personal data or links."
    )
    res = await _json(system, english)
    say = []
    for x in (res.get("say") or [])[:2]:
        en, ru = str(x.get("en", "")).strip(), str(x.get("ru", "")).strip()
        if en:
            say.append({"en": en, "ru": ru})
    return {"say": say}


async def say_in_english(russian: str, last_en: str, age_title: str) -> str:
    """Ребёнок сказал по-русски, что хочет сказать: даём простую английскую фразу."""
    system = (
        "A Russian-speaking child wants to say something in English during a lesson. "
        f"Child's age group: {age_title}. The teacher just said: \"{last_en}\". "
        'Return ONLY JSON: {"en": "the simplest natural English phrase the child can say, '
        'as short as possible"}. No personal data, no links.'
    )
    res = await _json(system, russian)
    return str(res.get("en", "")).strip()


async def translate_words(words: list[str]) -> dict[str, str]:
    """Перевод слов на русский: {'cat': 'кошка'}. Если не вышло, пустой словарь."""
    system = (
        "Translate each English word or phrase to Russian for a child. Return ONLY JSON: "
        '{"items": [{"en": "cat", "ru": "кошка"}]}.'
    )
    res = await _json(system, "\n".join(words))
    out = {}
    for x in res.get("items") or []:
        en, ru = str(x.get("en", "")).strip().lower(), str(x.get("ru", "")).strip()
        if en and ru:
            out[en] = ru
    return out
