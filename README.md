# Medical Documentation Compliance Checker

Checks clinical visit summaries against a set of documentation standards (`standards.json`) and writes one JSON compliance report per note.

It checks **documentation completeness and internal consistency only**. It never judges whether the medical care was right.

Claude reads each note and makes the judgment calls. Plain Python does everything that can be checked without judgment: it verifies every quote, enforces the rules and computes the overall status.

## Results on the six sample notes

| Note | Overall | Why |
|---|---|---|
| VISIT_001 | `compliant` | Everything present; medication standard (S08) not applicable |
| VISIT_002 | `non_compliant` | S10 contradictions: "for two days" vs "since yesterday", and "start treatment after results" vs "Nitrofurantoin prescribed"; S08 partial (no dose or frequency) |
| VISIT_003 | `non_compliant` | History, allergies, examination and follow-up missing (S03, S04, S05, S09) |
| VISIT_004 | `non_compliant` | S10 contradiction: "reports fever … and chills" vs "denies fever and chills" |
| VISIT_005 | `compliant` | Headings renamed ("Reason for visit", "Impression"), but nothing missing |
| VISIT_006 | `non_compliant` | Allergy status "not recorded" (S04); plan and follow-up only partial (S07, S09) |

The full reports are in [`outputs/`](outputs/): one `VISIT_00X.json` per note, plus all of them together in `all_results.json`.

A second full run gave the same overall status for all six notes. Only one per-standard call changed: VISIT_002 S05 moved between `compliant` and `partially_compliant` because of the ambiguous line "No costovertebral angle tenderness documented".

## Quick start

Requires Python 3.10+.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

**Option A: Claude API key (default backend)**

```bash
export ANTHROPIC_API_KEY=...
.venv/bin/python checker.py visit_summaries/                 # whole folder
.venv/bin/python checker.py visit_summaries/VISIT_004.md     # one note
```

**Option B: Claude login, no API key** (for example a Claude Enterprise seat, using the Claude Agent SDK)

```bash
.venv/lib/python3.*/site-packages/claude_agent_sdk/_bundled/claude auth login   # once
.venv/bin/python checker.py visit_summaries/ --backend claude-code
```

On this backend the model gets no tools and runs from an empty temp folder, with no local settings or memory. The reports in `outputs/` were produced with Option B; six notes took about 55 seconds.

**Options**

```
checker.py INPUT [--standards standards.json] [--out outputs] [--backend {api,claude-code}]
```

The exit code is non-zero if any note fails. One bad note does not stop the rest of the batch.

## Repository layout

```
checker.py          CLI: loads notes, calls Claude, validates, retries, writes reports
prompt.py           System prompt, per-note message, retry message, JSON output schema
rules.py            Deterministic layer: quote verification, structural rules, overall status
standards.json      The ten documentation standards (S01–S10)
visit_summaries/    The six sample notes
outputs/            Generated reports (VISIT_001–006.json, all_results.json)
tests/              Offline unit tests and acceptance tests on the reports
```

## How it works: AI only where judgment is needed

| Step | Done by | File |
|---|---|---|
| Read notes and standards; the file name becomes the document id | Python | `checker.py` |
| Decide each standard's status, pick supporting quotes, explain | **Claude** (one call per note) | `prompt.py` |
| Lock the reply to exact labels and valid JSON | Structured output (JSON schema) | `prompt.py` |
| Check that every quote appears verbatim in the note | Python | `rules.py` |
| Enforce structural rules: all 10 standards present, S10 binary with both quotes, N/A only on S08, `compliant` needs a quote | Python | `rules.py` |
| Retry once with the exact problems fed back; fail loudly if still invalid | Python | `checker.py` |
| Compute the overall status | Python | `rules.py` |

- **One call per note**, not one per standard, so the model sees the whole note. The consistency check (S10) needs that.
- **No unverified quote reaches a report.** A bad answer is either fixed on retry or the note is reported as failed.
- **The overall status is never left to the model.** It is computed from the per-standard results by a fixed rule.

## End-to-end flow: from input to report

Running `python checker.py visit_summaries/ --backend claude-code` goes through these steps:

```
visit_summaries/*.md  +  standards.json
        │
        ▼
checker.main()                          parse the command line, load standards.json, pick the backend
        │   make_api_asker()            ─┐ build the function that talks to Claude:
        │   make_claude_code_asker()    ─┘ API key (Option A) or Claude login (Option B)
        ▼
checker.load_documents()                list the .md / .txt notes to check (one file or a whole folder)
        │
        ▼   for each note ─────────────────────────────────────────────────────────────┐
checker.assess()                                                                       │
        │   prompt.build_user_message()   standards + the note → the question for Claude
        │   prompt.output_schema()        the exact JSON shape Claude must answer in
        ▼                                                                              │
   ask()  ──►  Claude  (prompt.SYSTEM_PROMPT)  ──►  10 results: status, quotes, explanation
        │                                                                              │
        ▼                                                                              │
rules.validate()                         every quote verbatim (rules.quote_in_source)? │
        │                                all 10 standards? S10 binary? N/A only on S08?│
        ├── problems found ──► prompt.build_retry_message() ──► ask() once more        │
        │                       still broken ──► note reported as FAILED, batch goes on│
        ▼ valid                                                                        │
rules.overall_status()                   fixed rule → compliant / partially / non      │
        │                                                                              │
        ▼                                                                              │
outputs/VISIT_00X.json                   one report per note  ◄────────────────────────┘
        │
        ▼
outputs/all_results.json                 every successful report in one file
exit code ≠ 0 if any note failed
```

Claude is called only at the `ask()` step. Every other step is plain Python and gives the same result every time.

**In plain words:** each note goes in as text and comes out as a checked report. Claude does only the judging. Python does every other step and checks Claude's work.

1. **Read the inputs:** Python loads the 10 rules and the notes, one note at a time.
2. **Ask Claude:** Python sends the rules and one note, and Claude answers on a fixed form.
3. **Claude's answer:** for each of the 10 rules, Claude gives a pass, partial, fail or doesn't-apply verdict, quotes from the note as proof, and a one-line reason.
4. **Python checks the answer:**
   - Is every quote really in the note, word for word?
   - Are all 10 rules answered?
   - Did the answer break any rule of the format?
5. **If something's wrong:** Python tells Claude exactly what broke and asks once more. If it's still wrong, that note is marked failed and the other notes carry on.
6. **Overall verdict:** Python works out pass, partial or fail with a fixed rule. Claude never decides this.
7. **Write the output:** one report file per note, plus a single file with all of them.

**Why this split:** Claude handles reading and judgment. Python handles anything checkable, so a made-up quote or a wrong label can't reach a report.

## Function reference

**`checker.py`: the command-line runner**

| Function | What it does |
|---|---|
| `main()` | Reads the command line, loads the standards, checks every note, and writes the reports. |
| `load_documents(path)` | Returns the note files to check: the one file given, or every `.md`/`.txt` file in a folder. |
| `make_api_asker()` | Builds the function that sends a note to Claude using an API key (Option A). |
| `make_claude_code_asker()` | Builds the function that sends a note to Claude using your Claude login, with no tools and no local files (Option B). |
| `run(prompt, standard_ids)` *(inside `make_claude_code_asker`)* | Runs one locked-down Claude session in an empty temp folder and returns its final answer. |
| `ask(messages, standard_ids)` *(one per backend)* | Sends the conversation to Claude and returns its 10 results, plus its reply for a possible retry. |
| `assess(ask, doc, standards)` | Checks one note from start to finish: asks Claude, validates, retries once if needed, and builds the report. |

**`prompt.py`: everything Claude is told**

| Function / constant | What it does |
|---|---|
| `SYSTEM_PROMPT` | The standing instructions: what each label means, how to read the note, and how to quote evidence. |
| `build_user_message(doc_id, text, standards)` | Combines the standards and one note into the question sent to Claude. |
| `build_retry_message(problems)` | Tells Claude exactly which rules its answer broke and asks for a corrected answer. |
| `output_schema(standard_ids)` | Defines the exact JSON shape Claude must answer in, so it can't invent labels or fields. |

**`rules.py`: the checks that need no AI**

| Function | What it does |
|---|---|
| `normalise(text)` | Lowercases text, collapses spaces, and turns curly quotes and long dashes into plain ones, so quotes compare fairly. |
| `quote_in_source(quote, source)` | Returns true only if the quote appears word for word in the note. |
| `validate(results, standards, source)` | Lists every rule Claude's answer breaks. An empty list means the answer is valid. |
| `overall_status(results, standards)` | Combines the 10 per-standard results into one overall status, using the fixed rule. |

**`tests/test_rules.py`: offline tests of `rules.py`**

| Function | What it does |
|---|---|
| `result(sid, status, evidence)` | Makes one fake per-standard result for a test. |
| `all_compliant()` | Makes a full set of 10 fake results, all compliant. |
| `with_status(sid, status)` | The same full set, with one standard's status changed. |
| `test_exact_quote_found` | A real quote from the note is accepted. |
| `test_quote_tolerates_symbols_case_and_spacing` | Different case and extra spaces don't make a real quote fail. |
| `test_paraphrase_rejected` | A reworded quote is rejected. |
| `test_empty_quote_rejected` | A blank quote is rejected. |
| `test_all_compliant_is_compliant` | All compliant gives an overall `compliant`. |
| `test_not_applicable_is_ignored` | A "doesn't apply" result doesn't lower the overall status. |
| `test_partial_gives_partial` | One partial result gives an overall `partially_compliant`. |
| `test_mandatory_failure_gives_non_compliant` | One failed mandatory standard gives an overall `non_compliant`. |
| `test_contradiction_gives_non_compliant` | A contradiction (S10) gives an overall `non_compliant`. |
| `test_optional_failure_gives_partial` | A failed optional standard (S08) gives an overall `partially_compliant`. |
| `test_valid_answer_has_no_problems` | A correct answer passes validation with no problems. |
| `test_rule_breaks_are_caught` | Each kind of broken answer is caught: missing standard, made-up quote, compliant with no quote, N/A in the wrong place, S10 not binary, S10 with one quote. |

**`tests/test_outputs.py`: acceptance tests on the generated reports**

| Function | What it does |
|---|---|
| `report(doc_id)` | Loads one generated report from `outputs/`. |
| `test_overall` | Each note's overall status matches what we expect. |
| `test_key_standard` | The key per-standard calls match what we expect (for example, VISIT_004 S10 is `non_compliant`). |
| `test_every_quote_is_verbatim` | Every quote in every report really appears in its note. |

## Output format

```json
{
  "document_id": "VISIT_004",
  "source_file": "visit_summaries/VISIT_004.md",
  "overall_status": "non_compliant",
  "results": [
    {
      "standard_id": "S10",
      "status": "non_compliant",
      "evidence": [
        "Patient reports fever up to 38.5 °C since yesterday and chills.",
        "Review of systems: Patient denies fever and chills."
      ],
      "explanation": "The history says the patient reports fever and chills, but the review of systems says the patient denies them."
    }
  ]
}
```

- `status` per standard: `compliant`, `partially_compliant`, `non_compliant` or `not_applicable`.
- `overall_status`: `compliant`, `partially_compliant` or `non_compliant`.
- `evidence`: a list of exact excerpts from the note, or `null` when nothing in the note supports the decision.

## Assumptions and gray areas

1. **Evidence** is a list of exact excerpts, or `null`. A list lets S10 carry both conflicting statements without a special case.
2. **Overall status.** `not_applicable` results are ignored. Any mandatory standard that is `non_compliant` makes the note `non_compliant`. S10 is mandatory, so a contradiction always fails the note. Otherwise, any `partially_compliant` result makes the note `partially_compliant`. The assignment's rule does not cover one case: the **optional** standard (S08) being `non_compliant`. That also gives `partially_compliant`.
3. **S08 medication** needs the name, the dose, and the frequency or duration. Route is needed only when it isn't obvious. No local standard was supplied, so the stricter reading is used. A named drug with no dose is `partially_compliant`.
4. **`not_applicable`** is allowed only for S08, when no medication is prescribed. Every other standard accepts an explicit "none" statement, so if the note says nothing the result is `non_compliant`, not N/A.
5. **"Not recorded" or "Not documented"** counts as absent.
6. **S05 examination.** "No exam performed", with a reason, is `compliant`, as the standard allows.
7. **S10 consistency** flags only material conflicts of fact and never decides which statement is true. Differences in wording, or statements about different things, are not contradictions. For example, "no known *drug* allergies" next to a history of hay fever is not a conflict.
8. **Quote matching** ignores case, whitespace, curly quotes and dash styles, and is otherwise exact. Paraphrases fail.
9. **S10 evidence** may hold more than two quotes when a note has more than one conflict (VISIT_002 has two).
10. **Model:** `claude-opus-5-5`. The API backend uses effort `medium`, with server-side refusal fallback: if a safety filter declines, the note is rerun on a fallback model instead of failing. The Claude-login backend has no such fallback, so a decline is reported as a failed note.

## Tests

```bash
.venv/bin/python -m pytest -q
```

- `tests/test_rules.py` covers the quote check, the structural rules and the overall-status rule. It makes no API calls.
- `tests/test_outputs.py` runs acceptance checks on the six generated reports: the expected overall status, the key per-standard calls, and that every quote is verbatim. It is skipped until `checker.py` has been run.
