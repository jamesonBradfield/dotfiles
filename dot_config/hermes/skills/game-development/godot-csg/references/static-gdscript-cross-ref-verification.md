# Static GDScript Cross-Reference Verification

When working on editor plugins (docks, gizmos, tool modes) that can't run
headlessly, a fast static cross-reference check catches wiring bugs before
Godot even opens. Write a throwaway Python script that reads the `.gd` files
and checks:

## Checks worth running

1. **Signal wiring**: every `.connect(TARGET_METHOD)` resolves to a `func
   TARGET_METHOD()` definition. Filter out Godot builtin signal names
   (`toggled`, `value_changed`, `pressed`, etc.).

2. **Handler existence**: each new callback you added actually has a `func`.

3. **API surface parity**: for any class you're calling into (e.g.
   `MaterialPreset`), verify the methods you call (`apply_to`,
   `capture_from`) are defined.

4. **Export parity**: if a Resource class has `@export var`s that
   `capture_from`/`apply_to` touch, verify the names match.

5. **Var declaration**: every UI reference variable is declared.

6. **API gotcha probes**: check for known wrong patterns.
   Example: `EditorFileSystem.get_filesystem().filesystem_changed` —
   `filesystem_changed` is on the singleton, not the directory.

## Implementation template

```python
import re, sys
from pathlib import Path

dock = Path(sys.argv[1]).read_text()
preset = Path(sys.argv[2]).read_text()
fail = False

def check(desc, ok):
    global fail
    print(f"  {'PASS' if ok else 'FAIL'}  {desc}")
    if not ok:
        fail = True

# Signal targets
signal_targets = set(re.findall(r'\.connect\((\w+)\)', dock))
defs = set(re.findall(r'^func (\w+)\(', dock, re.MULTILINE))
builtins = {'toggled','value_changed','resource_changed','selection_changed',
            'filesystem_changed','pressed','item_selected'}
for t in sorted(signal_targets - builtins):
    check(f"signal -> {t}() defined", t in defs)

# ... add per-project checks ...

sys.exit(1 if fail else 0)
```

## Usage

Write to `$TEMP/hermes-verify-<topic>.py`, run with `sys.executable`,
print stdout, clean up. Exit code 0 = all checks passed. All 31 checks
passing with exit 0 on the preset-UI dock wiring is the target bar.


## Pattern-presence checks (lighter alternative)

When you only need to verify that specific code strings survived a patch
series (vs full signal-wiring cross-reference), a simpler string-in-file
check is faster and catches the most common failure mode — sibling subagents
reverting each other's changes:

```python
checks = {
    "allow_merge export": '@export var allow_merge: bool = true',
    "_get_overlap_mode func": 'func _get_overlap_mode() -> String:',
    "Last Drawn Wins branch": '_get_overlap_mode() == "Last Drawn Wins"',
}
for label, needle in checks.items():
    ok = needle in content
    print(f"  {'OK' if ok else 'MISSING'}  {label}")
```

Combine with structural checks (e.g. verify a `return` appears within N lines
of a guard clause) for defense against partial edits. This approach catches
the sibling-subagent-conflict problem where multi-agent sessions silently
revert or clobber each other's patches to shared files.
