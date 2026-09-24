vim.pack.add { 'https://github.com/zk-org/zk-nvim' }

require('zk').setup {
  picker = 'minipick',
  lsp = {
    config = {
      cmd = { 'zk', 'lsp' },
      name = 'zk',
    },
    auto_attach = {
      enabled = true,
      filetypes = { 'markdown' },
    },
  },
}

vim.keymap.set('n', '<leader>zn', function()
  local title = vim.fn.input 'Title: '
  if title ~= '' then vim.cmd('ZkNew { title = ' .. vim.fn.string(title) .. ' }') end
end, { desc = '[Z]k [N]ew note' })

-- Daily note: open today's note if it exists, create it if not
vim.keymap.set('n', '<leader>zd', function()
  local today = os.date '%Y-%m-%d'
  local daily_path = vim.fn.expand('~/notes/journal/daily/' .. today .. '.md')
  if vim.fn.filereadable(daily_path) == 1 then
    vim.cmd('edit ' .. vim.fn.fnameescape(daily_path))
  else
    vim.cmd 'lcd ~/notes'
    vim.cmd "ZkNew { group = 'daily', dir = 'journal/daily' }"
  end
end, { desc = '[Z]k [D]aily note' })

vim.keymap.set('n', '<leader>zo', '<Cmd>ZkNotes { sort = { "modified" } }<CR>', { desc = '[Z]k [O]pen notes' })
vim.keymap.set('n', '<leader>zt', '<Cmd>ZkTags<CR>', { desc = '[Z]k [T]ags' })

vim.keymap.set('n', '<leader>zf', function()
  local query = vim.fn.input 'Search: '
  if query ~= '' then vim.cmd('ZkNotes { sort = { "modified" }, match = { ' .. vim.fn.string(query) .. ' } }') end
end, { desc = '[Z]k [F]ind notes' })

vim.keymap.set('v', '<leader>zf', ":'<,'>ZkMatch<CR>", { desc = '[Z]k [F]ind selection' })

vim.api.nvim_create_autocmd('FileType', {
  pattern = 'markdown',
  callback = function()
    local buf = vim.api.nvim_get_current_buf()
    local in_notebook = require('zk.util').notebook_root(vim.api.nvim_buf_get_name(buf)) ~= nil
    local opts = { buffer = buf }

    if in_notebook then
      vim.keymap.set('n', '<CR>', function() vim.lsp.buf.definition() end, vim.tbl_extend('force', opts, { desc = 'Open zk link' }))
      vim.keymap.set('n', '<leader>zb', '<Cmd>ZkBacklinks<CR>', vim.tbl_extend('force', opts, { desc = '[Z]k [B]acklinks' }))
      vim.keymap.set('n', '<leader>zl', '<Cmd>ZkLinks<CR>', vim.tbl_extend('force', opts, { desc = '[Z]k [L]inks' }))
      vim.keymap.set('n', 'K', function() vim.lsp.buf.hover() end, vim.tbl_extend('force', opts, { desc = 'zk preview link' }))
      vim.keymap.set('v', '<leader>za', function() vim.lsp.buf.range_code_action() end, vim.tbl_extend('force', opts, { desc = '[Z]k code [A]ctions' }))
    end

    -- Checklist continuation: Enter or 'o' on "- [ ]" duplicates it
    vim.keymap.set('i', '<CR>', function()
      local line = vim.fn.getline '.'
      local prefix = line:match '^(%s*%- %[.%]%s*)'
      if prefix then
        -- If line is only the checkbox (empty task), clear it and drop to next line
        if line:match '^%s*%- %[.%]%s*$' then return '<Esc>cc<Esc>o' end
        return '<CR>' .. prefix
      end
      return '<CR>'
    end, vim.tbl_extend('force', opts, { expr = true, desc = 'Enter: continue checklist' }))

    vim.keymap.set('n', 'o', function()
      local line = vim.fn.getline '.'
      local prefix = line:match '^(%s*%- %[.%]%s*)'
      if prefix then return 'o' .. prefix end
      return 'o'
    end, vim.tbl_extend('force', opts, { expr = true, desc = 'o: continue checklist' }))
  end,
})
