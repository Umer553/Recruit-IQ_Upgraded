"""JD -> requirements parsing (bugs found while building the golden set)."""

from __future__ import annotations

from recruitiq.requirements import parse_requirements


def _kinds(jd: str) -> dict[tuple[str, ...], str]:
    return {tuple(r.options): r.kind for r in parse_requirements(jd).skills}


def test_company_description_is_not_a_requirement():
    jd = ("HR Generalist\n\nJoin a 400-person logistics company as our HR Generalist.\n\n"
          "Requirements\n- Recruitment and onboarding\n- Payroll coordination\n")
    kinds = _kinds(jd)
    assert ("logistics",) not in kinds
    assert kinds[("recruitment",)] == "must" and kinds[("payroll",)] == "must"


def test_without_requirement_headers_every_line_counts():
    kinds = _kinds("We need someone strong in Python and SQL who can use Docker.")
    assert {("python",), ("sql",), ("docker",)} <= set(kinds)


def test_or_another_forms_one_requirement():
    jd = "Requirements\n- SAP or another ERP\n- Payroll\n"
    assert ("sap", "erp") in _kinds(jd)


def test_parenthetical_preference_only_affects_its_own_skills():
    jd = "Requirements:\n- BLS (ACLS preferred)\n- Patient care\n"
    kinds = _kinds(jd)
    assert kinds[("bls",)] == "must"
    assert kinds[("acls",)] == "nice"


def test_inline_plus_marks_the_whole_line_nice():
    jd = "Requirements:\n- SQL\n- Tableau is a plus\n"
    kinds = _kinds(jd)
    assert kinds[("sql",)] == "must" and kinds[("tableau",)] == "nice"
