from datetime import date

from kids import srs

D = date(2026, 12, 4)


def test_correct_moves_up_and_waits_longer():
    box, due = srs.next_state(0, True, D)
    assert box == 1 and due == date(2026, 12, 6)


def test_wrong_goes_back_to_start():
    box, due = srs.next_state(4, False, D)
    assert box == 0 and due == date(2026, 12, 5)


def test_box_never_exceeds_max():
    box, _ = srs.next_state(srs.MAX_BOX, True, D)
    assert box == srs.MAX_BOX


def test_bad_box_is_clamped():
    assert srs.next_state(-3, True, D)[0] == 1
    assert srs.next_state(99, False, D)[0] == 0


def test_is_due():
    assert srs.is_due(D, D) and srs.is_due(date(2026, 12, 1), D)
    assert not srs.is_due(date(2026, 12, 5), D)


def test_learned():
    assert srs.is_learned(srs.MAX_BOX) and not srs.is_learned(2)
