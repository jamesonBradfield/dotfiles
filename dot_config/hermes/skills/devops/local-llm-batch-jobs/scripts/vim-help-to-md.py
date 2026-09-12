#!/usr/bin/env python3
"""Convert Vim/Neovim runtime help (*.txt, Vim help format) into markdown for RAG ingestion.

Usage: vim-help-to-md.py <srcdir> <outdir>      e.g. vim-help-to-md.py /usr/share/nvim/runtime/doc ~/nvim-docs-md

Vim help quirks handled:
  - header rule lines ("=====") followed by "1. Title   *tag*"  -> "## Title"
  - tag lines (*tag* / |tag|) kept inline: they are how users search
  - example blocks: a line ending in '>' opens, a line starting with '<' closes -> fenced code
  - tab indentation inside examples -> 4 spaces

PITFALL (cost a wasted run): sanitize the file BASE name only. Sanitizing the joined output
path rewrites its separators and writes every file under a name derived from the whole path,
into the CWD.
"""
import os, re, sys, glob


def convert(text):
    lines = text.split('\n')
    out = []
    i = 0
    in_code = False
    while i < len(lines):
        ln = lines[i].rstrip()
        # section rule: a line of mostly '=' (or '-') followed by "N. Title   *tag*"
        if re.fullmatch(r'[=\-]{20,}', ln.strip()):
            nxt = lines[i + 1].rstrip() if i + 1 < len(lines) else ''
            m = re.match(r'^\s*(\d+(?:\.\d+)*\.?\s+.*?)(?:\s+\*([^*]+)\*)?\s*$', nxt)
            if m and nxt.strip():
                title = re.sub(r'\s+', ' ', m.group(1)).strip()
                tag = m.group(2)
                out.append('')
                out.append(f'## {title}' + (f' *{tag}*' if tag else ''))
                out.append('')
                i += 2
                continue
            i += 1
            continue
        # code block open: line ends with '>' (not a tag/anchor line)
        if not in_code and ln.endswith('>') and len(ln) > 1 and not ln.strip().startswith('*'):
            out.append('```')
            in_code = True
            i += 1
            continue
        if in_code and re.match(r'^<', ln.strip()):
            out.append('```')
            in_code = False
            i += 1
            continue
        if in_code:
            out.append(ln.replace('\t', '    '))
            i += 1
            continue
        out.append(ln)
        i += 1
    if in_code:
        out.append('```')
    body = re.sub(r'\n{3,}', '\n\n', '\n'.join(out))
    return body.strip()


def title_for(path, body):
    name = os.path.basename(path)
    first = body.split('\n', 1)[0] if body else ''
    m = re.match(r'^\*([^*]+)\*', first.strip())
    if m:
        return m.group(1)
    return name[:-4] if name.endswith('.txt') else name


def main():
    src, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    written, total = [], 0
    for f in sorted(glob.glob(os.path.join(src, '*.txt'))):
        try:
            text = open(f, encoding='utf-8', errors='replace').read()
        except Exception as e:
            print('skip', f, e)
            continue
        body = convert(text)
        name = os.path.basename(f)
        title = title_for(f, body)
        doc = (f'# Vim/Neovim help: {title}\n\n'
               f'- source: {name}\n'
               f'- origin: editor runtime documentation\n\n'
               f'## Content\n\n{body}\n')
        base = re.sub(r'[^\w.\-]+', '_', title) or name        # BASE name only — see pitfall
        open(os.path.join(outdir, base + '.md'), 'w').write(doc)
        written.append((base + '.md', len(doc)))
        total += len(doc)
    print(f'converted {len(written)} files, {total/1e6:.2f} MB -> {outdir}')
    for n, s in sorted(written, key=lambda x: -x[1])[:8]:
        print(f'  {s/1000:7.0f} KB  {n}')


if __name__ == '__main__':
    main()
