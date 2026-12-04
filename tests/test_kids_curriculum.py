from kids import curriculum, safety
from kids.scenarios import SCENARIOS


def test_every_scenario_is_a_module_with_learn_items_and_mission():
    for key, group in SCENARIOS.items():
        for s in group:
            assert 3 <= len(s["learn"]) <= 5, f"{key}:{s['id']}"
            assert s["mission"], f"{key}:{s['id']}"
            assert all(en.strip() and ru.strip() for en, ru in s["learn"])


def test_order_covers_each_scenario_exactly_once():
    for key, group in SCENARIOS.items():
        ids = [s["id"] for s in group]
        assert sorted(curriculum.ORDER[key]) == sorted(ids), key


def test_next_module_follows_order():
    assert curriculum.next_module("4_6", []) == "greet"
    assert curriculum.next_module("4_6", ["greet"]) == "me"
    assert curriculum.next_module("4_6", {"greet", "me", "animals"}) == "food_kid"
    assert curriculum.next_module("4_6", curriculum.ORDER["4_6"]) is None


def test_our_own_content_passes_the_safety_filter():
    """Тексты программы не должны задевать собственные фильтры безопасности."""
    for lesson in curriculum.LESSONS.values():
        for en, _ru in lesson["learn"]:
            assert safety.check_bot_reply(en) == en, en
