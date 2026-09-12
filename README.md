# dotfiles

Chezmoi-managed configs, one tree for two machines. Tailscale self-hosted Gitea remote
(`theseus-1.tail48cc99.ts.net:2222`).

| Machine | OS | Notes |
|---------|----|-------|
| `theseus-cachy` | CachyOS (Linux) | local-LLM rig, Hyprland, fish |
| `theseus-jr` | Windows | winget + scoop, Git Bash, wezterm |

Both machines track `main`. Per-OS differences are handled by **chezmoi templates and
`.chezmoiignore`**, not by branches — a branch cannot be rendered for the other OS from here, and a
single tree keeps shared config (skills, nvim, gitconfig) edited once.

## Bootstrap (new machine)

### Windows

```powershell
winget install Git.Git Tailscale.Tailscale twpayne.chezmoi
chezmoi init --apply ssh://mcraf@theseus-1.tail48cc99.ts.net:2222/jamesonBradfield/dotfiles.git
```

`run_once_install-hermes.ps1.tmpl` provisions the [Hermes Agent](https://github.com/NousResearch/hermes-agent)
CLI in skip-setup mode. Run `hermes setup` after first login.

### Linux

```bash
# chezmoi itself: https://www.chezmoi.io/install/
chezmoi init --apply ssh://mcraf@theseus-1.tail48cc99.ts.net:2222/jamesonBradfield/dotfiles.git
~/bin/install-hermes.sh        # provisions the Hermes CLI (skip-setup); then: hermes setup
```

Linux deliberately has **no** `run_once_` bootstrap. chezmoi forks `run_` scripts directly, so a
script has to be executable on whichever OS applies it; adding one that only works on Linux would be
an untestable executable path on the live Windows machine. It is a managed file you run by hand.

## Per-OS behaviour

`.chezmoiignore` is a template. Patterns match **target** paths and the logic is inverted ("ignore X
unless the OS is Y"), per the chezmoi docs.

| Path | Windows | Linux |
|------|---------|-------|
| `bin/*.ps1`, `bin/scoop-sync.sh`, `bin/transfer-theseus-jr.sh` | applied | ignored |
| `.config/scoop/**` | applied | ignored |
| `run_once_install-hermes.ps1.tmpl` | runs the Windows bootstrap | renders a no-op (`#!/bin/sh` + `exit 0`) |
| `.config/hypr/**` | ignored | applied |
| `bin/install-hermes.sh` | ignored | applied |
| `.bashrc` | applied — Git Bash body, byte-identical to the old `dot_bashrc` | applied — aliases + exports from `[data]`, rendered 0600 |
| `README.md` | not applied (repo doc) | not applied (repo doc) |

**Secrets live in `~/.config/chezmoi/chezmoi.toml` `[data]`** (0600). Templates render them, so
there is one source of truth instead of a `.bashrc` copy plus a generated fish copy plus a stale
backup:

| Key | Rendered into |
|-----|---------------|
| `hermes_home` | `~/.bashrc`, `~/.config/fish/conf.d/env.fish` |
| `deepseek_api_key` | same |
| `hf_token` | same, and skills reference `$HF_TOKEN` rather than embedding a value |

That file is **never** tracked (`.config/chezmoi/**` is ignored unconditionally, so even
`chezmoi add --recursive ~/.config` cannot sweep it in). `env.fish` values are **single-quoted** on
purpose: fish expands `$` inside double quotes, which is exactly the failure this replaces. If a
token ever does land in this repo, rotate it — rewriting history is the cleanup, not the fix.

Verify what either machine would do, from either machine:

```bash
chezmoi ignored                                                  # this machine
chezmoi ignored --override-data '{"chezmoi":{"os":"windows"}}'    # the other OS, simulated
chezmoi managed --override-data '{"chezmoi":{"os":"windows"}}' | wc -l
chezmoi apply --dry-run --verbose                                 # no writes, lists targets
```

## Managed configs

| Path | Contents |
|------|----------|
| `~/.config/wezterm/` | WezTerm terminal (scoop nightly, catppuccin-mocha, Hack Nerd Font, Git Bash default) |
| `~/.config/gh/` | GitHub CLI (SSH protocol, jamesonBradfield) |
| `~/.config/nvim/` | Kickstart Neovim config |
| `~/.config/opencode/` | OpenCode config + local model definitions (llama-swap) |
| `~/.config/scoop/` | Scoop package manager config (Windows only) |
| `~/.config/hypr/` | Hyprland session config (Linux only) |
| `~/.config/hermes/` | Hermes Agent config, memories and skills |
| `~/benchmarks/` | Local-LLM rig scripts + benchmarks (Linux; artefacts are `.chezmoiignore`d) |
| `~/.gitconfig` | Git user, credential helper, URL rewrites (HTTPS → SSH) |
| `~/bin/` | Helper scripts (`install-hermes.sh`; scoop/transfer helpers are Windows) |
| `~/.bashrc` | Per-OS shell config: Git Bash PATH/aliases on Windows, aliases + exports from `[data]` on Linux (rendered 0600) |

Deliberately not managed: `~/.config/fish/fish_variables` (fish universal-variable state, churns on
every `set -U`), `~/.config/chezmoi/` itself (holds the tokens), and `~/benchmarks/*` run artefacts
(logs, CSVs, samples).

## Resolved conflicts (Windows)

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

- `run_once_after_bootstrap.ps1` is referenced by older revisions of this README but is **not in the
  repo** — the package list above is the record of what it did. Either re-add the script or drop the
  reference.
- Winget `wez.wezterm` appears in older `winget-packages.json` exports but is not installed — scoop
  nightly replaces it.
- `GnuWin32.Make` (3.81) was a legacy dupe alongside `ezwinports.make` (4.4.1). Removed.
- OneDrive removed via `Get-AppxPackage *OneDrive* | Remove-AppxPackage`.
- Windows Settings Sync disabled to prevent desktop config leaking to theseus-jr.
