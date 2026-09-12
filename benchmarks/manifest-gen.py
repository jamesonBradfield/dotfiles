#!/usr/bin/env python3
"""Build MANIFEST.md + manifest.json for ~/benchmarks: what each script is, whether
anything still calls it, and a proposed verdict for the cleanup.

Read-only. Safe to re-run; it only writes the two manifest files.

    python3 ~/benchmarks/manifest-gen.py [--json]
"""
import glob
import json
import os
import re
import subprocess
import time

B = os.path.expanduser('~/benchmarks')
LMCTL = os.path.expanduser('~/.local/bin/lmctl')
REF_SEARCH = [
    LMCTL,
    os.path.expanduser('~/.config/systemd/user'),
    os.path.expanduser('~/.config/hermes/config.yaml'),
    os.path.expanduser('~/.config/hermes/AGENTS.md'),
    os.path.expanduser('~/.config/hermes/plugins'),
    os.path.expanduser('~/.config/hermes/skills'),
    os.path.expanduser('$HOME/.config/hermes/skills'),
    os.path.join(B, '*'),
]


def read(path, limit=200000):
    try:
        with open(path, errors='ignore') as f:
            return f.read(limit)
    except Exception:
        return ''


def purpose(path):
    """First meaningful line of the script's own header/docstring."""
    txt = read(path, 4000)
    lines = txt.splitlines()
    if txt.startswith('#!'):
        lines = lines[1:]
    for ln in lines:
        s = ln.strip()
        if not s or s in ('#', '"""', "'''"):
            continue
        s = re.sub(r'^#+\s*', '', s)
        s = re.sub(r'^(?:\"\"\"|\'\'\')', '', s).strip()
        if s.startswith('#!/') or s.startswith('-*-'):
            continue
        if s and not s.startswith(('import ', 'from ', 'set -', 'set -u')):
            return s[:150]
    return ''


_CACHE = None


def build_cache():
    """Read every candidate haystack file ONCE (the skills trees are thousands of files;
    re-reading them per script would take minutes)."""
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    files = set()
    for pat in REF_SEARCH:
        for p in (glob.glob(pat) if any(c in pat for c in '*?') else [pat]):
            if os.path.isdir(p):
                for root, _, fs in os.walk(p):
                    for f in fs:
                        files.add(os.path.join(root, f))
            elif os.path.isfile(p):
                files.add(p)
    cache = {}
    ignore = {'MANIFEST.md', 'manifest.json'}       # these mention every script by design
    for fp in files:
        if os.path.basename(fp) in ignore:
            continue
        try:
            if os.path.getsize(fp) > 400000:
                continue
        except OSError:
            continue
        cache[fp] = read(fp, 100000)
    _CACHE = cache
    return cache


def referenced_by(name):
    """Which files outside the script mention it."""
    hits = []
    for fp, txt in build_cache().items():
        if os.path.basename(fp) != name and name in txt:
            hits.append(fp)
    return sorted(set(hits))


def ref_kind(fp):
    """A reference in executable/config/doc = a real dependency. A reference in a .log/.csv/
    .json artefact = evidence the script RAN, not a dependency. Conflating the two is what
    makes a 'used' script look load-bearing."""
    ext = os.path.splitext(fp)[1].lower()
    base = os.path.basename(fp)
    if base == 'lmctl':
        return 'lmctl'
    if ext == '.service' or '/systemd/' in fp:
        return 'unit'
    if ext in ('.sh', '.py'):
        return 'script'
    if base.startswith('SKILL') or '/skills/' in fp:
        return 'skill'
    if ext in ('.md', '.yaml', '.yml', '.toml', '.json') and '/skills/' not in fp:
        return 'config'
    if ext in ('.log', '.err', '.csv', '.samples', '.tsv', '.json', '.txt'):
        return 'artefact'
    return 'other'


def main():
    scripts = sorted(f for f in os.listdir(B)
                     if f.endswith(('.sh', '.py')) and os.path.isfile(os.path.join(B, f)))
    now = time.time()
    rows = []
    for s in scripts:
        p = os.path.join(B, s)
        st = os.stat(p)
        age_days = (now - st.st_mtime) / 86400
        refs = referenced_by(s)
        kinds = {}
        for r in refs:
            k = ref_kind(r)
            if k == 'artefact':
                continue                      # evidence of use, not dependency
            kinds.setdefault(k, []).append(os.path.relpath(r, os.path.expanduser('~')))
        real = sorted(k for k in kinds if k != 'other')
        # did it produce artefacts? (evidence it was actually run)
        stem = s.rsplit('.', 1)[0]
        artefacts = sorted({os.path.basename(a) for pat in
                            (stem + '.*.log', stem + '.log', stem + '.*.csv', stem + '.csv',
                             stem + '.*.json', stem + '.samples', stem + '*.samples', stem + '*.log')
                            for a in glob.glob(os.path.join(B, pat))
                            if not a.endswith(('.sh', '.py'))})
        art_age = None
        if artefacts:
            try:
                art_age = round((now - max(os.path.getmtime(os.path.join(B, a)) for a in artefacts)) / 86400, 1)
            except OSError:
                pass
        if 'lmctl' in real:
            verdict = 'KEEP-WRAPPED'
        elif 'unit' in real:
            verdict = 'KEEP-UNIT'
        elif 'skill' in real or 'script' in real or 'config' in real:
            verdict = 'FOLD-INTO-LMCTL'
        elif artefacts:
            verdict = 'RAN-ONCE'                 # results already extracted
        else:
            verdict = 'NEVER-RAN'                # no dependency and no output
        rows.append(dict(name=s, purpose=purpose(p), size=st.st_size,
                         mtime=time.strftime('%m-%d %H:%M', time.localtime(st.st_mtime)),
                         age_days=round(age_days, 1), refs=kinds, real=real,
                         artefacts=artefacts, artefact_age_days=art_age, verdict=verdict))

    order = ['KEEP-WRAPPED', 'KEEP-UNIT', 'FOLD-INTO-LMCTL', 'RAN-ONCE', 'NEVER-RAN']
    meaning = {
        'KEEP-WRAPPED': 'lmctl already calls it - keep as the tested path',
        'KEEP-UNIT': 'a systemd unit runs it - load-bearing',
        'FOLD-INTO-LMCTL': 'a skill or another script tells the agent to run it, but no CLI verb exists',
        'RAN-ONCE': 'nothing depends on it; it produced its artefact already (result is on disk)',
        'NEVER-RAN': 'nothing depends on it and it left no output',
    }
    counts = {v: sum(1 for r in rows if r['verdict'] == v) for v in order}
    out = ['# ~/benchmarks manifest', '',
           f'Generated {time.strftime("%Y-%m-%d %H:%M")} by manifest-gen.py - {len(rows)} scripts.', '',
           'Verdicts are proposals for review, not decisions. Nothing here deletes anything.',
           'A mention inside a .log/.csv is counted as evidence the script RAN, not as a dependency.',
           '',
           '| verdict | count | meaning |', '|---|---|---|']
    for v in order:
        out.append(f'| {v} | {counts[v]} | {meaning[v]} |')
    out.append('')
    for v in order:
        group = [r for r in rows if r['verdict'] == v]
        if not group:
            continue
        out += [f'## {v} ({len(group)})', '']
        for r in sorted(group, key=lambda r: r['name']):
            out.append(f'- **{r["name"]}** ({r["size"]:,} B, mtime {r["mtime"]})')
            if r['purpose']:
                out.append(f'  - {r["purpose"]}')
            for k in ('lmctl', 'unit', 'skill', 'script', 'config'):
                if k in r['refs']:
                    out.append(f'  - {k}: {", ".join(r["refs"][k][:3])}')
            if r['artefacts']:
                extra = f' (last {r["artefact_age_days"]}d ago)' if r['artefact_age_days'] is not None else ''
                out.append(f'  - ran, output: {", ".join(r["artefacts"][:3])}{extra}')
        out.append('')
    with open(os.path.join(B, 'MANIFEST.md'), 'w') as f:
        f.write('\n'.join(out))
    with open(os.path.join(B, 'manifest.json'), 'w') as f:
        json.dump({'generated': time.strftime('%Y-%m-%dT%H:%M:%S'), 'counts': counts,
                   'scripts': rows}, f, indent=1)
    print(f"  wrote {B}/MANIFEST.md and manifest.json")
    for v in order:
        print(f"    {v:<18} {counts[v]}")
    print(f"    {'TOTAL':<18} {len(rows)}")


if __name__ == '__main__':
    main()
