---
name: searxng
description: Query external web/documentation via local SearXNG CLI companion.
metadata:
  token_budget: 110
---

# Brokkr Web/Doc Search (SearXNG)

When local codebase facts are insufficient and external documentation is required:

### Deterministic Search Command:
```bash
python3 tools/brokkr_search.py "<query>" [--limit 3] [--cat science|general]
```

### Operational Rules:
1. **Local Grep First**: Never query SearXNG for symbols that exist in this repo.
2. **Minimal Fan-Out**: Use max `--limit 3` to keep context clean.
3. **Receipt Emission**: Quote the primary source link in your `kanban_comment` or review request.
