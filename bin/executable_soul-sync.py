#!/usr/bin/env python3
"""Splice the managed behaviour block into every profile's SOUL.md.

SOUL.md is Hermes identity slot #1: `agent/prompt_builder.py:load_soul_md` injects
`$HERMES_HOME/SOUL.md` into the system prompt of every session in that home — CLI, TUI,
Telegram, Discord, WhatsApp, api_server, webhook, cron and kanban workers alike. It is the
only carrier that needs no judgement call from the model, which is why behaviour rules that
must hold on every lane live here rather than in a skill.

Each profile has its own HERMES_HOME, hence its own SOUL.md. This script owns exactly one
delimited block inside each file and leaves the rest byte-for-byte intact, so per-profile
identity (coder's ticket discipline, surgeon's medical caution) survives.

Canonical source: ~/.config/hermes/SOUL.chat-discipline.md
Targets:        ~/.config/hermes/SOUL.md and each real profile's SOUL.md

Usage:
    soul-sync.py            # apply
    soul-sync.py --check    # exit 1 if any target is stale or unmanaged, print drift
    soul-sync.py --dry-run  # show what would change

Exit codes: 0 ok, 1 drift (--check), 2 script error.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".config" / "hermes")).expanduser()
SOURCE = HOME / "SOUL.chat-discipline.md"
BEGIN = "<!-- BEGIN jamie-discipline"
END = "<!-- END jamie-discipline -->"

# Profile dirs that are storage, not agents: created by a misresolved profile path.
JUNK = {"audio_cache", "cache", "cron", "hooks", "image_cache", "logs",
        "memories", "pairing", "sessions", "skills"}


def targets() -> list[Path]:
    out = [HOME / "SOUL.md"]
    pdir = HOME / "profiles"
    if pdir.is_dir():
        for d in sorted(pdir.iterdir()):
            if not d.is_dir() or d.name in JUNK or d.name.endswith(".disabled"):
                continue
            if (d / "config.yaml").exists():
                out.append(d / "SOUL.md")
    return out


def splice(existing: str, block: str) -> str:
    """Replace the managed block in place, or append it. Everything else untouched."""
    body = block.strip() + "\n"
    start = existing.find(BEGIN)
    if start != -1:
        end = existing.find(END, start)
        if end != -1:
            end += len(END)
            # swallow the newline the block ends with so repeat runs are byte-stable
            while end < len(existing) and existing[end] == "\n":
                end += 1
            return existing[:start] + body + ("\n" if existing[end:] else "") + existing[end:]
    if not existing.strip():
        return body
    sep = "" if existing.endswith("\n\n") else ("\n" if existing.endswith("\n") else "\n\n")
    return existing + sep + body


def main(argv: list[str]) -> int:
    check = "--check" in argv
    dry = "--dry-run" in argv
    if not SOURCE.exists():
        print(f"error: canonical block missing: {SOURCE}", file=sys.stderr)
        return 2
    block = SOURCE.read_text()

    stale, applied = [], []
    for path in targets():
        current = path.read_text() if path.exists() else ""
        updated = splice(current, block)
        if updated == current:
            continue
        stale.append(path)
        if check or dry:
            continue
        if path.parent != HOME and not path.parent.is_dir():
            continue  # profile vanished between listing and write
        path.write_text(updated)
        applied.append(path)

    rel = lambda p: str(p).replace(str(HOME), "$HERMES_HOME")
    if check:
        for p in stale:
            print(f"DRIFT {rel(p)}")
        if stale:
            print(f"{len(stale)} target(s) stale — run soul-sync.py")
            return 1
        print(f"ok: {len(targets())} target(s) carry the current block")
        return 0
    for p in applied:
        print(f"updated {rel(p)}")
    if not applied:
        print(f"ok: {len(targets())} target(s) already current")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
