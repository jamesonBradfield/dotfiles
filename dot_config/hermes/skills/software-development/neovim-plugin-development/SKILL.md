---
name: neovim-plugin-development
description: Use when building or testing Neovim Lua plugins.
version: 0.1.0
platforms: [linux, macos, windows]
---

# Neovim plugin development

Build and test Lua plugins for Neovim 0.10+. Covers the low-level APIs that
specs and tutorials most often get WRONG, plus a headless test harness that
actually works.

## When to use
- Writing, extending, or debugging a Neovim Lua plugin.
- Testing plugin behavior with `nvim --headless`.
- Working with `vim.on_key`, `vim.fn.undotree`, or `nvim_feedkeys`.

For factual API questions, query the docs-rag MCP (`docs_query`, source
`nvim-docs`) FIRST — it indexes the live Neovim help. Verify signatures there
rather than trusting a spec doc; specs frequently get these three APIs wrong.

## Correct API semantics (verify, don't trust folklore)

### vim.on_key
- `vim.on_key(fn)` registers and returns a namespace id. `vim.on_key(fn, ns_id)`
  attaches to a namespace. `vim.on_key(nil, ns_id)` removes. `vim.on_key()` with
  no args returns the callback count.
- Callback signature is `fun(key, typed)`: `key` is post-mapping, `typed` is
  pre-mapping (raw). `typed` may be EMPTY for non-typed keys (mouse) or when a
  mapping consumed the same typed keys that produced a previous `key`.
- To CONSUME a key (block it from the editor), return the empty string `""`.
  Returning `true` DETACHES the callback — it is NOT a per-key consume flag.
- `keytrans(raw)` converts raw bytes to key-notation; `vim.keycode(keys)` is the
  inverse. Filter mouse with `kt:find('Mouse', 1, true)` / `'ScrollWheel'`.

### undotree
- `vim.fn.undotree([buf])` returns: `seq_cur` (current position in undo tree),
  `seq_last` (highest seq), `time_cur`, `save_last` (number of last file WRITE),
  `save_cur` (current position), `synced` (non-zero when last block synced),
  `entries` (list of `{seq, time, newhead, ...}`).
- PITFALL: specs often say "save_cur = when last committed to disk" — that is
  actually `save_last`.

### nvim_feedkeys
- `nvim_feedkeys(keys, mode, escape_ks)` is a BLOCKING call (unlike
  `nvim_input`). `escape_ks=false` when you already ran
  `nvim_replace_termcodes(keys, true, true, true)`.
- `mode` flags: `m` = remap (DEFAULT), `n` = do NOT remap, `t` = handle as if
  typed, `i` = insert at start of typeahead (not append), `x` = execute until
  typeahead empty, `!`, `L`.
- PITFALL: specs routinely reverse `n`/`m`. For faithful replay of PHYSICAL
  (pre-mapping) keys through the user's own mappings, use `'mx'` — NOT `'nx'`.

## Headless testing
- Invoke: `nvim --headless --clean --cmd 'set rtp^=<root>' -c 'luafile <root>/tests/smoke.lua'`.
  `--clean` implies `--noplugin`, which is fine — `require()` resolves from rtp.
- Self-locate the plugin root so the test runs from any cwd:
  `local root = debug.getinfo(1,'S').source:sub(2):gsub('[/\\]tests[/\\]smoke%.lua$','')`
  then `vim.opt.rtp:prepend(root)`.
- Use a tiny local `ok/eq` harness; exit `qa!` on pass, `cq!` on fail
  (`cq!` gives a non-zero exit code).

## CRITICAL pitfall: headless undo-tree sync
In headless mode, changes driven by `nvim_feedkeys` do NOT create undo-tree sync
points — every keystroke merges into ONE undo node. So `undotree().seq_cur`
never advances per command, and `:undo <seq>` cannot rewind to a mid-sequence
baseline. Any rewind-based feature (`:undo baseline_seq`) is IMPOSSIBLE to
validate via bulk feedkeys in a headless test.

- Real interactive sessions DO sync undo blocks between keystrokes, so rewind
  code is correct in production even when the headless test cannot show it.
- To force a sync in headless: `nvim_feedkeys('', 'x', false)` advances the undo
  block — but ONLY after an API change (`nvim_buf_set_lines`/`setline`). It does
  NOT break a block created by a prior `nvim_feedkeys`.
- Test strategy: validate keystroke logging + replay with feedkeys; validate
  `:undo <seq>` rewind SEPARATELY using API edits (`set_lines` + empty-feedkeys
  sync) that create real undo nodes.

## Lua module pitfall
If you expose a mutable callback field on the module (`M.on_entry`) but an
internal function reads a private `state.on_entry`, the wiring silently never
fires. Pick ONE home for mutable module fields — expose a setter, or read the
module field consistently everywhere.

## Async (vim.system + coroutine)
- `vim.system(cmd, opts, cb)` (0.10+); pass cmd as an argv LIST to avoid shell
  quoting. Wrap in a coroutine that yields and resumes in `cb` (via
  `vim.schedule`), then pump with `vim.wait(timeout, cond, interval)` to get
  blocking-looking semantics without freezing the UI.
- On Windows, use `{'cmd', '/c', 'echo x'}` for a shell one-liner (a bare
  `echo` is a builtin, not an executable).

See `references/headless-testing.md` for the full working harness, the
undo-sync discovery transcript, and a vim.system async echo test.
