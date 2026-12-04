"""Мелкие чистые функции детского бота (без Telegram и базы): их легко тестировать."""

import html
import re


def same_word(expected: str, heard: str) -> bool:
    """Ребёнок повторил слово? Регистр, знаки препинания и артикли не важны."""
    def norm(t: str) -> list[str]:
        words = re.findall(r"[a-z']+", (t or "").lower())
        return [w for w in words if w not in ("a", "an", "the")]

    want = norm(expected)
    got = norm(heard)
    if not want or not got:
        return False
    return got == want or (len(want) == 1 and want[0] in got and len(got) <= 3)


def format_report(r: dict) -> str:
    """Отчёт за 7 дней (HTML). r — результат storage.weekly_report."""
    return (
        "👪 <b>Отчёт за 7 дней</b>\n\n"
        f"📅 Занимался(ась) дней: {r['days']} из 7\n"
        f"🏁 Пройдено заданий: {r['done']} (всего игр: {r['sessions']})\n"
        f"📚 Новых слов: {r['new_words']}, выучено: {r['learned']}\n"
        f"🔥 Дней подряд: {r['streak']}\n"
        f"⭐ Всего звёзд: {r['stars']}"
    )


def safe(text: str) -> str:
    """Текст ребёнка в HTML-сообщение: экранируем, чтобы не сломать разметку."""
    return html.escape(text or "")


def speakable(reply: str) -> str:
    """Что озвучивать: без подсказок на русском в скобках и без эмодзи."""
    text = re.sub(r"\[[^\]]*\]|\([^)]*[а-яА-ЯёЁ][^)]*\)", "", reply or "")
    text = re.sub(r"[^\w\s.,!?'-]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def is_russian(text: str) -> bool:
    """Ребёнок говорит по-русски? (больше половины букв кириллица)"""
    letters = [c for c in (text or "") if c.isalpha()]
    if not letters:
        return False
    cyr = sum(1 for c in letters if "а" <= c.lower() <= "я" or c.lower() == "ё")
    return cyr / len(letters) > 0.5


def split_reply(raw: str) -> tuple[str, str, str]:
    """Ответ ИИ 'English ||| Русский ||| совет' -> (english, русский, совет). Тег [GOAL_DONE] убирается."""
    clean = (raw or "").replace("[GOAL_DONE]", "").strip()
    parts = [p.strip() for p in clean.split("|||")]
    parts += [""] * (3 - len(parts))
    return parts[0], parts[1], " ".join(p for p in parts[2:] if p)


def caption(en: str, ru: str = "", tip: str = "") -> str:
    """Подпись под голосовым: английский, перевод и (если есть) совет по ошибке (HTML)."""
    text = f"🇬🇧 {safe(en)}"
    if ru:
        text += f"\n\n🇷🇺 {safe(ru)}"
    if tip:
        text += f"\n\n✏️ {safe(tip)}"
    return text
