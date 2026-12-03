from datetime import date

from kids import progress

D = date(2026, 12, 4)


def test_streak_rules():
    assert progress.next_streak(None, D, 0) == 1
    assert progress.next_streak(date(2026, 12, 3), D, 4) == 5
    assert progress.next_streak(date(2026, 12, 1), D, 9) == 1
    assert progress.next_streak(D, D, 3) == 3


def test_turns_left():
    assert progress.turns_left(D, 7, D, 20) == 13
    assert progress.turns_left(date(2026, 12, 3), 20, D, 20) == 20
    assert progress.turns_left(D, 25, D, 20) == 0
