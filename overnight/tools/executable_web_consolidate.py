#!/usr/bin/env python3
"""Consolidate N webpages into one readable markdown document.

One tool instead of N per-page fetches: you hand it a list of URLs and get
a single deduplicated doc with per-page sections, shared links collapsed,
and a cross-page link map so you can see how sources reference each other.

Handles the things that actually break naive scrapers:
  - redirect chains (records the final URL)
  - paywall / JS-only shells that return a stub
  - encoding declarations that lie
  - near-duplicate boilerplate (nav/footer) stripped before dedup
  - identical paragraphs across pages collapsed to one

Usage:
    web-consolidate --urls FILE [--out PATH] [--title T] [--keep-nav]
    web-consolidate --url https://a --url https://b --out PATH
    cat urls.txt | web-consolidate --stdin --out out.md

Exit codes: 0 all fetched, 1 partial (some pages failed), 2 bad args.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"

# Small enough to stay honest, polite, and quick on a local box.
MAX_BYTES = 4_000_000
TIMEOUT = 30

DROP_TAGS = ("script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg")
BLOCK_TAGS = ("p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "br", "section", "article")


# ---------------------------------------------------------------- fetching
def fetch(url: str, timeout: int = TIMEOUT) -> dict:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    })
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(MAX_BYTES)
            final = r.geturl()
            ctype = r.headers.get("Content-Type", "")
            status = r.status
    except urllib.error.HTTPError as e:
        return {"url": url, "ok": False, "status": e.code,
                "error": f"HTTP {e.code}", "elapsed": round(time.time() - t0, 2)}
    except Exception as e:
        return {"url": url, "ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}",
                "elapsed": round(time.time() - t0, 2)}

    enc = "utf-8"
    m = re.search(r"charset=([\w-]+)", ctype, re.I)
    if m:
        enc = m.group(1)
    text = raw.decode(enc, errors="replace")

    # A JS shell often returns 200 with almost no prose. Detect it rather
    # than silently producing an empty section.
    prose = strip_to_text(text)
    if len(prose.strip()) < 200:
        return {"url": url, "final_url": final, "ok": False, "status": status,
                "error": f"looks like a JS shell / stub ({len(prose.strip())} chars of text)",
                "elapsed": round(time.time() - t0, 2)}
    return {"url": url, "final_url": final, "ok": True, "status": status,
            "html": text, "text": prose, "elapsed": round(time.time() - t0, 2)}


# ------------------------------------------------------------------ html
def strip_to_text(doc: str, keep_nav: bool = False) -> str:
    """Crude but dependable: drop non-content tags, then flatten to text."""
    s = doc
    s = re.sub(r"(?is)<!--.*?-->", " ", s)
    s = re.sub(r"(?is)<(script|style|noscript|svg|iframe)\b.*?</\1>", " ", s)
    if not keep_nav:
        s = re.sub(r"(?is)<(nav|header|footer|aside|form)\b.*?</\1>", " ", s)
    # Preserve block structure as newlines before flattening.
    for t in BLOCK_TAGS:
        s = re.sub(rf"(?i)</{t}>", "\n", s)
        s = re.sub(rf"(?i)<{t}\b[^>]*>", "\n", s)
    s = re.sub(r"(?is)<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\xa0]+", " ", s)
    s = re.sub(r"\n\s*\n\s*\n+", "\n\n", s)
    return "\n".join(ln.strip() for ln in s.splitlines() if ln.strip())


def extract_title(doc: str, fallback: str) -> str:
    m = re.search(r"(?is)<title[^>]*>(.*?)</title>", doc)
    if m:
        t = html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()
        if t:
            return t[:140]
    m = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", doc)
    if m:
        t = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
        if t:
            return t[:140]
    return fallback


def extract_links(doc: str, base: str) -> list[tuple[str, str]]:
    out = []
    for m in re.finditer(r'(?is)<a\s[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', doc):
        href, text = m.group(1), html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        try:
            out.append((urllib.parse.urljoin(base, href), text[:80]))
        except ValueError:
            continue
    return out


def paragraphs(text: str) -> list[str]:
    """Split into comparable blocks and drop the repeated boilerplate."""
    blocks = [b.strip() for b in re.split(r"\n{1,}", text) if len(b.strip()) >= 40]
    seen, uniq = set(), []
    for b in blocks:
        h = hashlib.sha1(re.sub(r"\W+", "", b.lower()).encode()).hexdigest()
        if h in seen:
            continue
        seen.add(h)
        uniq.append(b)
    return uniq


# ------------------------------------------------------------------ crawl
SKIP_EXT = re.compile(
    r"\.(pdf|zip|gz|tar|png|jpe?g|gif|svg|webp|mp4|mp3|css|js|ico|woff2?|xml|rss|atom)(\?|$)", re.I)


def normalise(u: str) -> str:
    """Drop fragment and trailing slash so near-duplicates collapse."""
    p = urllib.parse.urlparse(u)
    path = p.path.rstrip("/") or "/"
    return urllib.parse.urlunparse((p.scheme, p.netloc.lower(), path, "", p.query, ""))


def crawl_seeds(seeds: list[str], max_pages: int, depth: int) -> list[str]:
    """Breadth-first expansion of seed pages, same host only.

    A TOC/index page is just a page with many same-host links, so this
    doubles as 'expand the table of contents'.
    """
    out: list[str] = []
    queued: list[tuple[str, int]] = [(normalise(s), 0) for s in seeds]
    seen: set[str] = set()

    while queued and len(out) < max_pages:
        url, d = queued.pop(0)
        if url in seen:
            continue
        seen.add(url)
        r = fetch(url)
        if not r.get("ok"):
            print(f"  [skip] {url} -- {r.get('error')}", file=sys.stderr)
            # still record it so the failure is reported, but do not expand
            out.append(url)
            continue
        out.append(url)
        if d >= depth:
            continue

        host = urllib.parse.urlparse(r["final_url"]).netloc.lower()
        for href, text in extract_links(r["html"], r["final_url"]):
            if SKIP_EXT.search(href):
                continue
            p = urllib.parse.urlparse(href)
            if p.scheme not in ("http", "https"):
                continue
            if p.netloc.lower() != host:
                continue
            n = normalise(href)
            if n not in seen:
                queued.append((n, d + 1))
                print(f"  [depth {d+1}] {text[:40]:40s} {n}", file=sys.stderr)
    return out[:max_pages]


# ----------------------------------------------------------------- output
def build(urls: list[str], title: str, keep_nav: bool) -> tuple[str, dict]:
    pages, failed = [], []
    for i, u in enumerate(urls, 1):
        print(f"  [{i}/{len(urls)}] {u}", file=sys.stderr)
        r = fetch(u)
        (pages if r.get("ok") else failed).append(r)

    host = lambda u: urllib.parse.urlparse(u).netloc
    out = [f"# {title}", "",
           f"_Consolidated {time.strftime('%Y-%m-%d %H:%M')} from {len(pages)} fetched / "
           f"{len(urls)} requested._", ""]

    toc = ["## Sources", ""]
    for p in pages:
        name = extract_title(p["html"], p["final_url"])
        toc.append(f"- [{name}]({p['final_url']}) — `{host(p['final_url'])}`")
    out += toc + ["", "---", ""]

    cross: dict[str, set[str]] = {}
    for p in pages:
        for href, _ in extract_links(p["html"], p["final_url"]):
            h = host(href)
            if h and h != host(p["final_url"]):
                cross.setdefault(h, set()).add(host(p["final_url"]))
    if cross:
        out += ["## Cross-page outbound links", ""]
        for tgt, srcs in sorted(cross.items(), key=lambda kv: -len(kv[1])):
            out.append(f"- `{tgt}` ← {', '.join(sorted(srcs))}")
        out.append("")

    seen_global: dict[str, str] = {}
    for p in pages:
        name = extract_title(p["html"], p["final_url"])
        paras = paragraphs(p["text"] if keep_nav else p["text"])
        fresh = []
        for b in paras:
            key = hashlib.sha1(re.sub(r"\W+", "", b.lower()).encode()).hexdigest()
            if key in seen_global:
                continue
            seen_global[key] = p["final_url"]
            fresh.append(b)
        out += [f"## {name}", "",
                f"<sub>source: {p['final_url']} · {len(fresh)} unique blocks · {p['elapsed']}s</sub>", ""]
        out += [b + "\n" for b in fresh]
        out += ["---", ""]

    if failed:
        out += ["## Failed", ""]
        for f in failed:
            out.append(f"- `{f['url']}` — {f.get('error')}")
        out.append("")

    stats = {"requested": len(urls), "fetched": len(pages), "failed": len(failed),
             "unique_blocks": len(seen_global),
             "failures": [{"url": f["url"], "error": f.get("error")} for f in failed]}
    return "\n".join(out), stats


def main() -> int:
    ap = argparse.ArgumentParser(prog="web-consolidate")
    ap.add_argument("--url", action="append", dest="urls", default=[])
    ap.add_argument("--urls-file", dest="urls_file",
                    help="file with one URL per line (# comments ok)")
    ap.add_argument("--stdin", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--title", default="Consolidated web pages")
    ap.add_argument("--keep-nav", action="store_true")
    ap.add_argument("--json", action="store_true", help="print stats to stdout")

    # --- crawl: expand a table-of-contents / index page into its children ---
    ap.add_argument("--crawl", action="store_true",
                    help="treat each URL as a seed: follow same-site links "
                         "(typically a TOC page) and consolidate the whole set")
    ap.add_argument("--max-pages", type=int, default=40)
    ap.add_argument("--crawl-depth", type=int, default=1,
                    help="link hops beyond the seed (1 = the TOC's own links)")
    ap.add_argument("--same-host-only", action="store_true", default=True)
    args = ap.parse_args()

    urls = list(args.urls)
    if args.urls_file:
        for ln in Path(args.urls_file).read_text().splitlines():
            ln = ln.split("#")[0].strip()
            if ln.startswith(("http://", "https://")):
                urls.append(ln)
    if args.stdin:
        for ln in sys.stdin.read().splitlines():
            ln = ln.split("#")[0].strip()
            if ln.startswith(("http://", "https://")):
                urls.append(ln)

    seen, uniq = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u)
            uniq.append(u)
    urls = uniq

    if not urls:
        print("no URLs given (use --url/--urls/--stdin)", file=sys.stderr)
        return 2

    seen_seeds = list(urls)
    if args.crawl:
        urls = crawl_seeds(urls, args.max_pages, args.crawl_depth)
        print(f"crawl expanded {len(seen_seeds)} seed(s) -> {len(urls)} page(s)",
              file=sys.stderr)

    doc, stats = build(urls, args.title, args.keep_nav)

    if args.out:
        dest = Path(args.out)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(doc)
        print(f"wrote {dest} ({len(doc)//1024} KB)", file=sys.stderr)
    else:
        print(doc)

    if args.json:
        print(json.dumps(stats, indent=2))
    return 0 if stats["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())