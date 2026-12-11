"""Deterministic rules: no AI in this file.

- normalise text and verify that every quote really appears in the note
- check the AI's answer obeys the assessment's structural rules
- compute the overall status from the per-standard results
"""
from __future__ import annotations

import re
import unicodedata

STATUSES = ("compliant", "partially_compliant", "non_compliant", "not_applicable")
CONSISTENCY_ID = "S10"          # binary: compliant / non_compliant only
NOT_APPLICABLE_ALLOWED = {"S08"}  # only medication can "not apply"

_QUOTE_MAP = str.maketrans({
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "–": "-", "—": "-", " ": " ",
})


def normalise(text: str) -> str:
    """Make the substring check robust to curly quotes, dashes, unicode forms
    and whitespace, without loosening it to fuzzy matching."""
    text = unicodedata.normalize("NFKC", text).translate(_QUOTE_MAP)
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_in_source(quote: str, source: str) -> bool:
    q = normalise(quote).strip(" .\"'")
    return bool(q) and q in normalise(source)


def validate(results: list[dict], standards: list[dict], source: str) -> list[str]:
    """Return a list of human-readable problems; empty list means the answer is valid."""
    problems: list[str] = []
    expected = [s["standard_id"] for s in standards]
    got = [r["standard_id"] for r in results]
    if sorted(got) != sorted(expected):
        problems.append(f"Expected exactly one result for each of {expected}, got {got}.")

    for r in results:
        sid, status, evidence = r["standard_id"], r["status"], r["evidence"]
        if status not in STATUSES:
            problems.append(f"{sid}: invalid status '{status}'.")
            continue
        if evidence is not None and len(evidence) == 0:
            problems.append(f"{sid}: use null, not an empty list, when there is no evidence.")
        for q in evidence or []:
            if not quote_in_source(q, source):
                problems.append(f"{sid}: quote not found verbatim in the note: {q!r}")
        if status == "compliant" and sid != CONSISTENCY_ID and not evidence:
            problems.append(f"{sid}: 'compliant' needs a supporting quote.")
        if status == "not_applicable" and sid not in NOT_APPLICABLE_ALLOWED:
            problems.append(f"{sid}: 'not_applicable' is only allowed for {sorted(NOT_APPLICABLE_ALLOWED)}.")
        if sid == CONSISTENCY_ID:
            if status not in ("compliant", "non_compliant"):
                problems.append(f"{sid}: must be 'compliant' or 'non_compliant'.")
            if status == "non_compliant" and len(evidence or []) < 2:
                problems.append(f"{sid}: a contradiction must quote both conflicting statements.")
    return problems


def overall_status(results: list[dict], standards: list[dict]) -> str:
    """Overall rule (from the assignment, with its one gap filled):
    - not_applicable results are ignored
    - any mandatory non_compliant (S10 is mandatory)          -> non_compliant
    - any partially_compliant, or an optional non_compliant   -> partially_compliant
    - otherwise                                               -> compliant
    """
    mandatory = {s["standard_id"]: s["mandatory"] for s in standards}
    applicable = [r for r in results if r["status"] != "not_applicable"]
    if any(r["status"] == "non_compliant" and mandatory[r["standard_id"]] for r in applicable):
        return "non_compliant"
    if any(r["status"] in ("partially_compliant", "non_compliant") for r in applicable):
        return "partially_compliant"
    return "compliant"
