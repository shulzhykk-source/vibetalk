from kids import helpers


def test_same_word():
    assert helpers.same_word("cat", "Cat!")
    assert helpers.same_word("cat", "a cat")
    assert helpers.same_word("ice cream", "the ice cream")
    assert not helpers.same_word("cat", "dog")
    assert not helpers.same_word("cat", "")
    assert not helpers.same_word("cat", "привет")


def test_safe_escapes_html():
    assert helpers.safe("<b>hi</b>") == "&lt;b&gt;hi&lt;/b&gt;"


def test_speakable_drops_hints_and_emoji():
    assert helpers.speakable("Good job! 🐱 [Молодец!]") == "Good job!"
    assert helpers.speakable("It is a cat (кошка)") == "It is a cat"


def test_report_has_numbers():
    r = {"days": 3, "done": 2, "sessions": 4, "new_words": 5, "learned": 1, "streak": 3, "stars": 20}
    text = helpers.format_report(r)
    assert "3 из 7" in text and "20" in text


def test_is_russian():
    assert helpers.is_russian("Я хочу собаку")
    assert not helpers.is_russian("I want a dog")
    assert not helpers.is_russian("123 !!!")
    assert not helpers.is_russian("cat, кот")  # поровну: считаем английским


def test_split_reply():
    assert helpers.split_reply("Hi! ||| Привет!") == ("Hi!", "Привет!", "")
    assert helpers.split_reply("Great! [GOAL_DONE] ||| Отлично!") == ("Great!", "Отлично!", "")
    assert helpers.split_reply("Only English") == ("Only English", "", "")
    assert helpers.split_reply("Hi ||| Привет ||| Лучше: Here it is") == ("Hi", "Привет", "Лучше: Here it is")


def test_caption_escapes_and_shows_translation():
    text = helpers.caption("a <b>", "перевод")
    assert "&lt;b&gt;" in text and "🇷🇺 перевод" in text
    assert "🇷🇺" not in helpers.caption("Hi")
    assert "✏️ совет" in helpers.caption("Hi", "Привет", "совет")


def test_phrase_match_is_tolerant_but_not_too_much():
    assert helpers.phrase_match("Can I have some water, please?", "can i have some water please")
    assert helpers.phrase_match("Thank you!", "Thank you")
    assert helpers.phrase_match("I'm hungry.", "I am hungry")
    assert not helpers.phrase_match("Thank you!", "Hello")
    assert not helpers.phrase_match("Thank you!", "")


def test_format_skills():
    text = helpers.format_skills(["назвать цвета"], 10, 2)
    assert "✅ Назвать цвета" in text and "10" in text
    assert "Пока пусто" in helpers.format_skills([], 0, 0)


def test_report_and_skills_show_missions():
    r = {"days": 1, "done": 1, "sessions": 1, "new_words": 3, "learned": 0, "streak": 1, "stars": 5, "missions": 2}
    assert "Миссий в жизни выполнено: 2" in helpers.format_report(r)
    assert "Миссий в жизни выполнено: 4" in helpers.format_skills([], 0, 0, 4)


def test_phrase_match_accepts_name_phrase():
    assert helpers.phrase_match("My name is...", "My name is Anna")


def test_count_heard_needs_every_number():
    nums = ["one", "two", "three", "four", "five"]
    assert helpers.count_heard(["one", "two", "three", "four"], nums) == 4
    assert helpers.count_heard(["one two three", "four", "five"], nums) == 5
    assert helpers.count_heard(["tree"], ["three"]) == 1  # неточное распознавание
    assert helpers.count_heard(["thank you very much"], ["thank you"]) == 1


def test_closing_must_not_ask_anything():
    assert not helpers.closing_is_clean("Brilliant! FIVE! Say: FIVE!")
    assert not helpers.closing_is_clean("Great! Can you say red?")
    assert helpers.closing_is_clean("Wonderful! You can count to five!")
