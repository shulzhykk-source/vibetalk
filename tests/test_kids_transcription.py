from kids import transcription
from kids.curriculum import LESSONS


def test_every_phrase_of_reading_ages_has_a_hint():
    for key, lesson in LESSONS.items():
        age = key.split(":")[0]
        if age in transcription.READ_AGES:
            for en, _ru in lesson["learn"]:
                assert transcription.read_hint(en, age), f"{key}: {en}"


def test_lookup_ignores_case_and_punctuation_and_stored_form():
    assert transcription.read_hint("thank you very much", "7_9") == "сэнк ю вэри мач!"


def test_no_hint_for_little_kids_or_unknown_phrase():
    assert transcription.read_hint("Hello!", "4_6") is None
    assert transcription.read_hint("Some unknown sentence", "7_9") is None
