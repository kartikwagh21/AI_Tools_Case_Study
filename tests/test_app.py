"""
Offline unit tests for ThesisTrail (prompts, quote check, verifier, JSON gate & rubric).
Run: uv run pytest -v
"""

from unittest.mock import patch

from core.prompts import PROMPTS, build_citation_audit_prompt, build_prompt
from core.experiments import parse_summary, score_summary
from core.verifier import audit_citation, authors_match, is_too_vague, quote_exists_in_text

SAMPLE_PAPER = {
    "paper_id": "P99",
    "title": "Time Management and Student Productivity",
    "authors": ["Priya Nair", "Rahul Mehta"],
    "year": 2023,
    "license": "CC-BY",
    "abstract": "Students often delay tasks. Weekly time-blocking raised assignment completion by 22% over 12 weeks.",
    "full_text": "Title: Time Management and Student Productivity\nAbstract:\nStudents often delay tasks. Weekly time-blocking raised assignment completion by 22% over 12 weeks.",
    "references": [{"title": "Self-regulated learning and time management", "authors": ["B. J. Zimmerman"], "year": 2002}],
}


def test_prompts_replace_all_placeholders():
    for ver in PROMPTS:
        rendered = build_prompt(ver, SAMPLE_PAPER)
        assert "[PAPER_TEXT]" not in rendered
        assert "[PAPER_TITLE]" not in rendered
        assert SAMPLE_PAPER["title"] in rendered

    audit_prompt = build_citation_audit_prompt("Paper X", ["A. Author"], 2024, "Quote", "Source")
    assert "[CITED_TITLE]" not in audit_prompt and "Paper X" in audit_prompt


def test_quote_check_handles_smart_quotes_and_rejects_fakes():
    assert quote_exists_in_text("“Weekly time-blocking raised assignment completion by 22%”", SAMPLE_PAPER["full_text"]) is True
    assert quote_exists_in_text("Students tripled their GPA overnight", SAMPLE_PAPER["full_text"]) is False


def test_author_and_vague_gates():
    assert authors_match(["P. Nair"], ["Priya Nair", "Rahul Mehta"]) is True
    assert authors_match(["John Doe"], ["Priya Nair", "Rahul Mehta"]) is False
    assert is_too_vague("Study on Productivity", [], None, None) is True
    assert is_too_vague("Time Management and Student Productivity", ["Priya Nair"], 2023, None) is False


def test_verifier_returns_all_four_verdicts():
    fake_match = {"source": "Crossref", "title": SAMPLE_PAPER["title"], "authors": SAMPLE_PAPER["authors"], "year": 2023, "url": "https://doi.org/1"}
    with patch("core.verifier.search_crossref", side_effect=[(fake_match, True), (fake_match, True), (None, True)]), patch(
        "core.verifier.search_europepmc", return_value=(None, True)
    ):
        ok_res = audit_citation({"case_id": "1", "source_paper_id": "P99", "cited_title": SAMPLE_PAPER["title"], "cited_authors": ["P. Nair"], "cited_year": 2023, "claimed_quote": "Weekly time-blocking raised assignment completion by 22%"}, {"P99": SAMPLE_PAPER["full_text"]})
        partly_res = audit_citation({"case_id": "2", "source_paper_id": "P99", "cited_title": SAMPLE_PAPER["title"], "cited_authors": ["Fake Person"], "cited_year": 2023})
        wrong_res = audit_citation({"case_id": "3", "source_paper_id": "P99", "cited_title": "Quantum Pomodoro Hyper Study Schedules", "cited_authors": ["X. Y"], "cited_year": 2024})
        unver_res = audit_citation({"case_id": "4", "source_paper_id": "P99", "cited_title": "Study on Productivity", "cited_authors": [], "cited_year": None})

    assert ok_res["verdict"] == "Correct"
    assert partly_res["verdict"] == "Partly correct"
    assert wrong_res["verdict"] == "Wrong"
    assert unver_res["verdict"] == "Unverifiable"


def test_json_validation_gate_and_25pt_rubric():
    fenced = """```json
    {
      "paper_id": "P99",
      "research_question": "Does time-blocking improve student coursework completion?",
      "methodology": "A 12-week study tracking undergraduate completion rates.",
      "key_findings": [
        {"claim": "Time-blocking boosted assignment completion.", "evidence_quote": "Weekly time-blocking raised assignment completion by 22% over 12 weeks.", "section_hint": "Abstract"},
        {"claim": "Procrastination is common among learners.", "evidence_quote": "Students often delay tasks.", "section_hint": "Abstract"}
      ],
      "limitations": "Not explicitly stated in provided excerpt.",
      "citations_mentioned": [{"title": "Self-regulated learning and time management", "authors": ["B. J. Zimmerman"], "year": 2002}],
      "paraphrased_takeaway": "Structured weekly scheduling helps undergraduates finish coursework reliably without relying on last-minute cramming."
    }
    ```"""
    summary, json_ok, err = parse_summary(fenced, "P99")
    assert json_ok is True and err is None and summary is not None
    for f in summary.key_findings:
        f.quote_verified = quote_exists_in_text(f.evidence_quote, SAMPLE_PAPER["full_text"])
    rubric = score_summary(SAMPLE_PAPER, fenced, summary, json_ok)
    assert rubric["total_score"] == 25
