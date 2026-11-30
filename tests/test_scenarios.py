import scenarios_ext as S

REQUIRED = {"title", "desc", "goal", "cheatsheet", "prompt", "twists", "success"}


def test_every_category_item_has_scenario():
    for cat, items in S.CATEGORIES.items():
        for item in items:
            assert item in S.SCENARIOS, f"{item} ({cat}) без сценария"


def test_required_fields():
    for key, sc in S.SCENARIOS.items():
        assert not REQUIRED - set(sc), key
