vim.pack.add({
  "https://github.com/Mathijs-Bakker/godotdev.nvim",
  "https://github.com/mfussenegger/nvim-dap",
  "https://github.com/rcarriga/nvim-dap-ui",
  "https://github.com/nvim-treesitter/nvim-treesitter",
})

require("godotdev").setup({
  autostart_editor_server = true,
})

-- godotdev hardcodes "ncat" which isn't on Windows system PATH
-- (it's at C:\Program Files (x86)\Nmap\ncat.exe). Override it:
vim.lsp.config["gdscript"].cmd = { "C:\\Program Files (x86)\\Nmap\\ncat.exe", "127.0.0.1", "6005" }
