#!/usr/bin/env python3
"""
validate_datasheet.py — Check a generated datasheet for completeness.

Reads a markdown datasheet and verifies every required section and field
has content (not just a placeholder). Reports gaps as JSON.

Usage:
  python3 validate_datasheet.py <datasheet.md>
"""

import json
import re
import sys
from pathlib import Path

# Required sections and the bold question prompts expected within each.
REQUIRED_SECTIONS = {
    "Motivation": [
        "For what purpose was the dataset created?",
        "Who created the dataset",
        "Who funded the creation",
    ],
    "Composition": [
        "What do the instances that comprise the dataset represent?",
        "How many instances are there in total?",
        "Does the dataset contain all possible instances or is it a sample?",
        "What data does each instance consist of?",
        "Is there a label or target associated with each instance?",
        "Is any information missing from individual instances?",
        "Does the dataset contain data that might be considered confidential?",
        "Is it possible to identify individuals",
    ],
    "Collection Process": [
        "How was the data associated with each instance acquired?",
        "What mechanisms or procedures were used to collect the data?",
        "Over what timeframe was the data collected?",
        "Were any ethical review processes conducted?",
    ],
    "Preprocessing": [
        "Was any preprocessing/cleaning/labeling of the data done?",
        "Was the .raw. data saved",
    ],
    "Uses": [
        "What (other) tasks could the dataset be used for?",
        "Are there tasks for which the dataset should not be used?",
    ],
    "Distribution": [
        "How will the dataset be distributed?",
        "Will the dataset be distributed under a copyright",
    ],
    "Maintenance": [
        "Who will be supporting/hosting/maintaining the dataset?",
        "Will the dataset be updated",
    ],
}

PLACEHOLDER_PATTERN = re.compile(r"\{\{[A-Z_]+\}\}")


def validate(path: str) -> dict:
    text = Path(path).read_text(encoding="utf-8")

    # Check YAML frontmatter
    frontmatter_ok = text.startswith("---")
    if frontmatter_ok:
        end = text.find("---", 3)
        if end == -1:
            frontmatter_ok = False
        else:
            fm_block = text[3:end]
            frontmatter_ok = "dataset_name" in fm_block

    gaps = []
    sections_found = []

    for section, questions in REQUIRED_SECTIONS.items():
        # Find the section header (## Section or ## Section / ... variants)
        sec_pattern = re.compile(
            rf"^##\s+.*{re.escape(section.split('/')[0].strip())}",
            re.IGNORECASE | re.MULTILINE,
        )
        sec_match = sec_pattern.search(text)
        if not sec_match:
            gaps.append({
                "section": section,
                "issue": "section_missing",
                "detail": f"Section '## {section}' not found in document.",
            })
            continue
        sections_found.append(section)

        # Find section content (up to next ## or end of file)
        sec_start = sec_match.end()
        next_sec = re.search(r"^## ", text[sec_start:], re.MULTILINE)
        sec_end = sec_start + next_sec.start() if next_sec else len(text)
        sec_text = text[sec_start:sec_end]

        for q in questions:
            # Check the question appears
            q_escaped = re.escape(q).replace(r"\ ", r"\s+").replace(r"\.", ".")
            q_pat = re.compile(q_escaped, re.IGNORECASE)
            q_match = q_pat.search(sec_text)
            if not q_match:
                gaps.append({
                    "section": section,
                    "issue": "question_missing",
                    "detail": f"Question '{q}' not found.",
                })
                continue

            # Check that an answer follows (not just a placeholder)
            answer_start = q_match.end()
            # Find next bold question or section boundary
            next_q = re.search(r"\*\*[A-Z]", sec_text[answer_start:])
            answer_end = answer_start + next_q.start() if next_q else len(sec_text)
            answer_text = sec_text[answer_start:answer_end].strip()

            # Strip the question line itself
            answer_lines = answer_text.split("\n")
            answer_body = "\n".join(
                line for line in answer_lines
                if not line.strip().startswith("**")
            ).strip()

            if not answer_body or PLACEHOLDER_PATTERN.search(answer_body):
                gaps.append({
                    "section": section,
                    "issue": "unanswered",
                    "detail": f"Question '{q}' has no answer or contains a placeholder.",
                })

    # Check statistics appendix
    if "## Statistics Appendix" not in text and "## Statistics appendix" not in text:
        gaps.append({
            "section": "Statistics Appendix",
            "issue": "section_missing",
            "detail": "Statistics Appendix section not found.",
        })

    # Check citation
    if "gebru2021datasheets" not in text:
        gaps.append({
            "section": "Citation",
            "issue": "citation_missing",
            "detail": "Gebru et al. BibTeX citation not found.",
        })

    result = {
        "file": path,
        "frontmatter_valid": frontmatter_ok,
        "sections_found": sections_found,
        "total_gaps": len(gaps),
        "gaps": gaps,
        "status": "PASS" if len(gaps) == 0 and frontmatter_ok else "INCOMPLETE",
    }
    return result


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"error": "Usage: validate_datasheet.py <datasheet.md>"}))
        sys.exit(1)

    path = sys.argv[1]
    if not Path(path).is_file():
        print(json.dumps({"error": f"File not found: {path}"}))
        sys.exit(1)

    result = validate(path)
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
