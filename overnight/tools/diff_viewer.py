#!/usr/bin/env python3
"""Diff Viewer & Telegram Mini App for Hermes Kanban and Git Workspaces.

Features:
- Renders unified and split git diffs with syntax styling.
- Telegram WebApp SDK integration (Telegram.WebApp.ready / expand).
- Task-aware: reads workspace and metadata from kanban.db.
- Mobile responsive and dark-themed matching Telegram & Hermes.
"""

from __future__ import annotations

import html
import json
import os
import re
import sqlite3
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import nav

HERMES_HOME = Path(os.environ.get("HERMES_HOME") or Path.home() / ".config" / "hermes")
KANBAN_DB = HERMES_HOME / "kanban.db"


def _connect_db() -> Optional[sqlite3.Connection]:
    if not KANBAN_DB.is_file():
        return None
    try:
        conn = sqlite3.connect(f"file:{KANBAN_DB}?mode=ro", uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
        return conn
    except Exception:
        return None


def get_task_info(task_id: str) -> Optional[Dict[str, Any]]:
    conn = _connect_db()
    if not conn:
        return None
    try:
        row = conn.execute(
            """
            SELECT id, title, status, assignee, priority, workspace_path, branch_name,
                   last_failure_error, result, created_at, started_at, completed_at
            FROM tasks WHERE id = ?
            """,
            (task_id,),
        ).fetchone()
        return dict(row) if row else None
    except Exception:
        return None
    finally:
        conn.close()


def _pseudo_diff_for_files(files: List[Tuple[str, str]], source: str) -> Tuple[str, str]:
    listing = []
    for rel, content in files[:50]:
        lines = content.splitlines()
        listing.append(
            f"--- /dev/null\n+++ b/{rel}\n@@ -0,0 +1,{len(lines)} @@\n" +
            "\n".join("+" + l for l in lines[:50])
        )
    if listing:
        return "\n".join(listing), source
    return "", source


def _collect_files(root: Path, limit: int = 50) -> List[Tuple[str, str]]:
    collected: List[Tuple[str, str]] = []
    try:
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in filenames:
                full = Path(dirpath) / name
                rel = full.relative_to(root).as_posix()
                try:
                    content = full.read_text(errors="replace")[:1000]
                except Exception:
                    continue
                collected.append((rel, content))
                if len(collected) >= limit:
                    return collected
    except Exception:
        pass
    return collected


def _fallback_for_empty(task_id: Optional[str], target: Path) -> Optional[Tuple[str, str]]:
    """When a workspace is empty, try attachments / worker log so monitor card
    links remain useful instead of showing a bare 'Workspace is empty'."""
    if not task_id:
        return None

    # Attachments directory holds completed-task artifacts.
    attach_dir = HERMES_HOME / "kanban" / "attachments" / task_id
    if attach_dir.is_dir():
        files = _collect_files(attach_dir)
        if files:
            diff, src = _pseudo_diff_for_files(files, f"Attachments for {task_id}")
            if diff.strip():
                return diff, src

    # Worker log tail is the most useful artifact for failed/stalled tasks.
    log_file = HERMES_HOME / "kanban" / "logs" / f"{task_id}.log"
    if log_file.is_file():
        try:
            lines = log_file.read_text(errors="replace").splitlines()
            tail = lines[-200:]
            content = "\n".join(tail)
            pseudo = (
                f"--- /dev/null\n+++ b/{task_id}.log (tail)\n"
                f"@@ -0,0 +1,{len(tail)} @@\n" +
                "\n".join("+" + l for l in tail)
            )
            return pseudo, f"Worker log tail ({task_id})"
        except Exception:
            pass

    # Task metadata as a last resort.
    task = get_task_info(task_id)
    if task:
        parts = []
        if task.get("title"):
            parts.append(f"# {task['title']}")
        if task.get("status"):
            parts.append(f"# Status: {task['status']}")
        if task.get("assignee"):
            parts.append(f"# Assignee: {task['assignee']}")
        if task.get("last_failure_error"):
            parts.append("# Last failure:")
            parts.append(task["last_failure_error"])
        if task.get("result"):
            parts.append("# Result:")
            parts.append(task["result"])
        if task.get("body"):
            parts.append("# Task body:")
            parts.append(task["body"])
        if parts:
            text = "\n".join(parts)
            pseudo = (
                f"--- /dev/null\n+++ b/{task_id}.md\n@@ -0,0 +1,{len(parts)} @@\n" +
                "\n".join("+" + l for l in parts)
            )
            return pseudo, f"Task metadata ({task_id})"

    return None


def get_diff(workspace_path: Optional[str] = None, branch: Optional[str] = None,
            task_id: Optional[str] = None) -> Tuple[str, str]:
    """Return (diff_text, source_description)."""
    target = Path(workspace_path) if workspace_path else Path.home() / ".hermes" / "hermes-agent"
    if not target.is_dir():
        fallback = _fallback_for_empty(task_id, target)
        if fallback is not None:
            return fallback
        return "", f"Directory not found: {target}"

    # Try git diff in target
    git_dir = target / ".git"
    if git_dir.exists() or (target / "HEAD").exists():
        # Check uncommitted working tree diff
        p = subprocess.run(
            ["git", "-C", str(target), "diff", "HEAD"],
            capture_output=True, text=True, timeout=10
        )
        diff = p.stdout or ""
        if not diff.strip():
            # Try last commit diff
            p2 = subprocess.run(
                ["git", "-C", str(target), "diff", "HEAD~1..HEAD"],
                capture_output=True, text=True, timeout=10
            )
            diff = p2.stdout or ""
            source = f"git diff HEAD~1..HEAD ({target.name})"
        else:
            source = f"git diff HEAD (working tree in {target.name})"

        if diff.strip():
            return diff, source

        # Check untracked files
        p_status = subprocess.run(
            ["git", "-C", str(target), "status", "--porcelain"],
            capture_output=True, text=True, timeout=5
        )
        status_lines = (p_status.stdout or "").strip().splitlines()
        if status_lines:
            files_desc = "\n".join(f"# {line}" for line in status_lines[:30])
            return f"# Untracked / Modified Files:\n{files_desc}", f"git status ({target.name})"

        return "# Clean working directory. No uncommitted diffs.", f"git ({target.name})"

    # Non-git directory: inspect regular files (recursively, including nested)
    files = _collect_files(target)
    if files:
        diff, src = _pseudo_diff_for_files(files, f"Files in {target.name}")
        if diff.strip():
            return diff, src

    # Workspace empty: fall back to attachments / worker log so the link is useful.
    fallback = _fallback_for_empty(task_id, target)
    if fallback is not None:
        return fallback

    return "# Workspace is empty.", str(target)


def parse_diff_to_html(diff_text: str) -> Tuple[str, int, int]:
    """Parse unified diff text into styled HTML and return (html, additions, deletions)."""
    if not diff_text.strip() or diff_text.startswith("#"):
        return f'<div class="diff-empty">{html.escape(diff_text)}</div>', 0, 0

    lines = diff_text.splitlines()
    out: List[str] = []
    additions = 0
    deletions = 0
    in_file = False

    for line in lines:
        if line.startswith("diff --git"):
            if in_file:
                out.append('</div></div>')
            file_match = re.search(r"b/(.+)$", line)
            fname = file_match.group(1) if file_match else line
            out.append(f'<div class="diff-file"><div class="file-header">📄 {html.escape(fname)}</div><div class="file-body">')
            in_file = True
        elif line.startswith("--- ") or line.startswith("+++ "):
            continue
        elif line.startswith("@@"):
            out.append(f'<div class="line line-hunk">{html.escape(line)}</div>')
        elif line.startswith("+"):
            additions += 1
            out.append(f'<div class="line line-add">{html.escape(line)}</div>')
        elif line.startswith("-"):
            deletions += 1
            out.append(f'<div class="line line-del">{html.escape(line)}</div>')
        else:
            out.append(f'<div class="line line-ctx">{html.escape(line)}</div>')

    if in_file:
        out.append('</div></div>')

    # Handle pseudo-diff files that use --- /dev/null + +++ b/... without "diff --git"
    if not in_file and diff_text.strip():
        # Wrap any remaining content in a single file block
        pass

    return "".join(out), additions, deletions


def render_diff_view(
    task_id: Optional[str] = None,
    repo_path: Optional[str] = None,
    token: Optional[str] = None
) -> str:
    task = get_task_info(task_id) if task_id else None
    recent_tasks = get_recent_tasks(limit=15)

    ws_path = task["workspace_path"] if task else repo_path
    diff_text, diff_src = get_diff(ws_path, task_id=task_id)
    diff_html, adds, dels = parse_diff_to_html(diff_text)

    # Task info block
    if task:
        status_color = {
            "done": "#238636",
            "running": "#1f6feb",
            "ready": "#8957e5",
            "blocked": "#da3633",
        }.get(task["status"], "#8b949e")

        extra_meta = ""
        if task.get("last_failure_error"):
            extra_meta += f'<div class="task-error">{html.escape(task["last_failure_error"][:500])}</div>'
        if task.get("result"):
            extra_meta += f'<div class="task-result">{html.escape(task["result"][:500])}</div>'

        task_header = f"""
        <div class="task-card">
            <div class="task-top">
                <span class="badge" style="background:{status_color}">{html.escape(task['status'].upper())}</span>
                <span class="task-id"><code>{html.escape(task['id'])}</code></span>
                <span class="assignee">@{html.escape(task.get('assignee') or 'none')}</span>
            </div>
            <div class="task-title">{html.escape(task.get('title') or 'Untitled Task')}</div>
            <div class="task-meta">
                <span>Workspace: <code>{html.escape(task.get('workspace_path') or 'default')}</code></span>
                <span class="stats-pill"><strong style="color:#3fb950">+{adds}</strong> / <strong style="color:#f85149">-{dels}</strong></span>
            </div>
            {extra_meta}
            <div class="task-source">Source: <code>{html.escape(diff_src)}</code></div>
        </div>
        """
    else:
        task_header = f"""
        <div class="task-card">
            <div class="task-title">Git Workspace Inspector</div>
            <div class="task-meta">
                <span>Source: <code>{html.escape(diff_src)}</code></span>
                <span class="stats-pill"><strong style="color:#3fb950">+{adds}</strong> / <strong style="color:#f85149">-{dels}</strong></span>
            </div>
        </div>
        """

    # Task selector dropdown options
    dropdown_opts = ['<option value="">-- Switch Task / Workspace --</option>']
    for t in recent_tasks:
        selected = 'selected' if (task_id and t['id'] == task_id) else ''
        dropdown_opts.append(
            f'<option value="{t["id"]}" {selected}>[{t["status"]}] {t["id"]} - {html.escape(t.get("title") or "")[:40]}</option>'
        )
    dropdown_html = f'<select id="taskSelect" onchange="switchTask(this.value)">{"".join(dropdown_opts)}</select>'

    nav_bar = nav.nav_block(current="diff", token=token)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Hermes Diff Viewer</title>
    <!-- Telegram WebApp SDK -->
    <script src="https://telegram.org/js/telegram-web-app.js"></script>
    <style>
        :root {{
            --bg: var(--tg-theme-bg-color, #0d1117);
            --fg: var(--tg-theme-text-color, #c9d1d9);
            --card-bg: var(--tg-theme-secondary-bg-color, #161b22);
            --border: #30363d;
            --add-bg: rgba(46, 160, 67, 0.15);
            --add-border: #3fb950;
            --del-bg: rgba(248, 81, 73, 0.15);
            --del-border: #f85149;
            --hunk-bg: rgba(56, 139, 253, 0.1);
            --hunk-fg: #58a6ff;
        }}
        * {{ box-sizing: border-box; }}
        body {{
            background: var(--bg);
            color: var(--fg);
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
            margin: 0;
            padding: 12px;
            font-size: 14px;
        }}
        code {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12px; }}
        .header-actions {{
            display: flex;
            gap: 8px;
            align-items: center;
            margin-bottom: 12px;
            flex-wrap: wrap;
        }}
        select {{
            background: var(--card-bg);
            color: var(--fg);
            border: 1px solid var(--border);
            padding: 6px 10px;
            border-radius: 6px;
            font-size: 13px;
            flex: 1;
            min-width: 220px;
        }}
        .task-card {{
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 12px 14px;
            margin-bottom: 14px;
        }}
        .task-top {{ display: flex; gap: 8px; align-items: center; margin-bottom: 6px; }}
        .badge {{
            color: #fff;
            padding: 2px 7px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 600;
        }}
        .task-title {{ font-size: 15px; font-weight: 600; color: #f0f6fc; margin-bottom: 6px; }}
        .task-meta {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 12px;
            color: #8b949e;
            flex-wrap: wrap;
            gap: 8px;
        }}
        .task-error, .task-result, .task-source {{
            margin-top: 6px;
            font-size: 12px;
            color: #8b949e;
            white-space: pre-wrap;
            word-break: break-word;
        }}
        .stats-pill {{ background: #21262d; padding: 2px 8px; border-radius: 10px; }}
        .diff-file {{
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: 6px;
            margin-bottom: 14px;
            overflow: hidden;
        }}
        .file-header {{
            background: #21262d;
            padding: 8px 12px;
            font-weight: 600;
            font-size: 13px;
            border-bottom: 1px solid var(--border);
            color: #f0f6fc;
        }}
        .file-body {{
            font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
            font-size: 12px;
            overflow-x: auto;
            white-space: pre;
        }}
        .line {{ padding: 2px 8px; line-height: 1.45; }}
        .line-add {{ background: var(--add-bg); color: #7ee787; }}
        .line-del {{ background: var(--del-bg); color: #ffa198; }}
        .line-hunk {{ background: var(--hunk-bg); color: var(--hunk-fg); }}
        .line-ctx {{ color: #8b949e; }}
        .diff-empty {{
            background: var(--card-bg);
            border: 1px solid var(--border);
            padding: 24px;
            border-radius: 8px;
            text-align: center;
            color: #8b949e;
        }}
    </style>
</head>
<body>
    {nav_bar}
    <div class="header-actions">
        {dropdown_html}
    </div>
    {task_header}
    <div class="diff-container">
        {diff_html}
    </div>

    <script>
        // Telegram WebApp expansion
        if (window.Telegram && window.Telegram.WebApp) {{
            window.Telegram.WebApp.ready();
            window.Telegram.WebApp.expand();
        }}

        function switchTask(tid) {{
            if (!tid) return;
            const url = new URL(window.location.href);
            url.searchParams.set("task", tid);
            window.location.href = url.toString();
        }}
    </script>
</body>
</html>"""


def get_recent_tasks(limit: int = 100) -> List[Dict[str, Any]]:
    conn = _connect_db()
    if not conn:
        return []
    try:
        rows = conn.execute(
            """
            SELECT id, title, status, assignee, workspace_path
            FROM tasks
            ORDER BY COALESCE(completed_at, started_at, created_at) DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []
    finally:
        conn.close()
