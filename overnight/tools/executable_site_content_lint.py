#!/usr/bin/env python3
# Pre-commit hook for site content linting
"""Site content linter: safe, fast validation for Markdown-first site content.

Local LLMs (and humans) should run this before or after editing Markdown docs
to ensure they satisfy the schema and won't break renderers or gates.

Usage:
    site-content-lint <file.md>
    site-content-lint --all
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

HOME = Path.home()


def check_markdown_basics(path: Path) -> list[str]:
    """Check generic Markdown integrity: UTF-8, non-empty, title, balanced fences."""
    errors = []
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        return [f"{path}: invalid UTF-8 encoding ({e})"]
    except OSError as e:
        return [f"{path}: cannot read file ({e})"]

    if not text.strip():
        return [f"{path}: empty file"]

    lines = text.splitlines()

    # Check for title (skip for short digest snippets like *.digest.md)
    if not path.name.endswith(".digest.md"):
        has_h1 = any(l.startswith("# ") for l in lines)
        if not has_h1:
            errors.append(f"{path}: missing top-level '# Title' heading")

    # Check balanced code fences
    fence_count = sum(1 for l in lines if l.strip().startswith("```"))
    if fence_count % 2 != 0:
        errors.append(f"{path}: unbalanced code fence (found {fence_count} '```' markers)")

    # Dangerous raw HTML tags that break layout
    for idx, line in enumerate(lines, 1):
        if re.search(r"<(script|iframe|object|embed)[^>]*>", line, re.I):
            errors.append(f"{path}:{idx}: unsafe raw HTML tag (<script/iframe/object/embed>)")

    return errors


def check_journal_entry(path: Path) -> list[str]:
    """Validate journal daily entry schema."""
    errors = check_markdown_basics(path)
    if errors:
        return errors

    # Name pattern: YYYY-MM-DD.md
    if not re.match(r"^\d{4}-\d{2}-\d{2}\.md$", path.name):
        errors.append(f"{path}: journal file name must be YYYY-MM-DD.md")

    text = path.read_text(encoding="utf-8", errors="replace")
    clean_text = re.sub(r"<!--.*?-->", "", text, flags=re.S)

    # Required triad pattern:
    # **Name** wants ...
    # but ... is stopping them,
    # so they should ...
    wants_m = re.search(r"\*\*[^*]+\*\*\s+wants\s+(.+)", clean_text, re.I)
    but_m = re.search(r"^but\s+(.+?)\s+is stopping them", clean_text, re.I | re.M)
    should_m = re.search(r"^so they should\s+(.+)", clean_text, re.I | re.M)

    if not wants_m:
        errors.append(f"{path}: missing triad field '**Name** wants [goal]'")
    if not but_m:
        errors.append(f"{path}: missing triad field 'but [blocker] is stopping them,'")
    if not should_m:
        errors.append(f"{path}: missing triad field 'so they should [action]'")

    return errors


def check_systems_doc(path: Path) -> list[str]:
    """Validate systems wiki document against anchor and internal link rules."""
    errors = check_markdown_basics(path)
    if errors:
        return errors

    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    # Check relative markdown links point to existing files
    for idx, line in enumerate(lines, 1):
        for m in re.finditer(r"\[([^\]]+)\]\(([^)]+)\)", line):
            link = m.group(2).strip()
            # Ignore absolute URLs, anchors, mailto, etc.
            if link.startswith(("http://", "https://", "mailto:", "#", "data:")):
                continue
            # Strip query/anchor
            target_path = link.split("#")[0].split("?")[0]
            if not target_path:
                continue
            target_file = (path.parent / target_path).resolve()
            if not target_file.exists():
                errors.append(f"{path}:{idx}: dead relative link '{link}' (target '{target_file}' not found)")

    return errors


def validate_file(p: Path) -> list[str]:
    p = p.resolve()
    if not p.is_file():
        return [f"{p}: file not found"]

    path_str = str(p)
    if "/journal/" in path_str and p.suffix == ".md":
        return check_journal_entry(p)
    elif "/Documents/systems/" in path_str and p.suffix == ".md":
        return check_systems_doc(p)
    else:
        return check_markdown_basics(p)


def validate_all() -> int:
    targets = [
        (HOME / "journal", "????-??-??.md"),
        (HOME / "overnight/reports", "*.md"),
        (HOME / "Documents/systems", "*.md"),
        (HOME / "Documents/lanes", "*.md"),
    ]

    total_files = 0
    all_errors = []

    for root, pat in targets:
        if not root.is_dir():
            continue
        for p in sorted(root.glob(pat)):
            if not p.is_file():
                continue
            total_files += 1
            errs = validate_file(p)
            if errs:
                all_errors.extend(errs)

    print(f"Validated {total_files} content documents across active site directories.")
    if all_errors:
        print(f"\nFAIL: {len(all_errors)} issue(s) detected:")
        for e in all_errors:
            print(f"  • {e}")
        return 1

    print("PASS: All documents satisfy schema, formatting, and link contracts.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Lint and validate site content Markdown files.")
    ap.add_argument("paths", nargs="*", help="File path(s) to validate")
    ap.add_argument("--all", action="store_true", help="Validate all content documents across sites")
    args = ap.parse_args()

    if args.all or not args.paths:
        return validate_all()

    overall_errs = []
    for p_str in args.paths:
        p = Path(p_str)
        errs = validate_file(p)
        if errs:
            overall_errs.extend(errs)
        else:
            print(f"PASS: {p}")

    if overall_errs:
        print(f"\nFAIL: {len(overall_errs)} issue(s):")
        for e in overall_errs:
            print(f"  • {e}")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
