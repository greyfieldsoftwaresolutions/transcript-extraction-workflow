"""Bonus: a Zapier-equivalent automation in plain Python.

The Upwork brief is a Zapier workflow: when a Plaud transcript lands, run it
through the extractor on a schedule and deliver a daily brief. This script is
the same idea without Zapier — a tiny scheduler that, once a day, processes any
new transcripts dropped in an `inbox/` folder and writes briefs to `outbox/`.

It maps to the Zapier concepts one-to-one:
    Zapier "Schedule" trigger   -> the daily `schedule` job
    Zapier "New file" trigger   -> scanning inbox/ for unprocessed .txt files
    Zapier "OpenAI" action      -> extract_action_items()
    Zapier "Send/Save" action   -> writing the rendered brief to outbox/

Run it as a long-lived process:
    python scheduler.py --at 08:00
    python scheduler.py --once          # process the inbox now and exit

Or skip this script entirely and let cron call the one-shot extractor — see the
README "Deployment" section for the cron line.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from extract import extract_action_items, render_report

INBOX = Path(__file__).parent / "inbox"
OUTBOX = Path(__file__).parent / "outbox"
PROCESSED_SUFFIX = ".done"


def process_inbox() -> int:
    """Process every unprocessed transcript in the inbox. Returns count handled."""
    INBOX.mkdir(exist_ok=True)
    OUTBOX.mkdir(exist_ok=True)

    handled = 0
    for transcript_path in sorted(INBOX.glob("*.txt")):
        marker = transcript_path.with_suffix(transcript_path.suffix + PROCESSED_SUFFIX)
        if marker.exists():
            continue  # already processed on a previous run

        print(f"Processing {transcript_path.name} ...")
        transcript = transcript_path.read_text(encoding="utf-8")
        result = extract_action_items(transcript)
        brief = render_report(result)

        out_path = OUTBOX / f"{transcript_path.stem}_brief.md"
        out_path.write_text(brief, encoding="utf-8")
        marker.write_text("processed", encoding="utf-8")
        print(f"  -> wrote {out_path.relative_to(Path(__file__).parent)}")
        handled += 1

    if handled == 0:
        print("No new transcripts to process.")
    return handled


def main() -> None:
    parser = argparse.ArgumentParser(description="Scheduled transcript-to-brief automation.")
    parser.add_argument("--at", default="08:00", help="Daily run time, HH:MM (default 08:00)")
    parser.add_argument("--once", action="store_true", help="Process the inbox once and exit")
    args = parser.parse_args()

    if args.once:
        process_inbox()
        return

    import schedule  # imported here so --once needs no extra dependency

    schedule.every().day.at(args.at).do(process_inbox)
    print(f"Scheduler running — will process {INBOX}/ every day at {args.at}.")
    print("Drop .txt transcripts into the inbox. Ctrl-C to stop.")
    while True:
        schedule.run_pending()
        time.sleep(30)


if __name__ == "__main__":
    main()
