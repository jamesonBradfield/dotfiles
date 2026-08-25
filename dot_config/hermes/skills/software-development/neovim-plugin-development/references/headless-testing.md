# Headless testing reference

Session-specific detail from building a keystroke-logging / macro-replay plugin
(Rollback Macro Tape). The harness pattern generalizes to any plugin.

## Working harness skeleton

```lua
-- tests/smoke.lua — run from anywhere:
--   nvim --headless --clean --cmd 'set rtp^=<root>' -c 'luafile <root>/tests/smoke.lua'
local root = debug.getinfo(1, 'S').source:sub(2):gsub('[/\\]tests[/\\]smoke%.lua$', '')
vim.opt.rtp:prepend(root)

local rt = require('rollback-tape') -- your module
local pass, fail = 0, 0
local function ok(c, m) if c then pass = pass + 1; print('PASS  ' .. m) else fail = fail + 1; print('FAIL  ' .. m) end end
local function eq(got, want, m)
  local same = type(got) == type(want)
  if type(got) == 'table' then
    same = #got == #want
    for i = 1, #got do if got[i] ~= want[i] then same = false end end
  else same = got == want end
  ok(same, m .. (same and '' or (' [got=' .. vim.inspect(got) .. ' want=' .. vim.inspect(want) .. ']')))
end

-- Feed keys synchronously, then let scheduled finalizers flush:
local function feed(str)
  vim.api.nvim_feedkeys(vim.api.nvim_replace_termcodes(str, true, true, true), 'mx', false)
  vim.wait(40, function() return false end, 10) -- pump loop so vim.schedule callbacks run
end

-- ... assertions ...

print(('RESULT: %d passed, %d failed'):format(pass, fail))
vim.cmd(fail == 0 and 'qa!' or 'cq!')
```

Notes:
- `vim.wait(ms, false_fn, 10)` flushes `vim.schedule` callbacks (the logger's
  deferred undotree tag runs there). Don't skip this or pending entries never
  land in the ring buffer.
- A `nofile` scratch buffer always has at least ONE (empty) line, so
  `#buf_get_lines == #entries` only holds when entries > 0.

## Undo-sync discovery transcript (the gotcha, verbatim)

Probe: create buf, `set_lines` initial, `session.start()` (baseline_seq=1),
then `feed('gg')`, `feed('A one<Esc>')`, `feed('j')`, `feed('A two<Esc>')`,
then `set_lines({'XX'})`, then `:undo baseline_seq`.

Observed:
```
baseline_seq = 1
after edits:   seq_cur=1 seq_last=1 { "alpha one", "bravo two", "charlie" }
after set_lines XX: { "XX" }
after commit:  seq_cur=3 seq_last=3 { "alpha one one", "bravo two two", "charlie" }
```

Reading: the feedkeys edits never synced, so they merged INTO the baseline node
(seq 1). `:undo 1` therefore lands on post-edit text, and the replay double-
applies. The `set_lines({'XX'})` became seq 2, the commit replay seq 3.

Sync-forcing matrix (which technique advances `seq_last` after a change):
- `nvim_input('\27')` → no
- `getchar(0)` → no
- `nvim_feedkeys('', 'x', false)` → YES (but only after an API `set_lines`/
  `setline` change, NOT after a feedkeys change)
- `redraw` → no
- `undobreak` → not a function in Neovim

Conclusion: headless feedkeys changes are undo-unsynced and cannot be used to
test `:undo <seq>` rewind. Split the test: feedkeys for logging/replay; API
edits + empty-feedkeys sync for rewind.

## vim.system async hook (Windows-safe)

A minimal coroutine await that runs an external process without freezing:

```lua
local function spawn(cmd, opts)
  local co = coroutine.running()
  if not co then
    local done, out = false, nil
    vim.system(cmd, opts or {}, function(r) out, done = r, true end)
    vim.wait(30000, function() return done end, 10)
    return out
  end
  local cb = function(r) vim.schedule(function() coroutine.resume(co, r) end) end
  vim.system(cmd, opts or {}, cb)
  return coroutine.yield()
end
```

Windows echo test (bare `echo` is a shell builtin, not an exe):

```lua
local res = spawn({ 'cmd', '/c', 'echo cleaned' }, { text = true })
-- res.stdout == "cleaned\r\n"  (trim trailing whitespace before comparing)
```
