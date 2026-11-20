#!/usr/bin/env python3
"""Verify every quoted span in 58-eos-recipes.md against fetched arXiv HTML.

For each (paper, quote) pair, strip the HTML to text, normalise whitespace,
and report FOUND / NOT FOUND plus surrounding context. No network here.
"""
import json
import os
import re
import sys
from html.parser import HTMLParser

FETCH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fetch")


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self.skip:
            self.skip -= 1
        if tag in ("p", "div", "li", "h1", "h2", "h3", "h4", "br", "tr", "td"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def load_text(arxiv_id):
    path = os.path.join(FETCH, f"html_{arxiv_id}.html")
    if not os.path.exists(path):
        return None
    raw = open(path, encoding="utf-8", errors="replace").read()
    p = TextExtractor()
    p.feed(raw)
    txt = "".join(p.parts)
    txt = txt.replace("\u00ad", "").replace("\u200b", "")
    txt = re.sub(r"-\n", "", txt)          # de-hyphenate line breaks
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"\s*\n\s*", " ", txt)
    return txt


def norm(s):
    s = s.replace("\u00ad", "").replace("\u200b", "")
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()


def find(text, quote, window=260):
    t, q = norm(text), norm(quote)
    i = t.find(q)
    if i < 0:
        return None
    return t[max(0, i - window // 3): i + len(q) + window]


def main():
    claims = json.load(open(sys.argv[1], encoding="utf-8"))
    texts = {}
    ok = bad = 0
    for c in claims:
        aid = c["arxiv"]
        if aid not in texts:
            texts[aid] = load_text(aid)
        txt = texts[aid]
        if txt is None:
            print(f"[NO-FETCH ] {aid}  {c['label']}")
            bad += 1
            continue
        ctx = find(txt, c["quote"])
        if ctx:
            ok += 1
            print(f"[FOUND    ] {aid}  {c['label']}")
            print(f"            QUOTE: {c['quote'][:150]}")
            print(f"            CTX  : ...{ctx[:420]}...")
        else:
            bad += 1
            print(f"[NOT-FOUND] {aid}  {c['label']}")
            print(f"            QUOTE: {c['quote'][:200]}")
    print(f"\n=== {ok} found / {bad} not found / {ok+bad} checked ===")


if __name__ == "__main__":
    main()
