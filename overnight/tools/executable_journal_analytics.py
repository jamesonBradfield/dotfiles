#!/usr/bin/env python3
"""Journal analytics: where priorities ARE vs where they SHOULD be.

The daily frame already encodes the split we care about:

    NAME wants ____________                 -> current desire
    but ____________ is stopping them,      -> what actually consumes them
    so they should ____________             -> intended priority

So "where they are" is drawn from wants + but, and "where they should be"
from should. No extra writing required -- the clouds fall out of the
exercise you are already doing.

Generates a dependency-free SVG word cloud (no wordcloud/matplotlib).

Usage:
    journal-analytics [--dir DIR] [--json] [--min-days 3]
"""
from __future__ import annotations

import argparse
import html
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

DEFAULT_DIR = Path.home() / "journal"

STOP = set("""
a about after again all am an and any are aren as at be because been before being
below between both but by can cant could couldnt did didn do does doesnt doing dont
down during each even every few for from further had has hasnt have having he her
here hers herself him himself his how i if in into is isnt it its itself just let me
more most my myself no nor not now of off on once only or other our ours out over own
same she should so some such than that the their theirs them themselves then there
these they this those through to too under until up very was wasnt we were what when
where which while who whom why will with would you your yours yourself yourselves
im ive dont doesnt cant wont im going get got need want wanted make made thing things
really lot much still even also maybe one two way going know think feel feels time
day today tomorrow yesterday keep keeps kept give gives given take takes taken
them him us ok okay yes yeah
""".split())

# Words that carry no signal about a priority even though they survive stopwords.
EXTRA_STOP = set("""
stopping should shouldnt would shouldve im ive dont thats doesnt didnt isnt arent
wont cant gonna wanna gotta lemme gimme dunno nah yeah
""".split())


def clean(text: str) -> list[str]:
    text = text.lower()
    text = re.sub(r"[^a-z\s'-]", " ", text)
    toks = [t.strip("'-") for t in text.split()]
    return [t for t in toks if len(t) > 2 and t not in STOP and t not in EXTRA_STOP]


FIELDS = [
    ("wants", re.compile(r"\*\*[^*]+\*\*\s+wants\s+(.+)", re.I)),
    ("but", re.compile(r"^but\s+(.+?)\s+is stopping them", re.I | re.M)),
    ("should", re.compile(r"^so they should\s+(.+)", re.I | re.M)),
]

BLANK = re.compile(r"^_{3,}")


def parse_entry(path: Path) -> dict:
    """Pull the three fields out of one entry. Unfilled -> empty string."""
    try:
        body = path.read_text(errors="replace")
    except OSError:
        return {"date": path.stem, "filled": False}
    # Drop the HTML comment block; those are prompts, not the user's words.
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    out = {"date": path.stem, "filled": False}
    for key, rx in FIELDS:
        m = rx.search(body)
        val = (m.group(1).strip() if m else "")
        out[key] = "" if BLANK.match(val) or not val else val
    out["filled"] = bool(out["wants"] or out["but"] or out["should"])
    return out


def collect(root: Path) -> list[dict]:
    rows = []
    for p in sorted(root.glob("????-??-??.md")):
        rows.append(parse_entry(p))
    return rows


def buckets(rows: list[dict]) -> dict[str, Counter]:
    are, should = Counter(), Counter()
    for r in rows:
        if not r["filled"]:
            continue
        # "where they are": what they chase + what consumes them.
        are.update(clean(r["wants"]))
        are.update(clean(r["but"]))
        # "where they should be": the intended priority.
        should.update(clean(r["should"]))
    return {"are": are, "should": should}


def overlap(are: Counter, should: Counter, top: int = 12) -> dict:
    a = [w for w, _ in are.most_common(top)]
    s = [w for w, _ in should.most_common(top)]
    shared = set(a) & set(s)
    return {
        "aligned": sorted(shared),
        "only_are": [w for w in a if w not in shared],
        "only_should": [w for w in s if w not in shared],
    }


def svg_cloud(counter: Counter, width: int = 560, height: int = 340,
              title: str = "", color: str = "#58a6ff") -> str:
    """Row-packed word cloud. No deps, no overlap, readable at a glance."""
    words = [(w, c) for w, c in counter.most_common(40)]
    if not words:
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">'
                f'<rect width="{width}" height="{height}" fill="#161b22" rx="6"/>'
                f'<text x="{width/2}" y="{height/2}" fill="#6e7681" font-size="13" '
                f'text-anchor="middle" font-family="monospace">no entries filled yet</text></svg>')

    top = max(c for _, c in words)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'viewBox="0 0 {width} {height}">',
             f'<rect width="{width}" height="{height}" fill="#161b22" rx="6"/>']
    if title:
        parts.append(f'<text x="12" y="20" fill="#8b949e" font-size="11" '
                     f'font-family="monospace">{html.escape(title)}</text>')

    # Font size from frequency, then greedily pack into rows.
    x, y, line_h = 10.0, 46.0, 0.0
    for i, (w, c) in enumerate(words):
        frac = (c / top) if top else 0
        size = 13 + 23 * (frac ** 0.55)
        if i < 4:
            color_i = color
        elif i < 10:
            color_i = "#c9d1d9"
        else:
            color_i = "#6e7681"
        approx_w = len(w) * size * 0.58
        if x + approx_w > width - 10:
            x = 10.0
            y += line_h + 8
            line_h = 0.0
        if y > height - 6:
            break
        parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" fill="{color_i}" font-size="{size:.1f}" '
            f'font-family="ui-monospace,Menlo,monospace" font-weight="{700 if i < 4 else 400}">'
            f'{html.escape(w)}</text>')
        x += approx_w + 11
        line_h = max(line_h, size)

    parts.append("</svg>")
    return "".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser(prog="journal-analytics")
    ap.add_argument("--dir", default=str(DEFAULT_DIR))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--min-days", type=int, default=3)
    args = ap.parse_args()

    root = Path(args.dir).expanduser()
    rows = collect(root)
    filled = [r for r in rows if r["filled"]]
    b = buckets(rows)

    payload = {
        "total_entries": len(rows),
        "filled_entries": len(filled),
        "recent": filled[-7:],
        "are_top": b["are"].most_common(20),
        "should_top": b["should"].most_common(20),
        "overlap": overlap(b["are"], b["should"]),
    }

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"entries: {len(rows)}  filled: {len(filled)}"
          + ("" if len(filled) >= args.min_days
             else f"  (need ~{args.min_days} filled days for a meaningful read)"))
    if not filled:
        print("nothing filled in yet — clouds will stay empty")
        return 0
    print("\nwhere they ARE (wants + blockers):")
    print("  " + ", ".join(f"{w}({c})" for w, c in payload["are_top"][:12]))
    print("\nwhere they SHOULD be:")
    print("  " + ", ".join(f"{w}({c})" for w, c in payload["should_top"][:12]))
    o = payload["overlap"]
    print(f"\naligned: {', '.join(o['aligned']) or '(none)'}")
    print(f"only ARE: {', '.join(o['only_are']) or '(none)'}")
    print(f"only SHOULD: {', '.join(o['only_should']) or '(none)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())