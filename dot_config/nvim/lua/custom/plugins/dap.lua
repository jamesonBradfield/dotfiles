-- lua/custom/plugins/dap.lua

local gh = function(repo) return 'https://github.com/' .. repo end

-- Install DAP plugin
vim.pack.add {
  gh 'mfussenegger/nvim-dap',
  { src = "https://github.com/igorlfs/nvim-dap-view", version = vim.version.range("1.*")  },
}

local dap = require 'dap'
local dapui = require 'dapui'

dapui.setup()

-- Automatically open/close DAP UI when sessions start/end
dap.listeners.after.event_initialized['dapui_config'] = function() dapui.open() end
dap.listeners.before.event_terminated['dapui_config'] = function() dapui.close() end
dap.listeners.before.event_exited['dapui_config'] = function() dapui.close() end
