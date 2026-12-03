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
