"""Tests for the deterministic layer. No API calls."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rules import overall_status, quote_in_source, validate  # noqa: E402

STANDARDS = json.loads((ROOT / "standards.json").read_text())["standards"]
NOTE_004 = (ROOT / "visit_summaries" / "VISIT_004.md").read_text()


def result(sid, status="compliant", evidence=("x",)):
    return {"standard_id": sid, "status": status,
            "evidence": list(evidence) if evidence else None, "explanation": "."}


def all_compliant():
    return [result(s["standard_id"]) for s in STANDARDS]


def with_status(sid, status):
    return [result(r["standard_id"], status) if r["standard_id"] == sid else r for r in all_compliant()]


# --- quote check ------------------------------------------------------------

def test_exact_quote_found():
    assert quote_in_source("Patient denies fever and chills.", NOTE_004)


def test_quote_tolerates_symbols_case_and_spacing():
    assert quote_in_source("temperature  38.2 °C", NOTE_004)


def test_paraphrase_rejected():
    assert not quote_in_source("Patient has no fever", NOTE_004)


def test_empty_quote_rejected():
    assert not quote_in_source("  ", NOTE_004)


# --- overall status ---------------------------------------------------------

def test_all_compliant_is_compliant():
    assert overall_status(all_compliant(), STANDARDS) == "compliant"


def test_not_applicable_is_ignored():
    assert overall_status(with_status("S08", "not_applicable"), STANDARDS) == "compliant"


def test_partial_gives_partial():
    assert overall_status(with_status("S07", "partially_compliant"), STANDARDS) == "partially_compliant"


def test_mandatory_failure_gives_non_compliant():
    assert overall_status(with_status("S04", "non_compliant"), STANDARDS) == "non_compliant"


def test_contradiction_gives_non_compliant():
    assert overall_status(with_status("S10", "non_compliant"), STANDARDS) == "non_compliant"


def test_optional_failure_gives_partial():
    # The gap in the assignment's rule: optional S08 non_compliant, all else compliant.
    assert overall_status(with_status("S08", "non_compliant"), STANDARDS) == "partially_compliant"


# --- structural validation --------------------------------------------------

def test_valid_answer_has_no_problems():
    results = [result(s["standard_id"], evidence=["Asthma."]) for s in STANDARDS]
    results[-1] = result("S10", "compliant", evidence=None)
    assert validate(results, STANDARDS, NOTE_004) == []


@pytest.mark.parametrize("mutate, expected", [
    (lambda r: r.pop(), "Expected exactly one result"),
    (lambda r: r.__setitem__(0, result("S01", evidence=["made-up text"])), "not found verbatim"),
    (lambda r: r.__setitem__(0, result("S01", evidence=None)), "needs a supporting quote"),
    (lambda r: r.__setitem__(3, result("S04", "not_applicable", None)), "only allowed"),
    (lambda r: r.__setitem__(9, result("S10", "partially_compliant", None)), "must be 'compliant' or"),
    (lambda r: r.__setitem__(9, result("S10", "non_compliant", ["Asthma."])), "both conflicting"),
])
def test_rule_breaks_are_caught(mutate, expected):
    results = [result(s["standard_id"], evidence=["Asthma."]) for s in STANDARDS]
    results[-1] = result("S10", "compliant", evidence=None)
    mutate(results)
    assert any(expected in p for p in validate(results, STANDARDS, NOTE_004))
