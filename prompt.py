"""The only AI-facing part: instructions and the locked output shape."""
from __future__ import annotations

import json

SYSTEM_PROMPT = """You are a documentation-quality reviewer. You check whether a medical \
visit summary contains the information required by a set of documentation standards.

Scope:
- Judge documentation completeness and internal consistency only.
- Never judge whether a diagnosis, test, or treatment is medically correct, and never give clinical advice.

For every standard, return exactly one status:
- compliant: the required information is adequately documented.
- partially_compliant: some relevant information is present, but an important required detail is missing or unclear.
- non_compliant: the required information is absent, or a material issue is identified.
- not_applicable: the requirement does not apply to this visit. Use this only for S08 when no medication is prescribed or changed.

Reading rules:
- Section headings do not matter. Judge by meaning ("Impression" is an assessment, "Review advice" is follow-up).
- A section that says the information was "not recorded", "not documented", or similar counts as absent.
- An explicit "none" / "no known ..." / "no relevant history" statement satisfies a standard where the requirement allows it.
- S05: if the note states that no examination was performed and gives a reason, that is compliant.
- S08: a prescribed or changed medication needs its name, dose, and frequency or duration; route only when it is not obvious. A medication named without these details is partially_compliant.
- S10: compliant if there is no material contradiction between statements; non_compliant if there is one. \
Only flag real conflicts of fact, not wording differences or statements about different things. \
Quote both conflicting statements and do not decide which one is true.

Evidence rules:
- evidence is a list of short exact excerpts copied character-for-character from the note, or null.
- Never paraphrase, merge, or tidy a quote. Never cite anything that is not in the note.
- If the information is missing, set evidence to null and say in the explanation what is missing.
- For S10 with no contradiction, evidence is null.
- explanation is one or two plain sentences."""


def build_user_message(doc_id: str, text: str, standards: list[dict]) -> str:
    return (
        f"Standards:\n{json.dumps(standards, indent=2)}\n\n"
        f"Visit summary (document id: {doc_id}):\n<note>\n{text}\n</note>\n\n"
        "Assess the note against every standard."
    )


def build_retry_message(problems: list[str]) -> str:
    return (
        "Your answer broke these rules:\n- " + "\n- ".join(problems)
        + "\n\nReturn the full corrected assessment. Every quote must be copied exactly from the note."
    )


def output_schema(standard_ids: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "standard_id": {"type": "string", "enum": standard_ids},
                        "status": {"type": "string", "enum": [
                            "compliant", "partially_compliant", "non_compliant", "not_applicable"]},
                        "evidence": {"anyOf": [
                            {"type": "array", "items": {"type": "string"}},
                            {"type": "null"}]},
                        "explanation": {"type": "string"},
                    },
                    "required": ["standard_id", "status", "evidence", "explanation"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["results"],
        "additionalProperties": False,
    }
