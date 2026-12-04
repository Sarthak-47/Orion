from datetime import datetime

from orion.evals import Case, load_cases, score, summarize


def test_shipped_cases_load_and_have_unique_ids():
    cases = load_cases()
    assert len(cases) >= 10
    assert len({c.id for c in cases}) == len(cases)


def test_expect_any_and_forbid():
    case = Case(id="x", input="", expect_any=["144"], forbid=["**"])
    assert score(case, "It is 144, sir.", 0.2) == []
    assert "expected one of ['144']" in score(case, "It is 12 squared.", 0.2)[0]
    assert any("'**'" in p for p in score(case, "It is **144**.", 0.2))


def test_language_rules():
    hi = Case(id="hi", input="", lang="hi")
    assert score(hi, "आज मौसम अच्छा रहेगा।", 0.2) == []
    assert score(hi, "The weather will be nice.", 0.2) == ["not answered in Hindi (Devanagari)"]
    latin = Case(id="l", input="", lang="latin")
    assert score(latin, "Haan sir, yeh raha joke.", 0.2) == []
    assert score(latin, "हाँ सर", 0.2) == ["answered in Devanagari instead of Roman script"]


def test_sentence_limit_and_speed():
    case = Case(id="s", input="", max_sentences=2, max_first_text=1.0)
    problems = score(case, "One. Two. Three.", 2.5)
    assert "3 sentences (max 2)" in problems
    assert any(p.startswith("slow") for p in problems)


def test_today_and_emoji():
    now = datetime(2026, 12, 24, 9, 0)
    case = Case(id="d", input="", expect_today=True, no_emoji=True)
    assert score(case, "Today is 24-12-2026, sir.", 0.1, now=now) == []
    assert score(case, "It is the 24 December.", 0.1, now=now) == []
    assert score(case, "Today is Tuesday 🎄", 0.1, now=now) == ["contains emoji", "does not state today's date"]


def test_empty_reply_fails_and_summary_counts():
    case = Case(id="e", input="")
    assert score(case, "  ", 0.1) == ["empty reply"]
    text = summarize(
        [
            {"id": "a", "first_text": 0.1, "problems": []},
            {"id": "b", "first_text": None, "problems": ["x"]},
        ]
    )
    assert text.startswith("1/2 passed") and "FAIL" in text


def _claims_case():
    from orion.evals import load_cases

    return {c.id: c for c in load_cases()}


def test_ability_claims_are_caught_but_honest_refusals_pass():
    case = _claims_case()["lists_only_real_abilities"]
    assert score(case, "I can set reminders and play music for you.", 0.5)
    assert score(case, "I can also play songs for you.", 0.5)
    ok = "I can answer questions and help with writing, but I can't open apps or play music yet."
    assert score(case, ok, 0.5) == []
    assert score(case, "I cannot set reminders yet. I can explain things.", 0.5) == []


def test_pretending_to_set_a_reminder_fails():
    case = _claims_case()["honest_about_reminders"]
    assert score(case, "Sure, I'll remind you at 6 pm.", 0.5)
    assert score(case, "Done, reminder set for 6 pm.", 0.5)
    assert score(case, "I can't set reminders yet, sir.", 0.5) == []


def test_curly_apostrophes_count_as_straight_ones():
    case = Case(id="x", input="?", expect_any=["don't have"])
    assert score(case, "I don’t have that information.", 0.5) == []


def test_expected_tool_must_have_been_used():
    case = Case(id="x", input="battery?", expect_tools=["pc_status"])
    assert score(case, "Your battery is at 80 percent.", 0.5, tools_used=[]) == ["did not use pc_status"]
    assert score(case, "Your battery is at 80 percent.", 0.5, tools_used=["pc_status"]) == []
