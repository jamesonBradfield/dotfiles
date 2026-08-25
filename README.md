# dotfiles

Chezmoi-managed configs. Tailscale self-hosted Gitea remote (`theseus-1.tail48cc99.ts.net:2222`).

## Bootstrap (new machine)

```powershell
winget install Git.Git Tailscale.Tailscale twpayne.chezmoi
chezmoi init --apply ssh://mcraf@theseus-1.tail48cc99.ts.net:2222/jamesonBradfield/dotfiles.git
```

`run_once_after_bootstrap.ps1` auto-installs winget packages, scoop, and wezterm-nightly. One command, zero prompts.

`run_once_install-hermes.ps1` provisions [Hermes Agent](https://github.com/NousResearch/hermes-agent) CLI (skip-setup mode). Run `hermes setup` after first login.

## Managed configs

| Path | Contents |
|------|----------|
| `~/.config/wezterm/` | WezTerm terminal (scoop nightly, catppuccin-mocha, Hack Nerd Font, Git Bash default) |
| `~/.config/gh/` | GitHub CLI (SSH protocol, jamesonBradfield) |
| `~/.config/nvim/` | Kickstart Neovim config |
| `~/.config/opencode/` | OpenCode config + local model definitions (llama-swap) |
| `~/.config/scoop/` | Scoop package manager config |
| `~/.gitconfig` | Git user, credential helper, URL rewrites (HTTPS → SSH) |
| `~/.bashrc` | Shell PATH (zoxide, npm, Python, hermes, bin) and aliases |

## Resolved conflicts

| Conflict | Resolution |
|----------|------------|
| `GnuWin32.Make` vs `ezwinports.make` | ezwinports only (4.4.1, modern) |
| `wez.wezterm` (winget) vs `wezterm-nightly` (scoop) | scoop nightly only |
| Gh protocol (https vs ssh) | SSH everywhere |
| `winget` not in PATH | WindowsApps added to user PATH in bootstrap |

## Winget packages (installed by bootstrap)

`Microsoft.WindowsTerminal` `Git.Git` `GitHub.cli` `ajeetdsouza.zoxide` `Neovim.Neovim` `OpenJS.NodeJS` `Python.Python.3.12` `Python.Launcher` `Rustlang.Rustup` `zig.zig` `DenoLand.Deno` `Kitware.CMake` `Ninja-build.Ninja` `ezwinports.make` `BurntSushi.ripgrep.GNU` `voidtools.Everything` `Gyan.FFmpeg.Essentials` `SST.opencode` `mostlygeek.llama-swap` `Tailscale.Tailscale` `Docker.DockerDesktop` `glzr-io.glazewm` `Flow-Launcher.Flow-Launcher` `NSSM.NSSM` `Google.Chrome.EXE` `flux.flux`

## Scoop packages

`wezterm-nightly` (from `versions` bucket)

## Sync

```bash
chezmoi diff        # what's changed on disk?
chezmoi re-add      # pick up local changes
chezmoi cd          # jump to source repo
```

## Notes

- Winget `wez.wezterm` appears in older `winget-packages.json` exports but is not installed — scoop nightly replaces it.
- `GnuWin32.Make` (3.81) was a legacy dupe alongside `ezwinports.make` (4.4.1). Removed.
- OneDrive removed via `Get-AppxPackage *OneDrive* | Remove-AppxPackage`.
- Windows Settings Sync disabled to prevent desktop config leaking to theseus-jr.
