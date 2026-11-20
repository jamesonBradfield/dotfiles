---
name: hermes-board-isolation
description: Scopes Hermes Kanban board operations to prevent cross-project task stealing. Use when running autonomous workers, claiming tasks, or scheduling background jobs across concurrent projects (overnight, spark-bench, systems).
---

# Hermes Multi-Board Kanban Isolation

Hermes manages asynchronous worker tasks using an SQLite-backed Kanban board (`kanban.db`). When multiple autonomous agent pipelines (e.g. overnight benchmark runners, ITIL quiz prep, systems wiki daemons) execute concurrently on the same host:

- **Root Hazard:** If workers omit board scoping, all SQL queries (`SELECT ... WHERE status = 'pending'`) execute against the global database root.
- **Catastrophic Failure:** An autonomous optimization worker picks up a pending task belonging to an unrelated repo, attempts to execute foreign commands, crashes or mutates wrong workspaces, and marks the task as falsely completed.

---

## 1. When to Use This Skill

- Running any autonomous task dispatcher, overnight batch script, or background daemon.
- Claiming or advancing tasks on `kanban.db` via CLI or Python script.
- Adding new project boards or isolating an agent to a specific directory.

---

## 2. Mandatory Board Scoping Protocol

Every programmatic script, CLI subshell, and background worker must enforce board isolation via one of the following methods:

### Method A: Environment Variable Scoping (Recommended for Daemons)
Export `HERMES_KANBAN_BOARD` in the systemd unit or script header:

```bash
# For overnight tasks:
export HERMES_KANBAN_BOARD="overnight"

# For Spark V320 benchmark worker:
export HERMES_KANBAN_BOARD="spark-bench"

# For Systems wiki generator:
export HERMES_KANBAN_BOARD="systems"
```

### Method B: CLI Parameter Scoping
Explicitly pass `--board <slug>` on every CLI invocation. This is not only for daemons: in an interactive shell that has `HERMES_KANBAN_BOARD` exported, a bare `hermes kanban <verb>` silently resolves to that board, so a **write** verb (`unblock`, `block`, `claim`, `complete`, `archive`) lands on the exported board while the human is reading a different one. Pass the flag on every read and every write until the env var and the `current` symlink are reconciled.

```bash
hermes kanban list --board "systems"
hermes kanban claim <task_id> --board "systems"
hermes kanban complete <task_id> --board "systems"
```

### Method C: reconcile the pins before quoting any count

`HERMES_KANBAN_BOARD` and the `boards/current` symlink under the kanban home are INDEPENDENT pins and routinely point at different boards — an exported env var in one shell against a symlink flipped by a UI click in another. A read that resolves through the env var then reports a board the dispatcher never touches, so "nothing is progressing" can be an artifact of reading the wrong DB entirely. Resolve all three before you report a number:

```bash
echo "env=${HERMES_KANBAN_BOARD:-<unset>}"
readlink -f "$HERMES_HOME/kanban/boards/current"   # confirm this path on the box first
hermes kanban stats --json                        # its header names the board actually resolved
```

If they disagree, say which one your figures came from and pass `--board <slug>` on every read until they are reconciled. Never silently pick one: two plausible boards yield two different, equally confident, wrong answers.

---

## 3. Dedicated Project Board Matrix

| Board Slug | Workspace Path | Primary Worker / Agent | Purpose |
| :--- | :--- | :--- | :--- |
| `overnight` | `~/projects/theseus-ops/` | `overnight-worker` | Nightly model sweeps, benchmarks, and hygiene |
| `spark-bench` | `/mnt/newvolume/AI/spark-v320-bench/` | `v320-optimizer` | V320 Vega 10 decode kernel tuning |
| `systems` | `~/Documents/systems/` | `systems-docs-build` | Host systems wiki and operational documentation |
| `default` | `~/.config/hermes/` | Human interactive | User interactive kanban cards |

---

## 4. Verification & Audit

Check board consistency across tasks in the SQLite database:

```bash
sqlite3 ~/.config/hermes/kanban.db "SELECT id, title, board_slug, status FROM tasks WHERE status = 'pending';"
```
Ensure no active background worker is running with an empty `board_slug`.
