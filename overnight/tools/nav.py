#!/usr/bin/env python3
"""Shared header nav for the three tailnet viewers.

They live on separate ports (8890 bench / 8891 journal / 8892 runbook),
which is fine but makes moving between them fiddly. This renders the same
bar on every one and carries the shared token across the port change --
otherwise you land on a 401 the moment you switch.

Also exposes /healthz so every viewer can be probed identically.
"""
from __future__ import annotations

import html
import re
import urllib.parse

TAIL = "100.111.129.0"
MESH = "cachyos.tail48cc99.ts.net"

# Grouped by origin. Ours are plain HTTP on the tailnet IP; the rest are
# fronted by `tailscale serve` and are therefore HTTPS on the meshname.
# Both kinds are reachable from a phone, they just speak different schemes.
PROXY = f"http://{TAIL}:8893"

PAGES = [
    ("made today", [
        ("runbook", f"http://{TAIL}:9120/runbook", "runbook", False),
        ("journal", f"{PROXY}/journal", "journal", True),
        ("bench", f"{PROXY}/bench", "bench", False),
    ]),
    # Routed through the injecting proxy so these get the bar as well.
    ("itil-prep", [
        ("dashboard", f"{PROXY}/dashboard", "spark v320 dashboard", False),
        ("prep", f"{PROXY}/prep", "ITIL 4 prep", False),
    ]),
    ("system", [
        ("board", f"{PROXY}/board", "board", False),
        ("systems", f"{PROXY}/systems", "README — systems", False),
        ("kanban", f"http://{TAIL}:9120", "kanban", False),
        ("diff", f"{PROXY}/diff", "diff viewer", False),
        ("tavern", f"http://{TAIL}:8710", "sillytavern", False),
        ("h1", f"http://{TAIL}:9119", "hermes 1", False),
    ]),
]

NAV_CSS = """
.nav{display:flex;gap:6px;align-items:center;margin:-6px 0 18px;
     padding-bottom:12px;border-bottom:1px solid #21262d;flex-wrap:wrap}
.nav a{padding:4px 11px;border-radius:5px;text-decoration:none;font-size:12px;
      color:#8b949e;border:1px solid #30363d;background:#161b22;display:inline-flex;align-items:center}
.nav a:hover{color:#c9d1d9;border-color:#484f58}
.nav a.on{color:#58a6ff;border-color:#1f6feb;background:#0d2740}
.nav .sp{flex:1}
.nav .tok{color:#6e7681;font-size:11px}
.nav .grp{color:#6e7681;font-size:10px;text-transform:uppercase;letter-spacing:.6px;
          margin:0 4px 0 10px}
.nav .grp:first-child{margin-left:0}
.nav .health{font-size:10px;color:#6e7681;margin-left:5px}

@media(max-width:820px){
  .nav{overflow-x:auto;flex-wrap:nowrap;-webkit-overflow-scrolling:touch;
       padding:4px 0 10px;margin:0 0 14px;scrollbar-width:none}
  .nav::-webkit-scrollbar{display:none}
  .nav a{flex-shrink:0;padding:6px 12px;font-size:13px;min-height:32px}
  .nav .grp{flex-shrink:0;font-size:10px;margin:0 4px 0 8px}
  .nav .tok{display:none}
}
"""


def nav_html(current: str, token: str | None, extra: str = "") -> str:
    """Render the bar. `current` is the key of the active page."""
    q = ("?token=" + urllib.parse.quote(token)) if token else ""
    items = []
    for group, pages in PAGES:
        chips = []
        for key, base, label, needs_token in pages:
            cls = "on" if key == current else ""
            href = base + q if (needs_token and token) else base
            chips.append(f'<a class="{cls}" href="{href}">{html.escape(label)}</a>')
        items.append(f'<span class="grp">{html.escape(group)}</span>{"".join(chips)}')
    toknote = ('<span class="tok">token on our pages only</span>' if token else "")
    return (f'<div class="nav">{"".join(items)}'
            f'<span class="sp"></span>{toknote}{extra}</div>')


def health_check(port: int, https: bool = False, path: str = "/") -> str:
    """Best-effort reachability string for a page, for the nav status row."""
    import urllib.request
    url = (f"https://{MESH}:{port}{path}" if https else f"http://{TAIL}:{port}{path}")
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return str(r.status)
    except urllib.error.HTTPError as e:
        return str(e.code)
    except Exception as e:
        return type(e).__name__


def page_shell(title: str, body: str, css: str, current: str = "",
               token: str | None = None, extra_nav: str = "",
               refresh: int | None = None) -> bytes:
    """Wrap a page body in the standard document chrome + nav."""
    meta = f'<meta http-equiv="refresh" content="{refresh}">' if refresh else ""
    mermaid_script = (
        '<script>'
        'window.__runMermaid = function() {'
        '  if (typeof mermaid === "undefined") return;'
        '  try {'
        '    mermaid.initialize({'
        '      startOnLoad: false,'
        '      theme: "dark",'
        '      themeVariables: {'
        '        darkMode: true,'
        '        background: "#161b22",'
        '        primaryColor: "#1f6feb",'
        '        primaryTextColor: "#f0f6fc",'
        '        primaryBorderColor: "#30363d",'
        '        lineColor: "#58a6ff",'
        '        textColor: "#e6edf3",'
        '        mainBkg: "#161b22",'
        '        nodeBorder: "#30363d",'
        '        clusterBkg: "#0d1117",'
        '        clusterBorder: "#30363d",'
        '        defaultLinkColor: "#58a6ff",'
        '        titleColor: "#58a6ff",'
        '        edgeLabelBackground: "#161b22"'
        '      },'
        '      securityLevel: "loose"'
        '    });'
        '    mermaid.run({ querySelector: "pre.mermaid" }).catch(function(e) {'
        '      console.warn("Mermaid batch run error:", e);'
        '      document.querySelectorAll("pre.mermaid").forEach(function(el) {'
        '        try { mermaid.run({ nodes: [el] }); } catch(err) { console.error("Mermaid node error:", err); }'
        '      });'
        '    });'
        '  } catch(err) {'
        '    console.error("Mermaid initialization failed:", err);'
        '  }'
        '};'
        '</script>'
        '<script src="/static/mermaid.min.js" onload="window.__runMermaid && window.__runMermaid()"></script>'
        '<script>'
        '(function() {'
        '  function init() {'
        '    if (typeof mermaid !== "undefined") {'
        '      window.__runMermaid();'
        '    } else {'
        '      var s = document.createElement("script");'
        '      s.src = "https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js";'
        '      s.onload = function() { window.__runMermaid && window.__runMermaid(); };'
        '      document.head.appendChild(s);'
        '    }'
        '  }'
        '  if (document.readyState === "loading") {'
        '    document.addEventListener("DOMContentLoaded", init);'
        '  } else {'
        '    init();'
        '  }'
        '})();'
        '</script>'
    )
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">{meta}'
        f'<title>{html.escape(title)}</title>'
        f'<style>{NAV_CSS}{css}</style></head><body>'
        f'{nav_html(current, token, extra_nav)}{body}{mermaid_script}</body></html>'
    ).encode()


def scoped_css() -> str:
    """Nav CSS hardened against host-page rules.

    An injected bar lands inside somebody else's stylesheet, so a bare
    `a{...}` or `body{font-family:...}` in the host bleeds into it. The bar
    is therefore wrapped in #navtop, every selector is prefixed, and the
    properties hosts most often override are marked !important.
    """
    raw = NAV_CSS.replace(".nav", "#navtop")
    important = {"color", "background", "border", "font", "padding",
                 "margin", "text-decoration", "display"}

    def fix_decl(d: re.Match) -> str:
        prop, val = d.group(1).strip(), d.group(2).strip()
        if prop in important:
            val = re.sub(r"!important", "", val).rstrip(";").strip() + " !important"
        return f"{prop}: {val};"

    # Rewrite ONLY inside braces. An earlier version rewrote whole lines
    # and turned the selector `a:hover` into the invalid `a: hover;`.
    def fix_rule(rule: re.Match) -> str:
        sel, block = rule.group(1), rule.group(2)
        return sel + "{" + re.sub(r"([a-z-]+)\s*:\s*([^;{}]+);?", fix_decl, block) + "}"

    out = [fix_rule(m) if m else line
           for line in raw.splitlines()
           if line.strip()
           for m in [re.match(r"\s*(.+?)\s*\{(.*)\}\s*$", line)]]
    return "\n".join(out) + "\n"


def nav_block(current: str, token: str | None, extra: str = "") -> str:
    """Bar markup plus its own scoped stylesheet, ready to inject anywhere."""
    return (f'<div id="navtop">{nav_html(current, token, extra)}</div>'
            f'<style>{scoped_css()}</style>')


HEALTH_BODY = b'{"status":"ok"}'