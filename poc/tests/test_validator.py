from app.assistant.validator import extract_numbers, validate

PASSAGES = {
    1: "Students on a probation status are not permitted to register for more than 12 Credit Hours per semester.",
    2: "To qualify for graduation, students must achieve an overall CGPA of at least 2.0000.",
}
RETRIEVED = [1, 2]


def test_numbers_extraction_is_normalised():
    vals = {v for _, v in extract_numbers("GPA 3.50, 1,200 students, 25%, 2025.")}
    assert {3.5, 1200.0, 25.0, 2025.0} <= vals


def test_valid_answer_passes():
    res = validate("Students on probation may register for more than 12 Credit Hours per semester.".replace("may", "are not permitted to"),
                   [1], RETRIEVED, PASSAGES)
    assert res.ok, res.errors


def test_number_not_in_cited_passage_fails():
    res = validate("Students on probation may register for a maximum of 15 Credit Hours.", [1], RETRIEVED, PASSAGES)
    assert not res.ok
    assert "15" in res.bad_numbers


def test_number_in_uncited_passage_is_not_accepted():
    # 2.0000 appears in passage 2 but only passage 1 is cited
    res = validate("Students on probation may register for more than 12 Credit Hours and need a 2.0000 CGPA.", [1], RETRIEVED, PASSAGES)
    assert not res.ok
    assert "2.0000" in res.bad_numbers


def test_citation_not_retrieved_fails():
    res = validate("Students on probation are not permitted to register for more than 12 Credit Hours.", [3], RETRIEVED, PASSAGES)
    assert not res.ok
    assert res.bad_citations == [3]


def test_answer_without_citation_fails():
    res = validate("Students on probation are not permitted to register for more than 12 Credit Hours.", [], RETRIEVED, PASSAGES)
    assert not res.ok
    assert any("no citation" in e for e in res.errors)


def test_facts_text_is_allowed_for_personal_questions():
    res = validate("Your GPA is 3.25 and you have 12 credits left.", [1], RETRIEVED, PASSAGES,
                   facts_text='{"cumulativeGpa": 3.25, "remainingCredits": 12}')
    assert res.ok, res.errors
