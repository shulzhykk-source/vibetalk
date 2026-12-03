"""Расписание повторения слов (простая «лесенка» Лейтнера).

Слово живёт в коробке 0..5. Правильный ответ: коробка +1, ответ ошибочный: назад в 0.
Чем выше коробка, тем реже показываем слово. Никакой базы: чистые функции, легко тестировать.
"""

from datetime import date, timedelta

# через сколько дней показать слово снова, по номеру коробки
INTERVALS_DAYS = (1, 2, 4, 7, 14, 30)
MAX_BOX = len(INTERVALS_DAYS) - 1


def next_state(box: int, correct: bool, today: date) -> tuple[int, date]:
    """Возвращает (новая коробка, дата следующего показа)."""
    box = max(0, min(int(box), MAX_BOX))
    box = min(box + 1, MAX_BOX) if correct else 0
    return box, today + timedelta(days=INTERVALS_DAYS[box])


def is_due(due: date, today: date) -> bool:
    return due <= today


def is_learned(box: int) -> bool:
    """Слово считаем выученным, когда оно дошло до последней коробки."""
    return box >= MAX_BOX
