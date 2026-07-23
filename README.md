# dotfiles

Chezmoi-managed configs. Tailscale self-hosted Gitea remote.

## Bootstrap (new machine)

```bash
winget install Git.Git Tailscale.Tailscale twpayne.chezmoi
chezmoi init --apply ssh://mcraf@theseus-1.tail48cc99.ts.net:2222/jamesonBradfield/dotfiles.git
```

`run_once_after_bootstrap.sh` auto-installs winget packages, scoop, and wezterm-nightly.

## Managed configs

| Path | Contents |
|------|----------|
| `~/.config/wezterm/` | WezTerm terminal config |
| `~/.config/gh/` | GitHub CLI config (ssh protocol) |
| `~/.config/nvim/` | Kickstart Neovim config |
| `~/.config/opencode/` | OpenCode config + local models |
| `~/.config/scoop/` | Scoop package manager config |
| `~/.gitconfig` | Git user, credential helper, URL rewrites |

## Sync

```bash
chezmoi diff        # what's changed on disk?
chezmoi re-add      # pick up local changes
chezmoi cd          # jump to source repo
```
