vim.api.nvim_create_autocmd('VimEnter', {
	once = true,
	callback = function()
		vim.pack.add({"https://github.com/folke/flash.nvim"})
		require("flash").setup()
	end,
})
vim.keymap.set({ "n", "x", "o" }, "s", function() require("flash").jump() end, { desc = "Flash" })
vim.keymap.set({ "n", "x", "o" }, "S", function() require("flash").treesitter() end, { desc = "Flash Treesitter" })
