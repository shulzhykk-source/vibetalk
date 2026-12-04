from datetime import date, timedelta

from kids import daily
from kids.scenarios import SCENARIOS


def test_phrase_is_stable_per_day_and_cycles():
    d = date(2026, 12, 4)
    assert daily.phrase_of_the_day("7_9", d) == daily.phrase_of_the_day("7_9", d)
    n = len(daily.PHRASES["7_9"])
    assert daily.phrase_of_the_day("7_9", d) == daily.phrase_of_the_day("7_9", d + timedelta(days=n))
    assert daily.phrase_of_the_day("7_9", d) != daily.phrase_of_the_day("7_9", d + timedelta(days=1))


def test_all_groups_have_phrases_with_translation():
    for key in SCENARIOS:
        assert len(daily.PHRASES[key]) >= 7
        assert all(en and ru for en, ru in daily.PHRASES[key])


def test_unknown_group_falls_back():
    assert daily.phrase_of_the_day("???", date(2026, 12, 4))


def test_every_scenario_has_can_do():
    for key, group in SCENARIOS.items():
        for s in group:
            assert s.get("can_do"), f"{key}:{s['id']}"
