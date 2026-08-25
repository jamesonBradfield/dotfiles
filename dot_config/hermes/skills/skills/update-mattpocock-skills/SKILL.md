---
name: update-mattpocock-skills
description: "Sync mattpocock skills into Hermes (git pull + re-copy)."
---

# Update mattpocock skills in Hermes

The engineering skills in Hermes (ask-matt, code-review, tdd, to-spec, ...) sync from https://github.com/mattpocock/skills via a local clone at `C:/AI/mattpocock-skills`. The Hermes copy at `C:/Users/mcraf/.config/hermes/skills/skills` is a FLAT copy — NOT a symlink — so it drifts until re-copied.

## Steps

1. Check drift:

   cd C:/AI/mattpocock-skills && git fetch && git status -sb

   ("behind N" = out of date)

2. Pull:

   cd C:/AI/mattpocock-skills && git pull --ff-only

3. Re-copy the ACTIVE skill dirs (engineering, productivity, misc, in-progress — NOT deprecated) into the flat Hermes copy, overwriting per-skill so upstream-removed files don't linger:

   cd C:/AI/mattpocock-skills && TARGET="C:/Users/mcraf/.config/hermes/skills/skills" && for d in engineering productivity misc in-progress; do for s in skills/$d/*/; do name=$(basename "$s"); rm -rf "$TARGET/$name"; cp -r "$s" "$TARGET/$name"; done; done

4. Verify (see below).

## Verification

- `git status -sb` in the clone shows up to date with origin/main.
- Target count matches repo active count plus any local extras:
  ls C:/Users/mcraf/.config/hermes/skills/skills | wc -l
- A recently-added upstream skill has SKILL.md in the copy (e.g. retro, implement-spec):
  ls C:/Users/mcraf/.config/hermes/skills/skills/retro/SKILL.md
- Sanity: hermes-acp --check

## Pitfalls

- Repo layout is skills/{engineering, productivity, misc, in-progress, deprecated}. Only the first four are active; deprecated/ is NOT copied.
- Do NOT wipe the whole target dir: local extras live there (e.g. find-skills is not in the repo — keep it). rm -rf per-skill only.
- Upstream restructures categories (2026: deprecated/ → in-progress/); re-check the active dir list if a skill goes missing after a pull.
- Use Windows-form paths (C:/...) in bash; MSYS /c/ paths break rg/python on this box (bash-only commands tolerate them, but keep C:/ for consistency).
- The `[rtk]` line printed by the shell is a harmless hook notice (run `rtk init -g` to silence).
- Skills are picked up on the NEXT session/prompt build. hermes-acp (avante) spawns fresh per session, so a new avante session sees the update; already-running nvim/terminals keep stale env.
- HERMES_HOME must resolve to C:\Users\mcraf\.config\hermes for avante/hermes to see these skills (fixed once via setx; do not revert to AppData\Local\hermes — that home only has the 13 bundled categories, no mattpocock).
