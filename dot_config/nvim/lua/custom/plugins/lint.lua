-- lua/custom/plugins/lint.lua

local lint = require 'lint'

-- Add YAML linters
lint.linters_by_ft.yaml = { 'yamllint' }
