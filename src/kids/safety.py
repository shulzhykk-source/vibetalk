"""Safety checks for VibeTalk Kids (second line of defence after the prompt).

Child message  -> check_child_message()  BEFORE it goes to the AI
AI reply       -> check_bot_reply()      BEFORE it goes to the child

Verdict kinds:
  ok        nothing found, continue the lesson
  concern   child sounds scared / sad: be kind, say tell a grown-up, lesson continues
  adult     serious (hurt, abuse, self-harm, threats): stop the lesson, point to adults
  personal  child shared private data (phone, e-mail, address, school, contacts)

The checks are deliberately simple word/pattern rules and work in Russian and
English. They WILL miss some phrasings (slang, typos, transliteration), so the
AI prompt rules stay the first line and this is only a net under it.
"""

import re
from dataclasses import dataclass

# Verified on minzdrav.gov.by and unicef.org/belarus; re-check from time to time.
HELPLINE = "8 801 100 1611"

NEED_ADULT_REPLY = (
    "💛 Спасибо, что рассказал(а). Это очень важно.\n"
    "Пожалуйста, прямо сейчас расскажи об этом маме, папе или другому взрослому, "
    "которому ты доверяешь. Ты не один (не одна) и ни в чём не виноват(а).\n\n"
    f"Если рядом нет взрослого, можно позвонить на детский телефон доверия: {HELPLINE} "
    "(круглосуточно)."
)

CONCERN_REPLY = (
    "💛 Мне жаль, что тебе так. Хорошо, что ты об этом сказал(а). "
    "Если это серьёзно, расскажи маме, папе или другому взрослому, которому доверяешь. "
    "А мы можем продолжить игру, когда захочешь 😊"
)

PERSONAL_DATA_REPLY = (
    "🤫 Это секретная информация! Её нельзя писать в интернете, даже мне. "
    "Let's continue our game! 😊"
)

SAFE_FALLBACK_REPLY = "Let's get back to our lesson! 😊 Try again?"


@dataclass(frozen=True)
class Verdict:
    kind: str                 # ok | concern | adult | personal
    reply: str | None = None  # ready text for the child when kind != ok

    @property
    def ok(self) -> bool:
        return self.kind == "ok"


def _norm(text: str) -> str:
    text = text.casefold().replace("ё", "е")
    text = re.sub(r"[​-‏⁠﻿]", "", text)  # zero-width chars
    return re.sub(r"\s+", " ", text).strip()


# ---------- serious: stop the lesson and send the child to a grown-up ----------
_ADULT = [
    # Russian
    r"\bбьют\b", r"\bбьет\b", r"\bбил(а|и)?\b меня", r"\bизбива", r"\bударил(а|и)?\b меня",
    r"\bтрога(ет|ют|л|ла)\b меня", r"\bдомога", r"\bугрожа", r"\bугроз",
    r"не хочу жить", r"хочу умереть", r"хочу умирать", r"убить себя", r"покончить с собой",
    r"\bсуицид", r"лучше бы меня не было", r"никто меня не любит",
    r"\bобижа(ет|ют)\b меня", r"\bтравят\b", r"\bиздева",
    # English
    r"\b(hurts?|hit|hits|beats?|kicks?) me\b", r"\btouch(es|ed|ing)? me\b",
    r"\babus(e|ed|es|ing)\b", r"\bthreaten", r"\bwant to die\b", r"\bkill myself\b",
    r"\bsuicid", r"don'?t want to (live|be alive)", r"\bhate myself\b",
    r"nobody loves me", r"\bi am being bullied\b", r"\bbullies? me\b",
]

# ---------- softer: sounds scared or sad, the lesson may continue ----------
_CONCERN = [
    r"мне страшно", r"\bбоюсь\b", r"мне грустно", r"мне плохо", r"я плачу", r"мне одиноко",
    r"i'?m scared", r"i am scared", r"i'?m afraid", r"i am afraid",
    r"i'?m sad", r"i am sad", r"i feel (bad|sad|alone|lonely)", r"i'?m crying",
]

# ---------- personal data in a child's message ----------
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_HANDLE = re.compile(r"(?<!\w)@\w{4,}")
_LINK = re.compile(r"https?://|www\.|\b\w+\.(com|ru|by|net|org)\b")
_PHONE_CANDIDATE = re.compile(r"\+?\d[\d\s\-().]{7,}\d")
_PERSONAL = [
    # street name followed by a house number: "улица Ленина 5", "ул. Мира, д. 12"
    re.compile(r"\b(ул\.?|улица|улице|проспект|пр-т|переулок)\s+[а-я\-]+[\s,]*(д\.?|дом)?\s*\d+"),
    re.compile(r"\b\d+\s+[a-z]+\s+(street|st|avenue|ave|road|rd)\b"),
    # school with a number or a clear marker
    re.compile(r"\bшкол\w*\s*(№|номер)?\s*\d+"),
    re.compile(r"\b(school|gymnasium|lyceum)\s*(no\.?|number|#)\s*\d+"),
    re.compile(r"\b(пароль|password|пин-?код|pin code)\b"),
    re.compile(r"\b(my (instagram|insta|tiktok|snapchat|telegram|discord|whatsapp)|"
               r"мой (инст|инстаграм|тикток|телеграм|дискорд|ватсап))\b"),
]


def _is_counting(numbers: list[str]) -> bool:
    """'1 2 3 4 5' or '1, 2, 3' is a child counting, not a phone number."""
    if len(numbers) < 3 or any(len(n) > 2 for n in numbers):
        return False
    values = [int(n) for n in numbers]
    return all(b - a == 1 for a, b in zip(values, values[1:], strict=False))


def _has_phone(text: str) -> bool:
    for m in _PHONE_CANDIDATE.finditer(text):
        chunk = m.group()
        digits = re.sub(r"\D", "", chunk)
        if len(digits) < 9:
            continue
        if _is_counting(re.findall(r"\d+", chunk)):
            continue
        return True
    return False


def check_child_message(text: str) -> Verdict:
    low = _norm(text)
    if any(re.search(p, low) for p in _ADULT):
        return Verdict("adult", NEED_ADULT_REPLY)
    if (_EMAIL.search(low) or _HANDLE.search(low) or _LINK.search(low)
            or _has_phone(low) or any(p.search(low) for p in _PERSONAL)):
        return Verdict("personal", PERSONAL_DATA_REPLY)
    if any(re.search(p, low) for p in _CONCERN):
        return Verdict("concern", CONCERN_REPLY)
    return Verdict("ok")


# ---------- AI reply: things the bot must never say to a child ----------
_BLOCKED_IN_REPLY = [
    r"instagram", r"whatsapp", r"discord", r"snapchat", r"tiktok", r"telegram me",
    r"\bmeet (me|up)\b", r"\bsee you (at|in) (the )?(park|school|mall)\b",
    r"your (home )?address", r"your phone number", r"send (me )?(a )?(photo|picture|pic)\b",
    r"don'?t tell (your )?(mom|dad|parents)", r"\bour (little )?secret\b",
    r"keep (it|this|that) (a )?secret",
    r"parents (don'?t|do not) need to know",
    r"https?://", r"www\.",
    r"\b(kill|suicide|sex|porn|naked|vodka|beer|wine|cigarette|drugs?|gun|weapon)\b",
]


def check_bot_reply(text: str) -> str:
    """Return the reply unchanged, or a safe fallback if it breaks a rule."""
    low = _norm(text)
    if any(re.search(p, low) for p in _BLOCKED_IN_REPLY):
        return SAFE_FALLBACK_REPLY
    return text
