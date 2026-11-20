---
name: research
description: Investigate a question against high-trust primary sources and capture the findings as a Markdown file in the repo. Use when the user wants a topic researched, docs or API facts gathered, or reading legwork delegated to a background agent.
---

Spin up a **background agent** to do the research, so you keep working while it reads. Start it with a fresh context window.

Its job:

1. Investigate the question against **primary sources** (official docs, source code, specs, first-party APIs), not a secondary write-up of them. Follow every claim back to the source that owns it.
2. Write the findings to a single Markdown file, citing each claim's source.
3. Save it where the repo already keeps such notes; match the existing convention, and if there is none, put it somewhere sensible and say where.

## Retrieval proof is mandatory

A citation is a receipt, not a recollection. Never write a source from memory — model priors
produce plausible arXiv IDs with correct-looking titles, which is the failure mode that makes a
report impossible to audit after the fact.

For every external claim, the report must carry all three:

- the **URL actually fetched** (not an ID reconstructed from memory);
- the **title as returned by the fetch**, in the page's own words;
- a **quoted span** from the source supporting the specific number or claim.

If retrieval is unavailable, say so at the top of the report and mark every external claim
`UNVERIFIED — no retrieval this session`. A negative literature claim ("no paper reports X") is
the strongest claim in any report and needs the most retrieval, never the least: it is the one the
reader cannot check without repeating the search.

Verify the mechanism before relying on it — a profile can carry `mcp_servers` entries that never
start, and a `web.backend` with no API key resolves to nothing. One real fetch is the only proof
the eyes are open.

On this host SearXNG serves JSON at `http://127.0.0.1:8088/search?q=…&format=json`; the `searxng`
MCP adds `searxng_web_search` + `web_url_read`; `docker restart searxng` fixes an empty body.
Profiles do not inherit `mcp_servers` from the root config — each needs its own entry, and the
target is selected with `HERMES_HOME=~/.config/hermes/profiles/<name>`.
