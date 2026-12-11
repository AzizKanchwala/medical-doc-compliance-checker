"""Acceptance test on the generated reports (run checker.py first).

Checks the overall results we expect for the six sample notes, plus the key per-standard calls.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
sys.path.insert(0, str(ROOT))

from rules import quote_in_source  # noqa: E402

pytestmark = pytest.mark.skipif(not (OUT / "all_results.json").exists(), reason="run checker.py first")

EXPECTED_OVERALL = {
    "VISIT_001": {"compliant"},
    "VISIT_002": {"partially_compliant", "non_compliant"},  # non_compliant if S10 flags a conflict (it does)
    "VISIT_003": {"non_compliant"},
    "VISIT_004": {"non_compliant"},
    "VISIT_005": {"compliant"},
    "VISIT_006": {"non_compliant"},
}

EXPECTED_STANDARD = [
    ("VISIT_001", "S08", {"not_applicable"}),
    ("VISIT_002", "S08", {"partially_compliant"}),
    ("VISIT_003", "S04", {"non_compliant"}),
    ("VISIT_003", "S09", {"non_compliant"}),
    ("VISIT_004", "S10", {"non_compliant"}),
    ("VISIT_005", "S06", {"compliant"}),
    ("VISIT_006", "S04", {"non_compliant"}),
    # "Follow-up: Not documented", but the plan says "advised to contact the clinic":
    # a "how" with no "when", so partial is a defensible reading.
    ("VISIT_006", "S09", {"non_compliant", "partially_compliant"}),
]


def report(doc_id):
    return json.loads((OUT / f"{doc_id}.json").read_text())


@pytest.mark.parametrize("doc_id, allowed", EXPECTED_OVERALL.items())
def test_overall(doc_id, allowed):
    assert report(doc_id)["overall_status"] in allowed


@pytest.mark.parametrize("doc_id, sid, allowed", EXPECTED_STANDARD)
def test_key_standard(doc_id, sid, allowed):
    r = next(r for r in report(doc_id)["results"] if r["standard_id"] == sid)
    assert r["status"] in allowed, r["explanation"]


@pytest.mark.parametrize("doc_id", EXPECTED_OVERALL)
def test_every_quote_is_verbatim(doc_id):
    rep = report(doc_id)
    text = (ROOT / rep["source_file"]).read_text()  # works for relative and absolute paths
    for r in rep["results"]:
        for q in r["evidence"] or []:
            assert quote_in_source(q, text), (r["standard_id"], q)
