-- You can add your own plugins here or in other files in this directory!
--  I promise not to create any merge conflicts in this directory :)
--
-- See the kickstart.nvim README for more information

-- Iterate over all Lua files in the plugins directory and load them
local plugins_dir = vim.fs.joinpath(vim.fn.stdpath 'config', 'lua', 'custom', 'plugins')
for file_name, type in vim.fs.dir(plugins_dir, { follow = true }) do
  if (type == 'file' or type == 'link') and file_name:match '%.lua$' and file_name ~= 'init.lua' then
    local module = file_name:gsub('%.lua$', '')
    require('custom.plugins.' .. module)
  end
end

-- One-click Sync Command for plugins and Mason tools
vim.api.nvim_create_user_command('Sync', function()
  print 'Syncing vim.pack plugins...'
  vim.pack.update()

  if vim.fn.exists ':MasonToolsUpdate' == 2 then
    print 'Syncing Mason packages...'
    vim.cmd 'MasonToolsUpdate'
  end
end, { desc = 'Update vim.pack plugins and Mason tools in one click' })
