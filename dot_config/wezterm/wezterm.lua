local wezterm = require("wezterm")
local act = wezterm.action

local config = {
	term = "xterm-256color",

	font = wezterm.font_with_fallback({
		"Monoid Nerd Font",
		"Monoid Nerd Font Mono",
	}),
	font_size = 8,
	freetype_load_flags = "NO_HINTING",

	default_prog = { "fish", "-l" },

	color_scheme = "catppuccin-mocha",
	tab_bar_at_bottom = false,
	window_decorations = "RESIZE",

	leader = { key = "Space", mods = "CTRL", timeout_milliseconds = 1000 },
	keys = {
		{
			key = "t",
			mods = "LEADER",
			action = act.SpawnTab("CurrentPaneDomain"),
		},
		{
			key = "j",
			mods = "LEADER",
			action = act.ActivateTabRelative(-1),
		},
		{
			key = "k",
			mods = "LEADER",
			action = act.ActivateTabRelative(1),
		},
	},
}

return config
