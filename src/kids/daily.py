"""Фраза дня: одна полезная фраза в день для каждой возрастной группы (по кругу)."""

from datetime import date

PHRASES = {
    "4_6": [
        ("Hello!", "Привет!"),
        ("Thank you!", "Спасибо!"),
        ("Water, please.", "Воды, пожалуйста."),
        ("I want an apple.", "Я хочу яблоко."),
        ("Goodbye!", "Пока!"),
        ("I love you, Mom!", "Я люблю тебя, мама!"),
        ("Good night!", "Спокойной ночи!"),
        ("Look! A cat!", "Смотри! Кошка!"),
    ],
    "7_9": [
        ("Can I have some water, please?", "Можно мне воды, пожалуйста?"),
        ("I don't understand.", "Я не понимаю."),
        ("Can you repeat, please?", "Повторите, пожалуйста."),
        ("I'm hungry.", "Я хочу есть."),
        ("Let's play!", "Давай играть!"),
        ("Thank you very much!", "Большое спасибо!"),
        ("How do you say it in English?", "Как это сказать по-английски?"),
        ("My favourite colour is blue.", "Мой любимый цвет синий."),
    ],
    "10_12": [
        ("Excuse me, where is the toilet?", "Простите, где туалет?"),
        ("How much is it?", "Сколько это стоит?"),
        ("I'd like a sandwich, please.", "Я бы хотел(а) бутерброд, пожалуйста."),
        ("Can you help me, please?", "Вы можете мне помочь?"),
        ("I feel sick.", "Мне плохо."),
        ("What does it mean?", "Что это значит?"),
        ("I'm good at drawing.", "Я хорошо рисую."),
        ("Nice to meet you!", "Приятно познакомиться!"),
    ],
    "13_16": [
        ("I'm really into music.", "Я очень увлекаюсь музыкой."),
        ("That's a good point, but I disagree.", "Хороший довод, но я не согласен."),
        ("Could you say that again?", "Не могли бы вы повторить?"),
        ("I'd rather stay at home.", "Я лучше останусь дома."),
        ("It's totally worth it.", "Это того стоит."),
        ("To be honest, I think so too.", "Честно говоря, я тоже так думаю."),
        ("I think I lost my luggage.", "Кажется, я потерял(а) багаж."),
        ("What do you recommend?", "Что вы порекомендуете?"),
    ],
}


def phrase_of_the_day(age_key: str, day: date) -> tuple[str, str]:
    """(английская фраза, перевод). В один и тот же день для группы одна и та же."""
    items = PHRASES.get(age_key) or PHRASES["7_9"]
    return items[day.toordinal() % len(items)]
