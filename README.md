# Transcript Extraction Workflow

Turn a raw meeting or voice-memo transcript (e.g. from a Plaud recorder) into a
structured daily brief — tasks, appointments, follow-ups, and what you're
waiting on — using the OpenAI API.

This is the engine behind a "record a memo, get an action list" assistant. It
**extracts** discrete action items; it does not summarize.

## Extraction vs. summarization

These sound similar and are very different in practice:

- **Summarization** compresses the transcript into a shorter narrative. You get
  a paragraph that reads well but that you still have to re-read and mine for
  things to actually do. Action items get blurred into prose, owners and dates
  get dropped, and nothing is in a format you can push to a task list.
- **Extraction** pulls out the discrete, actionable items and leaves everything
  else behind. The output is a list you can act on directly: each task with its
  owner and due date, each appointment with its time, each thing you're blocked
  on and who you're blocked on.

For an executive-assistant workflow you want extraction. A summary of "we
discussed the budget and the offsite" is useless; "Q3 budget first cut due next
Monday (owner: me)" is the thing you needed.

## Prompt design

Three decisions do most of the work — see `extract.py` for the full prompt:

1. **`temperature = 0.1`.** Extraction should be near-deterministic. The same
   transcript should produce the same items every run, so the downstream task
   list is stable. We don't want the creative variation that a higher
   temperature brings.
2. **A strict JSON schema (OpenAI structured outputs).** The model is forced to
   return exactly five buckets — `tasks`, `appointments`, `follow_ups`,
   `waiting_on`, `unclear` — with a fixed shape per item. The result is always
   valid JSON in the same structure, never prose, so the rest of the pipeline
   can rely on it.
3. **An explicit "Unclear" catch-all.** The biggest risk with extraction is the
   model inventing a clean-looking task to fill a gap, or silently dropping
   something ambiguous. The prompt instructs it to drop anything it can't
   confidently categorize into `unclear` instead. Flagging uncertainty is far
   more useful than a confident hallucination — the human can resolve the
   genuinely ambiguous items, and trust the rest.

The prompt also tells the model **not to invent owners or dates** and to leave a
field `null` when the transcript doesn't specify one.

## Usage

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

export OPENAI_API_KEY=sk-...        # or copy .env.example to .env
python extract.py samples/sample_transcript.txt
```

Write the raw JSON alongside the brief:

```bash
python extract.py samples/sample_transcript.txt --json out.json
```

Inspect the exact prompt without calling the API (no key required):

```bash
python extract.py samples/sample_transcript.txt --dry-run
```

## Example

Input: [`samples/sample_transcript.txt`](samples/sample_transcript.txt) — a
rambling post-meeting voice memo.

The structured JSON the model returns is shown in
[`samples/expected_output.json`](samples/expected_output.json). Rendered as a
brief (see [`samples/expected_brief.md`](samples/expected_brief.md)):

```
# Daily Brief

## Tasks
- Review Maria's revised onboarding mockups and send comments back (owner: me; due: before end of week)
- Produce a first cut of the Q3 budget draft for finance (owner: me; due: next Monday)
- Book flight for the Austin offsite (owner: me)
- Confirm the Friday board prep call is on the calendar (owner: me)

## Appointments
- Company offsite in Austin (when: March 14-15)
- Board prep call (when: Friday at 10am; with: Eleanor and the CFO)

## Follow-ups
- Discuss the API migration concerns (with: Tom)
- Circle back on first-week goals (with: new hire in marketing)

## Waiting On
- Signed contract (sent by legal ~2 weeks ago); should chase it (from: Northwind)
- Updated headcount numbers, needed to finalize the budget (from: HR)

## Unclear
- Vendor pricing situation - speaker isn't sure what was decided in the meeting and needs to revisit it.
```

Note the last bucket: the transcript trails off about a "vendor pricing
situation" the speaker admits they're unsure about. Rather than fabricate a
task, the extractor flags it under **Unclear** — exactly the behavior the
catch-all is there to produce.

## Bonus: the automation (Zapier-equivalent)

The original brief is a Zapier flow. `scheduler.py` shows the same idea in plain
Python so you can see what each Zapier step maps to:

| Zapier step | Here |
|-------------|------|
| Schedule trigger | a daily `schedule` job |
| New-file trigger | scanning `inbox/` for unprocessed `.txt` files |
| OpenAI action | `extract_action_items()` |
| Save/send action | writing the brief to `outbox/` |

```bash
python scheduler.py --once          # process the inbox right now
python scheduler.py --at 08:00      # run every day at 08:00, watching inbox/
```

Drop transcripts into `inbox/`; briefs land in `outbox/` as `<name>_brief.md`.
Processed files are marked so they aren't handled twice.

### Deployment

You don't need a long-running process — point cron at the one-shot mode:

```cron
# Every weekday at 8am, process any new transcripts
0 8 * * 1-5  cd /path/to/transcript-extraction-workflow && /path/to/.venv/bin/python scheduler.py --once
```

## Project layout

```
transcript-extraction-workflow/
├── extract.py        # extraction logic + CLI (argparse)
├── scheduler.py      # bonus: scheduled inbox -> outbox automation
├── samples/
│   ├── sample_transcript.txt
│   ├── expected_output.json
│   └── expected_brief.md
├── requirements.txt
└── .env.example
```

## Tech

Python · OpenAI API (structured outputs) · argparse · schedule
