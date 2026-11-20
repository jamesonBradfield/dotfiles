---
name: box-sites
description: Tailnet web surfaces, runbook viewer, journal, and markdown-first editing for this box (100.111.129.0). Use when viewing or editing runbooks, overnight reports, daily journal, systems wiki, benchmarks, or diagnosing web/portal services on port 8893/8892.
---

# Box Web Surfaces, Content Authoring & In-Page Copilot

This machine (`100.111.129.0`) hosts unified web surfaces for system operations, reporting, kanban, and notes behind a single reverse proxy on port **8893** (`nav_proxy.py`).

Content is **Markdown-first**: agents and humans edit standard `.md` files directly on disk. Web renderers parse files dynamically on page load without requiring service restarts or daemon updates.

Full architecture specification: [`/home/jamesontb/SITES.md`](/home/jamesontb/SITES.md).

---

## 1. Unified Gateway Map (`:8893`)

The shared navigation bar and authentication boundary are served from `http://100.111.129.0:8893/`:

| Path | Upstream | Source On Disk | Format & Workflow |
|---|---|---|---|
| `/runbook` | `:8892` (`runbook_viewer.py`) — proxied, standalone viewer | `~/projects/theseus-ops/reports/*.md`<br>`~/projects/theseus-ops/*.md`<br>`~/Documents/systems/*.md`<br>`/mnt/newvolume/AI/spark-v320-bench/*.md`<br>`~/journal/*.md` | **GFM Markdown**: Dynamic in-dashboard reader. Features live tag filtering, autosorting, live in-page editor, and dark mode Mermaid diagrams. |
| `/journal` | `:8891` (`journal_viewer.py`) | `~/journal/YYYY-MM-DD.md` | **Solomon's Paradox Triad**: Dynamic daily journal and priority cloud parser. |
| `/bench` | `:8890` (`bench_viewer.py`) | `~/projects/theseus-ops/reports/*.md`<br>`~/projects/theseus-ops/reports/*.json` | Overnight benchmark scorecards and test run telemetry. |
| `/dashboard` | `:8848` (`serve-dashboard.sh`) | `/mnt/newvolume/AI/spark-v320-bench/` | Spark V320 optimizer dashboard. Rebuild via `python3 scripts/gen-dashboard.py`. |
| `/prep` | `:8787` (`itil_prep.py`) | `~/itil-prep/` | ITIL 4 active-recall tutor & question bank. |
| `/systems` | `:8790` (`systems-docs`) | `~/Documents/systems/*.md` | Systems runbook wiki. Rebuild via `systemctl --user start systems-docs-build.service`. |
| `/kanban` | 302 -> `:9120` | `~/.config/hermes/kanban.db` | Hermes Kanban board live dashboard. |
| `/diff` | Local generator (`diff_viewer.py`) | Tasks in `~/.config/hermes/kanban.db` & working trees | Unified git diff viewer & Telegram WebApp / Mini App inspector. |
| `/tavern` | 302 -> `:8710` (`sillytavern.service`) | `/home/jamesontb/SillyTavern` | SillyTavern roleplay web UI. |
| `/board` | `:7871` | Tailscale HTTPS Web UI | Board web UI. |
| `/healthz` | Local probe | — | JSON `{"status":"ok"}`. |

> **Correction (2026-11-12): the dashboard DOES have a runbook tab now.** It lives in the *user* plugin dir,
> `~/.config/hermes/plugins/runbook/` (`plugin.yaml`, `dashboard/manifest.json`, `dashboard/plugin_api.py`,
> `dashboard/dist/{index.js,style.css}`). `~/.hermes/plugins/runbook` is a symlink to it. The bundled
> `~/.hermes/hermes-agent/plugins/runbook/dashboard` is still an empty shell — ignore it. The gateway only
> mounts tabs declared by `<plugin>/dashboard/manifest.json`.
>
> **Plugin tab CSS must not read `--foreground`.** The dashboard token model is composite:
> `--foreground` = `color-mix(in srgb, var(--foreground-base) var(--foreground-alpha), transparent)`, and the
> shipped themes set `--foreground-alpha: 0` while painting body text with `--midground` (#ffe6cb on teal
> #041c1c, or #ffac02 on #170d02). `var(--foreground, #e6e6e6)` therefore resolves to a *transparent* colour
> (the fallback never applies because the variable IS defined) — layout and borders paint, every label is
> invisible, i.e. "black and shapes". The host also defines no `--border`/`--card`/`--input`/`--primary`/
> `--muted`/`--accent`/`--ring`. Fix: resolve `--rb-fg: var(--midground, #e6e6e6)` and derive borders,
> surfaces, washes and accents locally with `color-mix`; take on-accent text from `var(--background)`.
>
> **Reproduce a tab's render without logging in.** Serve the SPA shell locally
> (`python3 -m http.server 8877 --directory ~/.hermes/hermes-agent/hermes_cli/web_dist`) and read live tokens
> via `getComputedStyle(document.documentElement)` — they are concrete on the shell. Then build a static harness
> page linking the shell's `assets/index-*.css` plus the plugin's `dist/style.css`, mirroring the tab's markup,
> and assert every text node's computed `color` has alpha 1 and contrast > 4.5. All plugin API routes are
> auth-gated (401), so this is the only unattended way to see the tab.
>
> **Host preflight strips list markers: `ol,ul,menu{list-style:none}`.** Tailwind preflight is in the SPA bundle,
> so a plugin rule that sets only `padding-left` on `.rb-doc ul` leaves wrapped lists looking like indented
> paragraphs with no bullets. Any plugin that injects HTML (`dangerouslySetInnerHTML`) must re-declare
> `list-style` for `ul`/`ol` and their nesting levels.
>
> **Sidebar rows in a flex column need `flex: 0 0 auto`.** `.rb-pills` (and `.rb-controls`, `.rb-count`) were
> shrinking below content height and clipping pill glyphs in half, with the count line riding over the cut
> row. Only the scrolling list (`.rb-list`, `flex: 1 1 auto; min-height: 0`) may shrink.
>
> **The host styles bare `<code>` as a highlight: `background: var(--midground); color: var(--background)`.**
> Overriding only `background` on `.rb-doc code` (or any scoped `code` rule) leaves dark-on-dark text at ~1:1.
> Whenever a scoped rule changes a `code` background, set its `color` in the same rule.
>
> **Markdown rendering: `~/projects/theseus-ops/tools/md_render.py` joins hard-wrapped prose.** Report sources are wrapped
> at ~90 columns, so a per-source-line `<p>` (the original behaviour) shattered every paragraph into ragged
> short blocks with paragraph-margin indents. `render()` now accumulates prose lines into one `<p>`, folds
> wrapped list items into their `<li>`, honours two-space hard breaks as `<br>`, and strips a `---`-fenced
> metadata block that appears below an intro H1 (report generators emit title/tags there as well as at byte 0).
> `_is_block_start()` is the predicate that ends a paragraph — keep it in step with the dispatch order in
> `render()`. Four consumers read this module and hold it in memory, so restart all of them after editing:
> `runbook-viewer`, `hermes-dashboard`, `nav-proxy`, `journal-viewer`, `bench-viewer` (`systemctl --user`).
> Check a change with `python3 - <<'PY'` rendering every file in `~/projects/theseus-ops/reports/*.md` and comparing the
> word sequences before/after — that catches dropped content, which structural `<p>` counts do not.
>
> Historical note: before the user plugin existed, `plugins/runbook/dashboard` was empty and the string
> `runbook` appeared nowhere in `hermes_cli/`. A past edit to
> `nav_proxy.py` assumed that route existed and 302'd `/runbook` and `/doc` to `:9120/runbook`, which
> lands on `/login` and then nothing. Restored: both prefixes now proxy to `:8892`, and
> `runbook-viewer.service` is enabled at boot. If the runbook is "missing" again, check
> `systemctl --user is-active runbook-viewer.service` FIRST — the unit ships disabled, and that was
> the actual outage.

---

## 1b. `hermes.loc` — the tailnet name for the Hermes dashboard

`hermes.loc` resolves through Tailscale split-DNS (`loc` -> `100.92.124.37`, talos) to a proxy that forwards to the dashboard on `100.111.129.0:9120`. Phone path: `http://hermes.loc/` -> 302 `/login` -> sign-in (`HERMES_DASHBOARD_BASIC_AUTH_*` from `~/.config/hermes/.env`).

A 400 `Invalid Host header` from hermes.loc means the dashboard's trusted-public-host set was empty. That set comes from `HERMES_DASHBOARD_PUBLIC_URL` (env), falling back to `dashboard.public_url` — but the multi-profile dashboard host resolves `dashboard.public_url` from an empty/default config scope and silently ignores it. Declare the hostname in the env var instead:

```bash
# ~/.config/hermes/.env (loaded by hermes-dashboard.service as EnvironmentFile)
HERMES_DASHBOARD_PUBLIC_URL=http://hermes.loc
```

Restart, then verify with a Host override (reproduces the proxy's request without leaving the box):

```bash
curl -s -o /dev/null -w '%{http_code}\n' -H 'Host: hermes.loc' http://100.111.129.0:9120/api/status   # 200 = accepted
```

This service is a frequent systemd-oomd victim on this RAM-tight box (peak RSS observed 24-25 GB); `oom-kill` journal entries and restarts are expected, not a config bug.

---

## 2. Authentication Protocol

- **Shared Secret Token**:
  `fc_P_ktQwm6G24cDd4szb0ab` (configured in `~/.config/journal-viewer/env`).
- **Session Cookie Creation**:
  Passing `?token=fc_P_ktQwm6G24cDd4szb0ab` on any gateway URL sets a `runbook_token` session cookie (`SameSite=Lax`). Switching between tabs, reports, or services preserves authentication across the session.
- Unauthenticated requests receive HTTP 401.

---

## 3. Tags, Autosorting & Taxonomy Contract

The runbook viewer (`:8892`) dynamically indexes all markdown documents across the box with live tag filtering and multi-mode sorting:

1. **Tag Extraction Priority**:
   - **Explicit YAML Frontmatter**:
     ```markdown
     ---
     title: "My Report Title"
     tags: [hardware, benchmarks, hermes]
     ---
     ```
   - **Inline Hashtags**: Any `#tag` outside fenced code blocks (e.g. `#v320`, `#surgeon`). Programming language syntax (`#if`, `#else`, `#define`, etc.) is automatically ignored.
   - **Automated Topic Inference**: Files are automatically indexed under core taxonomies if text matches system domains:
     - `#hardware`: V320, RX 7700 XT, GPU, VRAM, ROCm, Vulkan
     - `#benchmarks`: Scorecard, throughput, latency, sweeps
     - `#models`: LFM2.5, Qwen, Mellum, APEX, MoE, Bonsai
     - `#hermes`: Kanban, profiles, decomposer, dispatcher
     - `#ariadne`: AST navigation, HFSM, syntax gate
     - `#systems`: Systemd, Tailscale, mesh proxy, CachyOS
     - `#journal`: Daily journal triad entries

2. **Sidebar Navigation & Controls**:
   - **Search Input**: Live client-side fuzzy filter across titles, filenames, and tags.
   - **Interactive Tag Pills**: Clicking `[#hardware]`, `[#models]`, etc., instantly filters the visible document list.
   - **Sort Toggles**:
     - `Newest`: Sorted by modification timestamp descending (default).
     - `A-Z`: Sorted alphabetically by document title.
     - `Source`: Grouped by source repository/directory.

---

## 4. In-Page AI Copilot & Live Editing (`:8892/doc`)

When reading any document on `:8892` or `:8893/doc`, users and agents have access to interactive authoring tools:

1. **In-Page AI Copilot Drawer (`🤖 Copilot`)**:
   - Opens a slide-over assistant drawer connected directly to local models on `llama-swap` (`http://127.0.0.1:8080/v1`).
   - **Automatic Context Injection**: The full markdown content and path of the active document are injected into the system prompt.
   - **Model Selector**: Switch between `APEX MiniPlus` (orchestrator / general coder on V320) and `Mellum Surgeon` (fast AST repair on V320).
   - **Quick Action Buttons**: `Summarize`, `Takeaways`, `Improvements`, `Review`.
   - **Streaming Token Delivery**: Real-time SSE token stream.
   - **1-Click Apply to Editor**: Code and markdown blocks proposed by the model include an `[✏️ Apply to Editor]` button that immediately stages the text into the editor.

2. **Live Document Editor (`✏️ Edit`)**:
   - Toggles into a full-height raw Markdown editor.
   - **Atomic Save (`💾 Save to Disk`)**: POSTs to `/doc/save` (`runbook_viewer.py`), which writes to a temporary file (`.md.tmp`) and swaps atomically via `os.replace`.
   - Immediate live re-render with updated Mermaid diagrams and tag index upon save.
   - Direct raw markdown download: `/doc/raw?p=<filepath>`.

---

## 5. Authoring & Editing Workflow (Zero-Yak Rule)

When asked to update, view, or generate web content for this machine:

1. **Target Markdown Directly**:
   - Write or edit `.md` files in their respective folders (`~/projects/theseus-ops/reports/`, `~/journal/`, `~/Documents/systems/`).
   - **Never modify web server scripts** (`runbook_viewer.py`, `nav_proxy.py`, etc.) merely to publish content.

2. **Runbook & Report Rules (`~/projects/theseus-ops/reports/`)**:
   - Every file **must** begin with a top-level `# Title` on line 1.
   - Code blocks must have balanced fences (` ``` `).
   - Never embed unsafe raw HTML tags like script, iframe, or object.
   - Files are indexed dynamically—no server reload is required.

3. **Ground Truth vs. Historical Stepping Stones**:
   - **Living Reference Documents**:
     - [`~/projects/theseus-ops/reports/01-runbook.md`](/home/jamesontb/projects/theseus-ops/reports/01-runbook.md) — Live operations and model routing runbook.
     - [`~/projects/theseus-ops/reports/49-model-recommendations-and-benchmarks.md`](/home/jamesontb/projects/theseus-ops/reports/49-model-recommendations-and-benchmarks.md) — Hardware matrix and benchmark scorecards.
     - [`/mnt/newvolume/AI/spark-v320-bench/GFX900-DECODE-COST-MODEL.md`](/mnt/newvolume/AI/spark-v320-bench/GFX900-DECODE-COST-MODEL.md) & [`v320-quirks.md`](/mnt/newvolume/AI/spark-v320-bench/v320-quirks.md) — Vega 10 / V320 hardware ground truth.
   - Avoid creating duplicate runbook variants or treating intermediate task logs (e.g. numbered reports 11–38 or voided bench logs) as current state.

4. **Always Validate with `site-content-lint`**:
   Before finishing any markdown change, run:
   ```bash
   python3 /home/jamesontb/projects/theseus-ops/tools/site_content_lint.py <path-to-file.md>
   # Or validate everything:
   python3 /home/jamesontb/projects/theseus-ops/tools/site_content_lint.py --all
   ```

   Any doc written from 2026-11-17 also passes the language gate, which is the docs standard
   (skill: `asd-ste100`):
   ```bash
   ste-lint <path-to-file.md>          # exit 1 on a defect; --warn for advisory
   ste-lint --all                      # legacy corpus, report only, exit 0
   ```
   Zero errors is the bar. `--all` covers 125 reports and will report ~1,700 pre-standard
   defects; do not try to clear that backlog.

5. **Rebuild Hooks (When Required)**:
   - For `/systems` wiki: `systemctl --user start systems-docs-build.service`
   - For `/dashboard`: `python3 /mnt/newvolume/AI/spark-v320-bench/scripts/gen-dashboard.py`
   - All other routes (`/runbook`, `/journal`, `/bench`) are live-rendered immediately.
