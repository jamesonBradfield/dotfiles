-- lua/custom/plugins/conform.lua

local conform = require 'conform'

-- Add YAML formatting (e.g., yamlfmt or prettier)
conform.formatters_by_ft.yaml = { 'yamlfmt' }

-- Override the format_on_save function from init.lua to run on ALL filetypes
conform.setup {
  format_on_save = {
    timeout_ms = 500,
    lsp_format = 'fallback',
  },
}
