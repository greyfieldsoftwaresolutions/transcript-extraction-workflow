"""Extract structured action items from a meeting/voice transcript.

This simulates the back half of a "Plaud recorder -> daily executive assistant"
workflow: a raw transcript comes in, and we pull out the *actionable* items —
not a summary. The model is told to categorize everything into five buckets and
to drop anything ambiguous into a catch-all ("Unclear") rather than guess.

Design choices (see README for the reasoning):
  * Extraction, not summarization — we want discrete items you can act on.
  * temperature=0.1 — near-deterministic so the same transcript yields the same
    items run to run.
  * A strict JSON schema (OpenAI structured outputs) so the result is always the
    same shape and never prose.
  * An explicit "Unclear" catch-all so nothing is silently invented or dropped.

Usage:
    export OPENAI_API_KEY=sk-...                 # or use a .env file
    python extract.py samples/sample_transcript.txt
    python extract.py transcript.txt --json out.json
    python extract.py transcript.txt --dry-run   # print the prompt, no API call
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional
    pass

DEFAULT_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
TEMPERATURE = 0.1

SYSTEM_PROMPT = """\
You are an extraction engine for an executive assistant. You are given the raw \
transcript of a meeting or voice memo. Your job is to EXTRACT actionable items, \
not to summarize.

Rules:
- Do not write a summary, narrative, or recap. Only pull out discrete items.
- Categorize every actionable item into exactly one of these buckets:
  - tasks: things someone needs to do.
  - appointments: scheduled meetings or events with a time/date.
  - follow_ups: people to contact or loop back with.
  - waiting_on: things the speaker is blocked on / waiting to receive from others.
- Preserve concrete details verbatim where possible: names, dates, amounts,
  deadlines. Do not invent owners, dates, or details that are not in the
  transcript — leave a field null if the transcript doesn't specify it.
- If an item is genuinely ambiguous, contradictory, or you can't confidently
  place it in a bucket, put a short note in "unclear" rather than guessing. This
  catch-all is important: it is better to flag uncertainty than to fabricate a
  clean-looking task.
- If a bucket has no items, return an empty list for it.
"""

# OpenAI structured-outputs schema. strict=True requires every property to be
# listed in "required"; optional values are expressed as nullable types.
SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "description": {"type": "string"},
                    "owner": {"type": ["string", "null"]},
                    "due": {"type": ["string", "null"]},
                },
                "required": ["description", "owner", "due"],
            },
        },
        "appointments": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "description": {"type": "string"},
                    "when": {"type": ["string", "null"]},
                    "participants": {"type": ["string", "null"]},
                },
                "required": ["description", "when", "participants"],
            },
        },
        "follow_ups": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "description": {"type": "string"},
                    "with_whom": {"type": ["string", "null"]},
                },
                "required": ["description", "with_whom"],
            },
        },
        "waiting_on": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "description": {"type": "string"},
                    "from_whom": {"type": ["string", "null"]},
                },
                "required": ["description", "from_whom"],
            },
        },
        "unclear": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["tasks", "appointments", "follow_ups", "waiting_on", "unclear"],
}


def build_messages(transcript: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"TRANSCRIPT:\n\n{transcript}"},
    ]


def extract_action_items(transcript: str, model: str = DEFAULT_MODEL) -> dict[str, Any]:
    """Call OpenAI and return the structured action-item dict."""
    from openai import OpenAI  # imported lazily so --dry-run needs no install/key

    client = OpenAI()
    response = client.chat.completions.create(
        model=model,
        temperature=TEMPERATURE,
        messages=build_messages(transcript),
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "action_items",
                "strict": True,
                "schema": SCHEMA,
            },
        },
    )
    return json.loads(response.choices[0].message.content)


def render_report(result: dict[str, Any]) -> str:
    """Render the structured result as a readable daily-assistant brief."""
    lines: list[str] = ["# Daily Brief", ""]

    def section(title: str, items: list[str]) -> None:
        lines.append(f"## {title}")
        if items:
            lines.extend(f"- {item}" for item in items)
        else:
            lines.append("- (none)")
        lines.append("")

    section(
        "Tasks",
        [
            _join(t["description"], owner=t.get("owner"), due=t.get("due"))
            for t in result.get("tasks", [])
        ],
    )
    section(
        "Appointments",
        [
            _join(a["description"], when=a.get("when"), with_=a.get("participants"))
            for a in result.get("appointments", [])
        ],
    )
    section(
        "Follow-ups",
        [
            _join(f["description"], with_=f.get("with_whom"))
            for f in result.get("follow_ups", [])
        ],
    )
    section(
        "Waiting On",
        [
            _join(w["description"], from_=w.get("from_whom"))
            for w in result.get("waiting_on", [])
        ],
    )
    section("Unclear", list(result.get("unclear", [])))
    return "\n".join(lines).rstrip() + "\n"


def _join(description: str, **fields: str | None) -> str:
    extras = [f"{k.rstrip('_').replace('_', ' ')}: {v}" for k, v in fields.items() if v]
    return f"{description} ({'; '.join(extras)})" if extras else description


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract structured action items from a transcript."
    )
    parser.add_argument("transcript", type=Path, help="Path to the transcript .txt file")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"OpenAI model (default {DEFAULT_MODEL})")
    parser.add_argument("--json", type=Path, help="Also write the raw JSON result to this path")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the assembled prompt and exit without calling the API",
    )
    args = parser.parse_args()

    if not args.transcript.exists():
        sys.exit(f"Transcript not found: {args.transcript}")
    transcript = args.transcript.read_text(encoding="utf-8")

    if args.dry_run:
        for message in build_messages(transcript):
            print(f"--- {message['role']} ---\n{message['content']}\n")
        return

    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("OPENAI_API_KEY is not set. Export it or add it to a .env file.")

    result = extract_action_items(transcript, model=args.model)

    if args.json:
        args.json.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"Wrote JSON -> {args.json}", file=sys.stderr)

    print(render_report(result))


if __name__ == "__main__":
    main()
