"""Medical documentation compliance checker.

Usage:
    python checker.py visit_summaries/                          # API key (default)
    python checker.py visit_summaries/ --backend claude-code    # your Claude login, no key
    python checker.py visit_summaries/VISIT_004.md --standards standards.json --out outputs
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path
from typing import Callable

from prompt import SYSTEM_PROMPT, build_retry_message, build_user_message, output_schema
from rules import overall_status, validate

MODEL = "claude-opus-5-5"
MAX_ATTEMPTS = 2  # first try + one retry with the exact problems fed back

# An "asker" takes the conversation so far and returns (results, assistant_turn).
Asker = Callable[[list, list], tuple]


def load_documents(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    docs = sorted(p for p in path.iterdir() if p.suffix.lower() in (".md", ".txt"))
    if not docs:
        sys.exit(f"No .md or .txt files found in {path}")
    return docs


def make_api_asker() -> Asker:
    """Claude API with an API key (ANTHROPIC_API_KEY or `ant auth login`)."""
    import anthropic
    client = anthropic.Anthropic()

    def ask(messages: list[dict], standard_ids: list[str]) -> tuple[list[dict], dict]:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=messages,
            output_config={
                "effort": "medium",
                "format": {"type": "json_schema", "schema": output_schema(standard_ids)},
            },
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # if a safety filter declines, the API reruns on a fallback model
        )
        if response.stop_reason == "refusal":
            raise RuntimeError("The model declined to assess this note.")
        if response.stop_reason == "max_tokens":
            raise RuntimeError("The model's answer was cut off (max_tokens).")
        text = next(b.text for b in response.content if b.type == "text")
        # Echo the assistant turn back unchanged (thinking blocks included) if we need a retry.
        return json.loads(text)["results"], {"role": "assistant", "content": response.content}

    return ask


def make_claude_code_asker() -> Asker:
    """Claude Code login (e.g. an enterprise seat) via the Claude Agent SDK; no API key."""
    from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

    async def run(prompt: str, standard_ids: list[str]) -> ResultMessage | None:
        # Empty temp dir + no setting sources: the model sees no local files, settings or memory.
        with tempfile.TemporaryDirectory() as cwd:
            options = ClaudeAgentOptions(
                model=MODEL,
                system_prompt=SYSTEM_PROMPT,
                tools=[],              # no file, shell or web access
                setting_sources=[],
                cwd=cwd,
                max_turns=3,
                output_format={"type": "json_schema", "schema": output_schema(standard_ids)},
            )
            result = None
            async for message in query(prompt=prompt, options=options):
                if isinstance(message, ResultMessage):
                    result = message
            return result

    def ask(messages: list[dict], standard_ids: list[str]) -> tuple[list[dict], dict]:
        # Each call is stateless, so a retry carries the previous answer in the prompt.
        prompt = "\n\n".join(
            m["content"] if m["role"] == "user" else f"Your previous answer:\n{m['content']}"
            for m in messages
        )
        result = asyncio.run(run(prompt, standard_ids))
        if result is None or result.is_error or result.structured_output is None:
            detail = (result.subtype, result.errors) if result else "no result"
            raise RuntimeError(f"Claude Code returned no structured answer: {detail}")
        answer = result.structured_output
        return answer["results"], {"role": "assistant", "content": json.dumps(answer)}

    return ask


def assess(ask: Asker, doc: Path, standards: list[dict]) -> dict:
    doc_id, text = doc.stem, doc.read_text(encoding="utf-8")
    standard_ids = [s["standard_id"] for s in standards]
    messages = [{"role": "user", "content": build_user_message(doc_id, text, standards)}]

    for attempt in range(1, MAX_ATTEMPTS + 1):
        results, assistant_turn = ask(messages, standard_ids)
        problems = validate(results, standards, text)
        if not problems:
            break
        print(f"  {doc_id}: attempt {attempt} failed checks: {problems}", file=sys.stderr)
        messages += [assistant_turn, {"role": "user", "content": build_retry_message(problems)}]
    else:
        raise RuntimeError(f"{doc_id}: answer still invalid after {MAX_ATTEMPTS} attempts: {problems}")

    order = {sid: i for i, sid in enumerate(standard_ids)}
    results.sort(key=lambda r: order[r["standard_id"]])
    return {
        "document_id": doc_id,
        "source_file": str(doc),
        "overall_status": overall_status(results, standards),
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("input", type=Path, help="a note file or a folder of notes")
    parser.add_argument("--standards", type=Path, default=Path("standards.json"))
    parser.add_argument("--out", type=Path, default=Path("outputs"))
    parser.add_argument("--backend", choices=["api", "claude-code"], default="api",
                        help="api: Claude API key (default); claude-code: your Claude login, no key")
    args = parser.parse_args()

    standards = json.loads(args.standards.read_text(encoding="utf-8"))["standards"]
    ask = make_api_asker() if args.backend == "api" else make_claude_code_asker()
    args.out.mkdir(parents=True, exist_ok=True)

    reports, failures = [], []
    for doc in load_documents(args.input):
        try:
            report = assess(ask, doc, standards)
        except Exception as exc:  # one bad note must not stop the batch
            failures.append(f"{doc.name}: {exc}")
            print(f"FAILED {doc.name}: {exc}", file=sys.stderr)
            continue
        (args.out / f"{report['document_id']}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        reports.append(report)
        print(f"{report['document_id']}: {report['overall_status']}")

    if reports:
        (args.out / "all_results.json").write_text(json.dumps(reports, indent=2, ensure_ascii=False) + "\n")
    if failures:
        sys.exit(f"{len(failures)} note(s) failed: {failures}")


if __name__ == "__main__":
    main()
