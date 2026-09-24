vim.pack.add { 'https://github.com/folke/snacks.nvim' }

require('snacks').setup {
  bigfile = { enabled = false },
  dashboard = { enabled = false },
  explorer = { enabled = false },
  indent = { enabled = false },
  input = { enabled = false },
  picker = { enabled = false },
  notifier = { enabled = false },
  quickfile = { enabled = false },
  scope = { enabled = false },
  scroll = { enabled = false },
  statuscolumn = { enabled = false },
  words = { enabled = false },
  terminal = { enabled = true },
  zen = {
    enabled = true,
    show = { statusline = true, tabline = true },
  },
}

vim.keymap.set('n', '<leader>uz', function() require('snacks').zen.toggle() end, { desc = '[Z]en mode (centered buffer)' })
