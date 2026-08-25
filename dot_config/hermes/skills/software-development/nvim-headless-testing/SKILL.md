---
name: nvim-headless-testing
description: Use when writing or debugging headless Neovim plugin tests.
version: 0.1.0
author: mcraf
license: MIT
metadata:
  hermes:
    tags: [neovim, testing, headless, undo, feedkeys]
---

# Headless Neovim plugin testing

Write and debug tests that drive Neovim with `nvim --headless`. Use this when a
test fails on undo, redo, replay, or macro logic that depends on the undo tree.

## Run a test

```
nvim --headless --clean --cmd 'set rtp^=<plugin-root>' -c 'luafile <test>.lua'
```

- `--clean` skips user config and plugins. `require()` still resolves from rtp.
- Exit non-zero on failure: end the test with `vim.cmd(fail == 0 and 'qa!' or 'cq!')`.
  `cq!` exits with code 1.

## The core gotcha: no undo sync in headless

In headless mode Neovim does NOT sync undo blocks for changes made by
`nvim_feedkeys`. All keystrokes collapse into one undo node. This breaks any
test that depends on `undotree().seq_cur` or `:undo <seq>`:

- A baseline captured as `seq_cur` absorbs every later edit.
- `:undo <baseline_seq>` becomes a no-op or lands on the wrong node.

### Fix: force a sync with the undolevels toggle

Right after you establish the state to lock (the baseline), run:

```lua
vim.bo.undolevels = vim.bo.undolevels
```

Toggling the option to its own value makes Neovim's C core close the current
undo block. The baseline node locks, and later feedkeys changes branch off into
a new node.

This is a test-harness technique only. Do not put it in plugin code.

## feedkeys replay pattern

To drive edits deterministically:

```lua
local function feed(str)
  vim.api.nvim_feedkeys(
    vim.api.nvim_replace_termcodes(str, true, true, true),
    'mx',   -- m = remap, x = flush typeahead synchronously
    false
  )
  vim.wait(40, function() return false end, 10) -- flush vim.schedule callbacks
end
```

- Use `'mx'` to re-apply user mappings. Use `'nx'` to replay literal keys.
- `nvim_replace_termcodes(str, true, true, true)` converts `<Esc>`, `<BS>`, etc.
- Flush scheduled callbacks with `vim.wait(ms, function() return false end, 10)`.
  `vim.schedule` (e.g. an on_key finalizer) runs during `vim.wait`.

## Pitfalls

- `vim.on_key(fn)` returns a namespace id; remove it with `vim.on_key(nil, ns)`.
- The `vim.on_key` callback signature is `(key, typed)`: `key` is post-mapping,
  `typed` is pre-mapping and may be empty.
- Consume a key by returning `""`; returning `true` detaches the callback.
- `undotree()` keys: `seq_cur`, `seq_last`, `save_last` (last write), `time_cur`.
- `:undo {N}` jumps to after change number N (the undotree seq).
- An empty `nvim_feedkeys('', 'x', false)` forces a sync after an API change
  (`nvim_buf_set_lines`) but NOT after a feedkeys change (observed).
- `vim.uv` (not `vim.loop`) is the loop handle on 0.10+.

## Verify

After a fix, re-run the test and confirm the exit code is 0 and the assertion
count is what you expect. Print a summary line:

```lua
print(('RESULT: %d passed, %d failed'):format(pass, fail))
vim.cmd(fail == 0 and 'qa!' or 'cq!')
```
