-- lua/custom/plugins/lsp.lua

-- Configure YAML Language Server (yamlls)
vim.lsp.config('yamlls', {
  settings = {
    yaml = {
      schemaStore = {
        enable = true,
        url = 'https://www.schemastore.org/api/json/catalog.json',
      },
      schemas = {
        kubernetes = '*.k8s.yaml',
        ['https://json.schemastore.org/github-workflow.json'] = '.github/workflows/*',
      },
    },
  },
})

-- Enable the server
vim.lsp.enable 'yamlls'
