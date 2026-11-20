#!/usr/bin/env python3
"""Minimal markdown -> HTML. No third-party deps on this box.

Deliberately small: headings, lists, code fences, blockquotes, rules,
tables, bold/italic/code, links. Enough for runbooks and reports, and it
cannot execute anything from the source text (everything is escaped first).
"""
from __future__ import annotations

import html
import re
import urllib.parse


def _inline(s: str, token: str | None = None) -> str:
    s = html.escape(s, quote=False)
    # code spans first so their contents are not further transformed
    spans: list[str] = []

    def stash(m: re.Match) -> str:
        spans.append(m.group(1))
        return f"\x00{len(spans)-1}\x00"

    s = re.sub(r"`([^`]+)`", stash, s)

    tq = f"&token={urllib.parse.quote(token)}" if token else ""

    # Wikilinks: [[target]] or [[target|label]]
    def link_wiki(m: re.Match) -> str:
        raw = m.group(1).strip()
        if "|" in raw:
            target, label = raw.split("|", 1)
            target, label = target.strip(), label.strip()
        else:
            target, label = raw, raw
        if not target.endswith(".md") and "/" not in target:
            target_path = f"/doc?p=/home/jamesontb/overnight/reports/{target}.md{tq}"
        elif target.endswith(".md") and not target.startswith("/"):
            target_path = f"/doc?p=/home/jamesontb/overnight/reports/{target}{tq}"
        elif target.startswith("/"):
            target_path = f"/doc?p={target}{tq}"
        else:
            target_path = f"/doc?p={target}{tq}"
        return f'<a class="wiki-link" href="{target_path}">{label}</a>'

    s = re.sub(r"\[\[([^\]]+)\]\]", link_wiki, s)

    # Standard Markdown links [text](url)
    def link_md(m: re.Match) -> str:
        txt, url = m.group(1), m.group(2)
        if re.match(r"^(https?://|ftp://)", url, re.I):
            return f'<a href="{url}" target="_blank" rel="noopener">{txt}</a>'
        if url.startswith("file://"):
            clean = url[7:]
            while clean.startswith("/"):
                clean = clean[1:]
            clean = "/" + clean
            m_md = re.match(r"^(.*?\.md)(#.*)?$", clean)
            if m_md:
                return f'<a href="/doc?p={m_md.group(1)}{tq}{m_md.group(2) or ""}">{txt}</a>'
            return f'<a href="/doc?p={clean}{tq}">{txt}</a>'
        m_md = re.match(r"^(.*?\.md)(#.*)?$", url)
        if m_md:
            return f'<a href="/doc?p={m_md.group(1)}{tq}{m_md.group(2) or ""}">{txt}</a>'
        return f'<a href="{url}">{txt}</a>'

    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link_md, s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", s)
    s = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", s)
    for i, c in enumerate(spans):
        s = s.replace(f"\x00{i}\x00", f"<code>{c}</code>")
    return s


def _strip_metadata_block(md: str) -> str:
    """Drop a `---`-fenced metadata block that sits below an intro heading.

    Report generators write the title as an H1, then a rule, then title/tags
    keys, then a rule. render() only stripped frontmatter at byte 0, so that
    second copy of the header rendered as loose prose ("title: ... tags: ...").
    Only strips when every line inside the fence looks like metadata.
    """
    lines = md.splitlines()
    meta_key = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*\s*:\s*\S")
    for start in range(min(len(lines), 20)):
        if lines[start].strip() != "---":
            continue
        for end in range(start + 2, min(len(lines), start + 25)):
            if lines[end].strip() != "---":
                continue
            inner = [ln for ln in lines[start + 1 : end] if ln.strip()]
            if not inner or not all(meta_key.match(ln.strip()) for ln in inner):
                break
            keys = {ln.split(":", 1)[0].strip().lower() for ln in inner}
            if not keys & {"title", "tags", "date", "author", "status", "summary", "slug"}:
                break
            return "\n".join(lines[:start] + lines[end + 1 :]).lstrip("\r\n")
    return md


def _is_block_start(lines: list[str], i: int) -> bool:
    """True if lines[i] begins a block other than a paragraph continuation.

    The renderer joins hard-wrapped prose lines into one <p>; this predicate is
    what tells it where the prose stops. Keep it in step with the dispatch order
    in render(): fence, table, heading, rule, comment, blockquote, list.
    """
    ln = lines[i]
    if not ln.strip():
        return True
    s = ln.lstrip()
    if s.startswith("```") or s.startswith(">") or s.startswith("<!--"):
        return True
    if re.match(r"^#{1,6}\s", ln):
        return True
    if re.match(r"^\s*(---+|\*\*\*+|___+)\s*$", ln):
        return True
    if re.match(r"^\s*(?:[-*+]|\d+\.)\s+", ln):
        return True
    if "|" in ln and i + 1 < len(lines) and re.match(r"^\s*\|?[\s:\-|]+\|[\s:\-|]*$", lines[i + 1]):
        return True
    return False


def _table(rows: list[str], token: str | None = None) -> str:
    def cells(line: str) -> list[str]:
        return [c.strip() for c in line.strip().strip("|").split("|")]

    header = cells(rows[0])
    body = [cells(r) for r in rows[2:]] if len(rows) > 2 else []
    out = ["<table><thead><tr>"]
    out += [f"<th>{_inline(h, token=token)}</th>" for h in header]
    out.append("</tr></thead><tbody>")
    for r in body:
        out.append("<tr>" + "".join(f"<td>{_inline(c, token=token)}</td>" for c in r) + "</tr>")
    out.append("</tbody></table>")
    return f'<div class="table-wrap">{"".join(out)}</div>'


def render(md: str, token: str | None = None) -> str:
    # Cleanly strip leading YAML frontmatter block so metadata isn't rendered as prose
    if md.startswith("---"):
        parts = md.split("---", 2)
        if len(parts) >= 3:
            md = parts[2].lstrip("\r\n")

    md = _strip_metadata_block(md)

    lines = md.splitlines()
    out: list[str] = []
    i = 0
    in_list = False

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    while i < len(lines):
        ln = lines[i]

        # fenced code
        if ln.lstrip().startswith("```"):
            close_list()
            lang = ln.strip()[3:].strip()
            i += 1
            buf = []
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            if lang == "mermaid":
                out.append(f'<pre class="mermaid">\n{chr(10).join(buf)}\n</pre>')
                continue
            cls = f' class="lang-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(buf))}</code></pre>")
            continue

        # table: header row followed by a separator row
        if "|" in ln and i + 1 < len(lines) and re.match(r"^\s*\|?[\s:\-|]+\|[\s:\-|]*$", lines[i + 1]):
            close_list()
            buf = [ln, lines[i + 1]]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                buf.append(lines[i])
                i += 1
            out.append(_table(buf, token=token))
            continue

        if not ln.strip():
            close_list()
            i += 1
            continue

        m = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if m:
            close_list()
            lvl = len(m.group(1))
            out.append(f"<h{lvl}>{_inline(m.group(2), token=token)}</h{lvl}>")
            i += 1
            continue

        if re.match(r"^\s*(---+|\*\*\*+|___+)\s*$", ln):
            close_list()
            out.append("<hr>")
            i += 1
            continue

        # html comments: drop them entirely (they hold prompts, not prose)
        if ln.lstrip().startswith("<!--"):
            close_list()
            while i < len(lines) and "-->" not in lines[i]:
                i += 1
            i += 1
            continue

        if ln.lstrip().startswith(">"):
            close_list()
            buf = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                buf.append(lines[i].lstrip()[1:].lstrip())
                i += 1
            out.append(f"<blockquote>{render(chr(10).join(buf), token=token)}</blockquote>")
            continue

        m = re.match(r"^\s*(?:[-*+]|\d+\.)\s+(.*)$", ln)
        if m:
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(m.group(1), token=token)}</li>")
            i += 1
            continue

        # Continuation of a hard-wrapped list item: fold into the open <li>
        # rather than emitting a stray paragraph after the list.
        if in_list and not _is_block_start(lines, i):
            parts: list[str] = []
            prev_hard = False
            while i < len(lines) and not _is_block_start(lines, i):
                raw = lines[i]
                if parts:
                    parts.append("\x02" if prev_hard else " ")
                parts.append(raw.strip())
                prev_hard = raw.endswith("  ")
                i += 1
            joined = _inline("".join(parts), token=token).replace("\x02", "<br>")
            out[-1] = out[-1][: -len("</li>")] + " " + joined + "</li>"
            continue

        close_list()

        # Prose: one <p> per paragraph, not per source line. Sources are
        # hard-wrapped at ~90 cols, so a per-line <p> turned every paragraph
        # into a stack of short ragged blocks. Two trailing spaces still force
        # a break (\x02 survives escaping, so it can become <br> afterwards).
        parts = []
        prev_hard = False
        while i < len(lines) and not _is_block_start(lines, i):
            raw = lines[i]
            if parts:
                parts.append("\x02" if prev_hard else " ")
            parts.append(raw.strip())
            prev_hard = raw.endswith("  ")
            i += 1
        out.append(f"<p>{_inline(''.join(parts), token=token).replace(chr(2), '<br>')}</p>")

    close_list()
    return "".join(out)