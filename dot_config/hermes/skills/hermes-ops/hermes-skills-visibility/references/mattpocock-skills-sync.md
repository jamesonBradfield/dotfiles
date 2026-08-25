# mattpocock skills sync ritual

Recurring maintenance: keep the engineering skills from github.com/mattpocock/skills
fresh inside the Hermes profile. Symptom when skipped: "my skills are stale",
"avante doesn't have the new skill X".

## Layout
- Repo mirror: `C:\AI\mattpocock-skills` (git clone of github.com/mattpocock/skills)
- Target: `C:\Users\mcraf\.config\hermes\skills\skills` — a FLAT COPY, NOT a symlink.
  Drift is invisible until you diff, so check `git status -sb` for "behind N".
- Upstream repo layout: `skills/{engineering, productivity, misc, in-progress, deprecated}`.
  Skills MOVE between these dirs upstream (e.g. former deprecated skills moved back
  into `in-progress/` in Aug 2026) — treat all of engineering/productivity/misc/in-progress
  as active sources.

## Procedure
1. `cd C:/AI/mattpocock-skills && git pull --ff-only`
2. Build the active list:
   `for d in engineering productivity misc in-progress; do ls -d skills/$d/*/ 2>/dev/null; done | sed 's|skills/||;s|/$||' | sort`
3. Sync per-skill (full replace, so files REMOVED upstream don't linger in the copy):
   ```
   TARGET="C:/Users/mcraf/.config/hermes/skills/skills"
   for d in engineering productivity misc in-progress; do
     for s in skills/$d/*/; do name=$(basename "$s"); rm -rf "$TARGET/$name"; cp -r "$s" "$TARGET/$name"; done
   done
   ```
   NEVER blanket-delete the target — user-local extras not present upstream must survive
   (e.g. `find-skills`).
4. Verify:
   - `ls "$TARGET" | wc -l` (expect ~38 after a fresh sync: 37 active + local extras)
   - spot-check newly added upstream skills exist (e.g. `retro`, `implement-spec`)

## Diffing repo vs copy (staleness / extra detection)
```
for d in engineering productivity misc; do ls skills/$d 2>/dev/null; done | sort > /tmp/repo.txt
ls C:/Users/mcraf/.config/hermes/skills/skills | sort > /tmp/hermes.txt
comm -23 /tmp/repo.txt /tmp/hermes.txt   # in repo, missing from copy → stale
comm -13 /tmp/repo.txt /tmp/hermes.txt   # in copy, not in repo → local extras / deprecated
```
(README.md files appear in the repo lists — expected, not skills.)

## Context numbers (Aug 2026 reference)
- 18 commits behind ≈ 110 files changed, +1214/−1088 across the repo — a lot of drift
  for a "small" lag; description/frontmatter fixes (YAML quote fixes, em-dash removals)
  touch nearly every SKILL.md.
- Install-default home `%LOCALAPPDATA%\hermes\skills` holds ~13 bundled categories and
  NO mattpocock skills — the split-brain tell.
