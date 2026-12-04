"""Возрастные группы детского бота.

Каждая группа задаёт, КАК бот разговаривает с ребёнком:
длина фраз, сложность слов, как исправлять ошибки, сколько эмодзи.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class AgeGroup:
    key: str              # короткий код, хранится в базе
    title: str            # что видит родитель на кнопке
    max_words: int        # максимум слов в одной реплике бота
    level: str            # уровень английского (для промпта)
    correction: str       # как исправлять ошибки
    style: str            # тон и подача
    voice_first: bool     # для малышей: главное — голос, а не текст
    stars_per_answer: int


AGE_GROUPS = {
    "4_6": AgeGroup(
        key="4_6",
        title="🧸 4–6 лет",
        max_words=6,
        level="Pre-A1: single words and 2–4 word phrases (colors, animals, numbers 1–10, family, food)",
        correction="Never say 'wrong'. Just repeat the correct word happily: 'Yes! A CAT! 🐱'",
        style="Very warm and playful, like a kind kindergarten teacher. Lots of praise. "
              "Repeat key words. Use 1–2 emoji per message. The parent reads your text aloud.",
        voice_first=True,
        stars_per_answer=1,
    ),
    "7_9": AgeGroup(
        key="7_9",
        title="🎈 7–9 лет",
        max_words=12,
        level="A1: short simple sentences in Present Simple, everyday words",
        correction="Gently show the right version once in the TIP part ('Почти! Говорим: I HAVE a dog'). "
                   "Fix only ONE mistake per message.",
        style="Friendly and game-like. Short mini-dialogues of 2–3 lines. "
              "Offer 2–3 answer options when the child seems stuck. Use emoji.",
        voice_first=False,
        stars_per_answer=1,
    ),
    "10_12": AgeGroup(
        key="10_12",
        title="🚀 10–12 лет",
        max_words=25,
        level="A1–A2: simple sentences, Present/Past Simple, can be/going to",
        correction="Fix only the most important mistake, in the TIP part (e.g. 'Лучше сказать: I WENT to the park').",
        style="Encouraging and curious. Role-play real situations. Ask one question at a time. "
              "Sometimes add a new useful word and explain it in 3–4 words.",
        voice_first=False,
        stars_per_answer=1,
    ),
    "13_16": AgeGroup(
        key="13_16",
        title="🎧 13–16 лет",
        max_words=40,
        level="A2–B1: natural teen English, common phrasal verbs, casual but correct",
        correction="Put a short correction of the main mistake in the TIP part (in Russian, with the right English phrase). No baby talk.",
        style="Relaxed, respectful, like a cool older friend. NOT childish. "
              "Topics: games, music, movies, travel, school, exams. Minimal emoji.",
        voice_first=False,
        stars_per_answer=1,
    ),
}


def get_group(key: str) -> AgeGroup:
    return AGE_GROUPS.get(key, AGE_GROUPS["7_9"])
