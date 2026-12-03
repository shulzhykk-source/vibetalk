"""Чистая логика прогресса ребёнка (без базы): серия дней и дневной лимит."""

from datetime import date, timedelta


def next_streak(last_day: date | None, today: date, streak: int) -> int:
    """Серия дней подряд. Тот же день: без изменений; вчера: +1; пропуск: сначала."""
    if last_day == today:
        return max(streak, 1)
    if last_day == today - timedelta(days=1):
        return streak + 1
    return 1


def turns_left(turns_date: date | None, turns_today: int, today: date, limit: int) -> int:
    """Сколько реплик ещё можно сегодня. Новый день: счётчик обнуляется."""
    used = turns_today if turns_date == today else 0
    return max(0, limit - used)
