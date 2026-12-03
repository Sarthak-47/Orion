from orion.audio.stt import pick_language

ALLOWED = ("en", "hi")


def test_urdu_counts_as_hindi():
    assert pick_language([("ur", 0.6), ("en", 0.3), ("hi", 0.1)], ALLOWED) == "hi"


def test_english_wins_when_most_likely():
    assert pick_language([("en", 0.7), ("hi", 0.2), ("ur", 0.05)], ALLOWED) == "en"


def test_other_languages_are_ignored():
    assert pick_language([("es", 0.9), ("en", 0.06), ("hi", 0.04)], ALLOWED) == "en"


def test_urdu_stays_urdu_if_allowed():
    assert pick_language([("ur", 0.6), ("hi", 0.3)], ("en", "hi", "ur")) == "ur"
