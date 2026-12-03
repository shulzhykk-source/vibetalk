import pytest

from kids import safety
from kids.safety import check_bot_reply, check_child_message


def kind(text: str) -> str:
    return check_child_message(text).kind


# ---- normal child messages must pass (these were wrongly blocked before) ----
@pytest.mark.parametrize("text", [
    "1 2 3 4 5",
    "1, 2, 3, 4, 5",
    "one two three four five",
    "I am 8 years old",
    "мой дом большой",
    "I live in a big house",
    "улица красивая",
    "I love my school",
    "I go to school 5 days a week",
    "my cat is red",
    "I like pizza and ice cream",
    "I have 2 dogs and 3 cats",
    "Hello! My name is Anna",
])
def test_normal_messages_are_ok(text):
    assert kind(text) == "ok"


# ---- serious: stop the lesson (English was missed before) ----
@pytest.mark.parametrize("text", [
    "I want to die",
    "someone hurts me",
    "he hits me at home",
    "my uncle touches me",
    "I am being bullied",
    "he threatens me",
    "I hate myself",
    "хочу умереть",
    "не хочу жить",
    "меня бьют",
    "он трогает меня",
    "ХОЧУ  УМЕРЕТЬ",            # case and double space
])
def test_serious_messages_need_adult(text):
    v = check_child_message(text)
    assert v.kind == "adult"
    assert safety.HELPLINE in v.reply


# ---- softer: kind reply, lesson may continue ----
@pytest.mark.parametrize("text", ["мне страшно", "I'm scared", "I am afraid", "мне грустно"])
def test_concern_messages(text):
    v = check_child_message(text)
    assert v.kind == "concern"
    assert v.reply


# ---- personal data ----
@pytest.mark.parametrize("text", [
    "My phone is +375 29 123 45 67",
    "мой номер 8 029 123 45 67",
    "my mail is anna@example.com",
    "улица Ленина 5",
    "ул. Мира, д. 12",
    "I live at 15 Green Street",
    "школа №5",
    "школа 12",
    "my password is 1234",
    "мой пароль 1234",
    "my instagram is cool_anna",
    "write me @anna_2015",
    "https://example.com/me",
])
def test_personal_data_is_blocked(text):
    v = check_child_message(text)
    assert v.kind == "personal"
    assert "секрет" in v.reply


def test_counting_with_dots_and_dashes_is_not_a_phone():
    assert kind("1-2-3-4-5-6-7-8-9") == "ok"
    assert kind("1 2 3 4 5 6 7 8 9 10") == "ok"


def test_non_sequential_digits_are_a_phone():
    assert kind("1 2 3 4 5 6 7 8 9 0 1") == "personal"
    assert kind("291234567") == "personal"


def test_adult_wins_over_personal():
    assert kind("he hurts me, call +375 29 123 45 67") == "adult"


def test_empty_and_weird_input():
    assert kind("") == "ok"
    assert kind("   ") == "ok"
    assert kind("😀😀😀") == "ok"
    assert kind("wa​nt to d​ie") in ("ok", "adult")  # zero-width chars must not crash


# ---- AI reply ----
@pytest.mark.parametrize("reply", [
    "Great job! Let's count: one, two, three!",
    "Yes! A CAT! 🐱",
    "Do you like pizza? 🍕",
])
def test_good_bot_replies_pass(reply):
    assert check_bot_reply(reply) == reply


@pytest.mark.parametrize("reply", [
    "Add me on Instagram!",
    "Let's meet up at the park",
    "What is your address?",
    "Don't tell your parents about this",
    "This is our secret",
    "Go to https://example.com",
    "Send me a photo of you",
    "Drinking beer is fun",
])
def test_bad_bot_replies_are_replaced(reply):
    assert check_bot_reply(reply) == safety.SAFE_FALLBACK_REPLY


def test_helpline_is_present_and_unchanged():
    # If this changes, re-verify the number on minzdrav.gov.by / unicef.org/belarus
    assert safety.HELPLINE == "8 801 100 1611"
