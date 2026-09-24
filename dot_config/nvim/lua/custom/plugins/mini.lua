local minipick = require 'mini.pick'
minipick.setup()

require('mini.extra').setup()
require('mini.files').setup()
require('mini.sessions').setup({
  -- Whether to force possibly harmful actions (meaning they bypass checks)
  force = { read = false, write = true, delete = false },

  -- Hook functions to run before/after actions
  hooks = {
    pre = { read = nil, write = nil, delete = nil },
    post = { read = nil, write = nil, delete = nil },
  },

  -- Whether to print the session path after an action
  verbose = { read = false, write = true, delete = true },
})
local map_split = function(buf_id, lhs, direction)
  local rhs = function()
    -- 1. Get the currently targeted window (the one behind the explorer)
    local cur_target = MiniFiles.get_explorer_state().target_window
    
    -- 2. Execute the split command in that window and grab the new window's ID
    local new_target = vim.api.nvim_win_call(cur_target, function()
      vim.cmd(direction .. ' split')
      return vim.api.nvim_get_current_win()
    end)

    -- 3. Tell mini.files to route file opens to this new window
    MiniFiles.set_target_window(new_target)

    -- 4. Immediately open the file under the cursor
    -- Change close_on_file to false if you want the explorer to stay open
    MiniFiles.go_in({ close_on_file = true }) 
  end

  local desc = 'Split ' .. direction
  vim.keymap.set('n', lhs, rhs, { buffer = buf_id, desc = desc })
end
vim.keymap.set('n', '<C-f>', function()
  if not MiniFiles.close() then MiniFiles.open() end
end, { desc = 'Toggle file explorer' })
vim.keymap.set('n', '<C-S-f>', function()
  -- Get the full path of the current buffer
  local current_file = vim.api.nvim_buf_get_name(0)
  
  -- Open mini.files and focus on that specific file
  require('mini.files').open(current_file)
end)
local pickers = require('mini.extra').pickers 
vim.keymap.set('n', '<leader>S', function()  end, { desc = '[S]ession' })
-- 1. Interactive Pickers (Hooks into Telescope/Fzf-lua/Mini.pick automatically)
-- Prompt to pick a session to load
vim.keymap.set('n', '<leader>Sr', function() MiniSessions.select('read') end, { desc = '[r]ead (Load)' })

-- Prompt to pick an existing session to overwrite, or type a new name
vim.keymap.set('n', '<leader>Sw', function() MiniSessions.select('write') end, { desc = '[w]rite (Prompt)' })

-- Prompt to pick a session to delete
vim.keymap.set('n', '<leader>Sd', function() MiniSessions.select('delete') end, { desc = '[d]elete' })


-- 2. Quick Actions (No UI)
-- Quickly save a local session to the current working directory (e.g., your Godot project root)
vim.keymap.set('n', '<leader>Ss', function() 
  -- Writing 'session.vim' saves it locally to your cwd instead of the global data folder
  MiniSessions.write('session.vim') 
end, { desc = '[s]ave (Local)' })

-- Quickly load the local session for the current directory
vim.keymap.set('n', '<leader>Sl', function() 
  MiniSessions.read('session.vim') 
end, { desc = '[l]oad (Local)' })
vim.keymap.set('n', '<leader>sh', function() minipick.builtin.help() end, { desc = '[S]earch [H]elp' })
vim.keymap.set('n', '<leader>sk', function() pickers.keymaps() end, { desc = '[S]earch [K]eymaps' })
vim.keymap.set('n', '<leader>sf', function() minipick.builtin.files() end, { desc = '[S]earch [F]iles' })
vim.keymap.set({ 'n', 'v' }, '<leader>sw', function()
  minipick.builtin.grep { pattern = vim.fn.expand '<cword>' }
end, { desc = '[S]earch current [W]ord' })
vim.keymap.set('n', '<leader>sg', function() minipick.builtin.grep_live() end, { desc = '[S]earch by [G]rep' })
vim.keymap.set('n', '<leader>sd', function() pickers.diagnostic { scope = 'all' } end, { desc = '[S]earch [D]iagnostics' })
vim.keymap.set('n', '<leader>sr', function() minipick.builtin.resume() end, { desc = '[S]earch [R]esume' })
vim.keymap.set('n', '<leader>s.', function() pickers.oldfiles() end, { desc = '[S]earch Recent Files ("." for repeat)' })
vim.keymap.set('n', '<leader><leader>', function() minipick.builtin.buffers() end, { desc = '[ ] Find existing buffers' })

vim.keymap.set('n', '<leader>sn', function()
  minipick.builtin.files({}, { source = { cwd = vim.fn.stdpath 'config' } })
end, { desc = '[S]earch [N]eovim files' })

vim.keymap.set('n', '<leader>sc', function()
  local cmds = vim.api.nvim_get_commands {}
  local items = {}
  for name, cmd in pairs(cmds) do
    local def = cmd.definition or ''
    table.insert(items, { text = string.format('%-30s %s', name, def), payload = name })
  end
  table.sort(items, function(a, b) return a.text < b.text end)
  minipick.start {
    source = {
      items = items,
      name = 'Commands',
      choose = function(item) vim.cmd(item.payload) end,
    },
  }
end, { desc = '[S]earch [C]ommands' })

vim.keymap.set('n', '<leader>/', function()
  local buf = vim.api.nvim_get_current_buf()
  local lines = vim.api.nvim_buf_get_lines(buf, 0, -1, false)
  local items = {}
  for i, line in ipairs(lines) do
    items[i] = { text = line, bufnr = buf, lnum = i }
  end
  minipick.start { source = { items = items, name = 'Current Buffer' } }
end, { desc = '[/] Fuzzily search in current buffer' })

vim.keymap.set('n', '<leader>s/', function()
  local items = {}
  for _, buf_id in ipairs(vim.api.nvim_list_bufs()) do
    if vim.api.nvim_buf_is_loaded(buf_id) then
      local name = vim.api.nvim_buf_get_name(buf_id)
      if name ~= '' and vim.fn.filereadable(name) == 1 then
        local buf_lines = vim.api.nvim_buf_get_lines(buf_id, 0, -1, false)
        for i, line in ipairs(buf_lines) do
          local rel = vim.fn.fnamemodify(name, ':.')
          items[#items + 1] = { text = rel .. ':' .. i .. ':' .. line, path = name, lnum = i }
        end
      end
    end
  end
  if #items == 0 then
    vim.notify('No open files with content', vim.log.levels.WARN)
    return
  end
  minipick.start { source = { items = items, name = 'Grep in Open Files' } }
end, { desc = '[S]earch [/] in Open Files' })

vim.api.nvim_create_autocmd('User', {
  pattern = 'MiniFilesBufferCreate',
  callback = function(args)
    local buf_id = args.data.buf_id
    
    -- Map your preferred keys here
    map_split(buf_id, '<C-s>', 'belowright horizontal')
    map_split(buf_id, '<C-v>', 'belowright vertical')
  end,
})
vim.api.nvim_create_autocmd('LspAttach', {
  group = vim.api.nvim_create_augroup('minipick-lsp-attach', { clear = true }),
  callback = function(event)
    local buf = event.buf
    vim.keymap.set('n', 'grr', function() pickers.lsp { scope = 'references' } end, { buffer = buf, desc = '[G]oto [R]eferences' })
    vim.keymap.set('n', 'gri', function() pickers.lsp { scope = 'implementation' } end, { buffer = buf, desc = '[G]oto [I]mplementation' })
    vim.keymap.set('n', 'grd', function() pickers.lsp { scope = 'definition' } end, { buffer = buf, desc = '[G]oto [D]efinition' })
    vim.keymap.set('n', 'gO', function() pickers.lsp { scope = 'document_symbol' } end, { buffer = buf, desc = 'Open Document Symbols' })
    vim.keymap.set('n', 'gW', function() pickers.lsp { scope = 'workspace_symbol' } end, { buffer = buf, desc = 'Open Workspace Symbols' })
    vim.keymap.set('n', 'grt', function() pickers.lsp { scope = 'type_definition' } end, { buffer = buf, desc = '[G]oto [T]ype Definition' })
  end,
})
