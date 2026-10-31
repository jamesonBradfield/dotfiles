# ariadne-compactor

Hermes context engine plugin (amnesic compaction) for surgical code repair.

## config.yaml

```yaml
context:
  engine: ariadne
```

Enable the plugin in `plugins.enabled`:

```yaml
plugins:
  enabled:
    - ariadne-compactor
```

## .hermes.md hint

Prefer ariadne_skeletonize over full reads; use ariadne_track_symbols to enter batch mode; apply via ariadne_actuate_splice.

## Dependencies

```bash
pip install tree-sitter tree-sitter-rust tree-sitter-python ast-grep-py
pip install -e /home/jamesontb/projects/ariadne
```

## Subtle edge cases

1. Byte-offset drift: tracking multiple symbols in one file and actuating an earlier one must shift later nodes' byte ranges.
2. LF/markdown fences: new_code is normalized to LF and rejected if it contains markdown fences.
```