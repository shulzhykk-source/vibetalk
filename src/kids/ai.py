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
    """Ответ Вибби. Короткий разговор: без 'размышлений', чтобы было быстро и дёшево."""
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
