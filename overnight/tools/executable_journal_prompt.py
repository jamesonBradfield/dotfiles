#!/usr/bin/env python3
"""Daily Solomon's-paradox journal prompt.

Creates today's entry from a fixed frame, then pokes the desktop.

The frame deliberately uses the subject's own name in the third person.
Self-distancing ("what would I tell a friend?") lowers the emotional
charge around a stuck decision more than first-person journalling does,
which is the whole point when the sticking point is paralysis rather than
lack of information.

Usage:
    journal-prompt [--dir DIR] [--name NAME] [--no-notify]
    journal-prompt --show            # print the last entry
    journal-prompt --history [--limit N]
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

DEFAULT_DIR = Path.home() / "journal"
DEFAULT_NAME = "Jameson Bradfield"

# One frame, three blanks. Kept short on purpose: a long form gets skipped,
# and the whole value here is the daily friction of writing it at all.
PROMPT = """\
# {date}

**{name}** wants ____________
but ____________ is stopping them,
so they should ____________

<!--
Optional, ignore if not useful:

- What would {first_name} tell a friend in this exact spot?
- What is the smallest version of "so they should ___"?
- What does the stuckness actually protect them from?
-->

{audit_section}

## Notes
"""


def get_kanban_tasks(status: str) -> list[dict]:
    """Find tasks across all kanban boards matching status."""
    import glob
    import sqlite3
    candidates = glob.glob(str(Path.home() / ".config/hermes/kanban/boards/*/kanban.db"))
    candidates.append(str(Path.home() / ".config/hermes/kanban.db"))
    candidates.append(str(Path.home() / ".hermes/kanban.db"))

    seen_ids = set()
    tasks = []

    for db_path in candidates:
        if not os.path.exists(db_path):
            continue
        board_name = Path(db_path).parent.name if "boards" in db_path else "default"
        try:
            con = sqlite3.connect(db_path)
            cur = con.execute("SELECT id, title, assignee, priority FROM tasks WHERE status = ?", (status,))
            for row in cur.fetchall():
                task_id, title, assignee, priority = row
                if task_id in seen_ids:
                    continue
                seen_ids.add(task_id)
                tasks.append({
                    "id": task_id,
                    "title": title,
                    "assignee": assignee or "unassigned",
                    "priority": priority,
                    "board": board_name,
                })
            con.close()
        except Exception:
            continue
    return tasks


def format_audit_section() -> str:
    review_tasks = get_kanban_tasks("review")
    blocked_tasks = get_kanban_tasks("blocked")

    lines = ["## Tasks Awaiting Review (User Audit & Sign-off)"]
    if review_tasks:
        for t in review_tasks:
            link = f"http://100.111.129.0:9120/kanban?task={t['id']}&board={t['board']}"
            lines.append(f"- [{t['id']}: {t['title']}]({link}) — `{t['assignee']}` ({t['board']})")
    else:
        lines.append("*No tasks currently awaiting review.*")

    if blocked_tasks:
        lines.append("")
        lines.append("### Blocked Tasks (Needs Unblocking)")
        for t in blocked_tasks:
            link = f"http://100.111.129.0:9120/kanban?task={t['id']}&board={t['board']}"
            lines.append(f"- [{t['id']}: {t['title']}]({link}) — `{t['assignee']}` ({t['board']})")

    return "\n".join(lines)


def today_path(root: Path) -> Path:
    return root / f"{dt.date.today().isoformat()}.md"


def notify(title: str, body: str) -> None:
    """Best-effort desktop notification; never fail the run over it."""
    for cmd in (
        ["notify-send", "-u", "critical", "-t", "30000", title, body],
        ["notify-send", title, body],
    ):
        try:
            if subprocess.run(cmd, capture_output=True, timeout=10).returncode == 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            continue


def create_entry(root: Path, name: str, do_notify: bool) -> int:
    root.mkdir(parents=True, exist_ok=True)
    p = today_path(root)
    if p.exists():
        # Never clobber a real entry; the timer can fire more than once.
        print(f"already exists: {p}")
        if do_notify:
            notify("Journal", "Today's entry is already written. Nothing to do.")
        return 0
    first = name.split()[0] if name else "they"
    audit_sec = format_audit_section()
    p.write_text(
        PROMPT.format(
            date=dt.date.today().strftime("%A %d %B %Y"),
            name=name,
            first_name=first,
            audit_section=audit_sec,
        )
    )
    print(f"wrote {p}")
    if do_notify:
        notify(
            "Solomon's paradox — one line",
            f"{name} wants ___, but ___ is stopping them, so they should ___.",
        )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="journal-prompt")
    ap.add_argument("--dir", default=str(DEFAULT_DIR))
    ap.add_argument("--name", default=DEFAULT_NAME)
    ap.add_argument("--no-notify", action="store_true")
    ap.add_argument("--show", action="store_true", help="print today's entry")
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--limit", type=int, default=7)
    args = ap.parse_args()

    root = Path(args.dir).expanduser()

    if args.history:
        files = sorted(root.glob("????-??-??.md"))[-args.limit :]
        for f in files:
            body = f.read_text(errors="replace")
            filled = [
                ln for ln in body.splitlines()
                if ln.strip() and not ln.startswith(("#", "<!--", "-", "Optional"))
            ]
            print(f"--- {f.stem}")
            for ln in filled[:4]:
                print("   ", ln.strip())
        return 0

    if args.show:
        p = today_path(root)
        if not p.exists():
            print(f"no entry yet for {dt.date.today()}")
            return 1
        print(p.read_text(errors="replace"))
        return 0

    return create_entry(root, args.name, not args.no_notify)


if __name__ == "__main__":
    sys.exit(main())