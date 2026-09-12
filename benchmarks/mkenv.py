#!/usr/bin/env python3
"""Regenerate ~/.config/fish/conf.d/env.fish from the EXPORTED environment.

Why this rewrite exists: the first version parsed the *text* of ~/.bashrc and re-emitted each
value single-quoted. Fish single quotes are literal, so
`export HERMES_HOME="$HOME/.config/hermes"` became the 20-character string `$HOME/.config/hermes`
- a RELATIVE path. Every process launched from fish then resolved `<HERMES_HOME>/skills` against
its own CWD, which is how a real directory literally named `$HOME` (173 MB) grew under the
working directory, and why the agent and `hermes skills list` disagreed about which skills exist.

Rule: never rebuild a value from source text. Ask the shell that already expanded it.

Leaves the file mode 0600 (it holds tokens). Run: python3 ~/benchmarks/mkenv.py
"""
import os
import re
import subprocess
from pathlib import Path

BASHRC = Path.home() / ".bashrc"
OUT = Path.home() / ".config" / "fish" / "conf.d" / "env.fish"
NAME_RE = re.compile(r"^\s*export\s+([A-Za-z_][A-Za-z0-9_]*)=", re.M)
KEEP = re.compile(r"API|TOKEN|KEY|SECRET|HERMES")


def discover():
    names = {n for n in NAME_RE.findall(BASHRC.read_text()) if KEEP.search(n)}
    return sorted(names)


def expanded(names):
    """Login bash owns these exports - ask it for the expanded values."""
    script = "for n in " + " ".join(names) + '; do printf "%s\\0%s\\0" "$n" "${!n}"; done'
    out = subprocess.run(["bash", "-lc", script], capture_output=True, text=True, check=True).stdout
    parts = out.split("\0")
    return {parts[i]: parts[i + 1] for i in range(0, len(parts) - 1, 2)}


def fish_quote(v):
    """In fish, single quotes are literal; only \\ and ' need escaping."""
    return "'" + v.replace("\\", "\\\\").replace("'", "\\'") + "'"


def main():
    names = discover()
    vals = expanded(names)
    empty = [n for n in names if not vals.get(n)]
    lines = ["# generated from the exported environment (mkenv.py) - values are EXPANDED, not literal"]
    for n in names:
        if vals.get(n):
            lines.append(f"set -gx {n} {fish_quote(vals[n])}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n")
    os.chmod(OUT, 0o600)
    print(f"  wrote {OUT}")
    for n in names:
        v = vals.get(n)
        if v:
            print(f"    {n:<24} len={len(v):<4} looks_absolute={v.startswith('/')}")
    if empty:
        print("  skipped (empty in the environment): " + ", ".join(empty))


if __name__ == "__main__":
    main()
