---
name: hermes-skills-visibility
description: Use when Hermes skills are missing, stale, or wrong-profile.
---

# Hermes Skills Visibility

## When to use
- "avante.nvim doesn't see my skills", "skills missing in ACP client", "hermes uses the wrong home/profile", "my skills are stale"
- Any Hermes-powered subprocess (hermes-acp, gateway, cron) that behaves differently depending on how it was launched
- Trigger context includes: avante.nvim hermes provider, hermes-acp, ACP clients, desktop app, wrong HERMES_HOME

## Root cause model — HERMES_HOME resolution
`hermes_constants.get_hermes_home()` resolution order:
1. Context-local override (`set_hermes_home_override`)
2. `HERMES_HOME` env var
3. Platform default: `%LOCALAPPDATA%\hermes` on Windows, `~/.hermes` on POSIX

Consequences (all verified in source, Aug 2026):
- `get_skills_dir()` = `HERMES_HOME/skills` — ALL skill visibility flows from HERMES_HOME
- `hermes-acp` (ACP adapter) is a stdio child of the client (e.g. avante.nvim). It inherits the CLIENT's environment, not your shell's. Typical avante config passes `env = { HERMES_HOME = os.getenv('HERMES_HOME') }` — when the client process lacks the var, hermes-acp silently falls back to `%LOCALAPPDATA%\hermes` and loads THAT home's skills (bundled-only set, no user-synced categories)
- The ACP adapter contains NO skill-loading code of its own — don't hunt in `acp_adapter/` for it. Sessions use the standard chain: `build_skills_system_prompt` → `get_all_skills_dirs()` = `[HERMES_HOME/skills]` + `skills.external_dirs` from config.yaml. The adapter only exposes skills tools (skills_list/skill_view/skill_manage) via `acp_adapter/tools.py`

## Diagnosis steps (Windows)
1. Compare shell override vs persistent registry value:
   - `echo $HERMES_HOME` — shell value (usually `~/.bashrc` export line)
   - `reg query "HKCU\Environment" /v HERMES_HOME` — user-level, applies to Explorer/Start-launched processes
   - `reg query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v HERMES_HOME` — system-level
   Split-brain = shell says one home, registry says another. Explorer-launched nvim → registry; git-bash nvim → .bashrc.
2. Count skills dirs per home: `ls <home>/skills | wc -l` — the install-default home (`%LOCALAPPDATA%\hermes`) holds only the ~13 bundled categories; the real profile home holds the full set (20+ incl. user-synced ones). A missing category name is the smoking gun.
3. Resolve what the agent would see: `HERMES_HOME='<suspect>' python -c "from hermes_constants import get_hermes_home, get_skills_dir; print(get_hermes_home(), get_skills_dir())"` (add the hermes-agent source checkout to sys.path first).

## Diagnosis steps (POSIX — this CachyOS box)

Same failure class as the Windows registry split, but here the second home is a **path with an
unexpanded variable** instead of a different registry hive. Measured 2026-09-12; full write-up and
numbers in upstream issue `NousResearch/hermes-agent#109201`.

1. Enumerate every skill root and compare by skill NAME, not by count:
   ```bash
   for r in "$HERMES_HOME/skills" "$HOME/\$HOME/.config/hermes/skills" "$HOME/.hermes/skills" "$HOME/.agents/skills"; do
     [ -d "$r" ] && printf '%6s %s\n' "$(find "$r" -name SKILL.md | wc -l)" "$r"
   done
   ```
   A directory with a literal `$HOME` component in its path (`$PWD/$HOME/.config/hermes/skills`)
   means a caller passed the string `"$HOME/..."` where only `expanduser()` runs — `expanduser()`
   expands `~`, never `$HOME`. That directory is real, 100+ skills big, and it does not work as a
   home directory.
2. Compare content per skill, not just presence. Two roots can both hold a name with different
   bodies: 26 of 91 shared names differed here, including a `version: 3.1.0` vs `3.2.0` pair where
   the OLDER file carried the HIGHER version — so "newest mtime wins" is not a safe assumption.
3. Establish which root each code path uses, because they disagree:
   - **agent skill layer** (`skill_view` / `skill_manage`): resolved the literal-`$HOME` root here —
     a patch made through `skill_manage` landed there while the canonical copy stayed untouched.
   - **`hermes skills list` / `inspect`**: reads the canonical `HERMES_HOME/skills` only, so it
     reports skills as nonexistent while the agent is loading them — and the reverse: a skill that
     exists ONLY in the canonical root returns `Skill '<name>' not found` to `skill_view`.
4. Watch for background writers. A skill file here was rewritten at session start (minutes after
   the session began) by the curator, carrying lessons from the PREVIOUS session's transcript, and
   that write also landed in the literal root. Recent mtimes you cannot attribute to your own edits
   are the tell.

**Rescue before pruning.** Copy the names that exist only in the secondary root into the canonical
root (additive, no deletions), re-run the set comparison until it is empty, and only then consider
removals — the secondary root can hold the newer lineage of a shared skill.

## Fix
- Persistent: `setx HERMES_HOME 'C:\...\real-home'` (user-level, HKCU\Environment). Takes effect for NEW processes only — already-open terminals/nvim must be relaunched. Make the .bashrc export agree.
- Surgical: hardcode the env in the client config (e.g. avante.lua `acp_providers.hermes.env`) — creates a second source of truth; only fixes that one client.

## Verification
- `reg query "HKCU\Environment" /v HERMES_HOME` shows the right home
- Target `<home>/skills` contains the expected categories/skills
- `hermes-acp --check` runs clean

## Pitfalls
- HERMES_HOME on Windows must be Windows-form (`C:/...` or `C:\...`) — MSYS `/c/...` gets mangled to `C:/c/`
- `setx` does not affect already-running processes or terminals
- `search_files`/rg reject MSYS `/c/` paths — use `C:/...` form, or plain `grep` via terminal
- Terminal output may be prefixed by an `[rtk]` hook banner — noise, ignore it
- Check `skills.external_dirs` in config.yaml too — external dirs are appended AFTER `HERMES_HOME/skills`, they never replace it

## References
- `references/mattpocock-skills-sync.md` — the recurring sync ritual for github.com/mattpocock/skills into the Hermes profile (flat copy, not symlink; per-skill replace; keep local extras)
