local wezterm = require("wezterm")
local act = wezterm.action

local config = {
	term = "xterm-256color",

	font = wezterm.font_with_fallback({
		"Hack Nerd Font",
		"Hack Nerd Font Mono",
	}),
	font_size = 16.0,
	freetype_load_flags = "NO_HINTING",

	default_prog = { "C:/Program Files/Git/bin/bash.exe", "-l" },
	launch_menu = {
		{
			label = "Git Bash",
			args = { "C:/Program Files/Git/bin/bash.exe", "-l" },
		},
		{
			label = "CMD",
			args = { "cmd.exe" },
		},
		{
			label = "PowerShell",
			args = { "powershell.exe" },
		},
		{
			label = "VS 2026 x64 Command Prompt",
			args = {
				"cmd.exe",
				"/k",
				"C:/Program Files/Microsoft Visual Studio/18/Community/VC/Auxiliary/Build/vcvarsall.bat",
				"x64",
			},
		},
	},

	color_scheme = "catppuccin-mocha",
	use_fancy_tab_bar = false,
	hide_tab_bar_if_only_one_tab = false,
	tab_bar_at_bottom = false,
	window_decorations = "RESIZE",

	-- === ConPTY / Keyboard (Windows-specific) ===
	-- WezTerm v20260622. If opencode exits with 0x80131623,
	-- update conpty.dll + OpenConsole.exe from Microsoft Terminal
	-- v1.24.11321.0 redistributable.
	enable_kitty_keyboard = false,
	allow_win32_input_mode = false,

	-- === Rendering / Stability ===
	front_end = "Software",
	use_resize_increments = false,
	adjust_window_size_when_changing_font_size = false,

	-- === Mux / Auto-Connect ===
	-- Disable auto-discovery of remote mux domains on the network.
	-- Prevents blocking on unreachable hosts (e.g. tailscale nodes) at startup.
	connect_automatically = false,


	-- === Process Exit ===
	exit_behavior = "Close",
	skip_close_confirmation_for_processes_named = { "opencode" },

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
		{
			key = "Space",
			mods = "LEADER",
			action = act.ShowLauncher,
		},
		{
			key = "o",
			mods = "LEADER",
			action = act.SpawnCommandInNewTab({
				args = {
					"C:/Program Files/Git/bin/bash.exe",
					"-l", "-c",
					"exec opencode --pure",
				},
			}),
		},
	},
}

wezterm.on("format-window-title", function(tab, pane, tabs, panes, config)
	return "wezterm"
end)

return config
