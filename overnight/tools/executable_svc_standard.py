#!/usr/bin/env python3
"""Service and watcher standard: enumerate, probe, flag regressions.

An AI-maintained box drifts. The discipline that holds is the same one used
for requirements: every service and timer gets a probe, and anything that
was healthy at last check but is not now is flagged as a regression rather
than quietly listed.

State is persisted to services_state.json so "was fine" is a real claim and
not a guess based on the current snapshot.

Usage:
    svc-standard            # live table + regression flags
    svc-standard --json
    svc-standard --probe    # run endpoint probes (slower)
    svc-standard --baseline # record current health as the reference
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

STATE = Path("/home/jamesontb/overnight/services_state.json")
TAIL = "100.111.129.0"

def resolve_unit(prefix: str) -> str | None:
    """Find the real unit name behind a prefix.

    Hermes' gateway unit is `hermes-gateway-<hash>.service`, not
    `hermes-gateway.service`. Hardcoding the short name makes a perfectly
    healthy service look inactive -- exactly the kind of false alarm that
    trains you to ignore the page.
    """
    out = sh("systemctl --user list-units --all --no-legend 2>/dev/null "
             f"| awk '$1 ~ /^{prefix}/ {{print $1}}'")
    names = [n for n in out.split() if n]
    for n in names:
        if unit_active(n.rsplit(".", 1)[0]) == "active":
            return n
    return names[0] if names else None


# name -> (kind, probe url, expected code, human link url)
# Probe URL and link URL differ on purpose: /healthz is the right thing to
# poll and a terrible thing to send a human to.
SERVICES = {
    "llama-swap":       ("system", "http://127.0.0.1:8080/v1/models", 200, "http://127.0.0.1:8080/v1/models"),
    "hermes-gateway":   ("prefix", None, None, None),
    "hermes-dashboard": ("service", f"http://{TAIL}:9120/api/plugins/runbook/docs", 401, f"http://{TAIL}:9120/runbook"),
    "overnight-worker": ("service", None, None, None),
    "bench-viewer":     ("service", f"http://{TAIL}:8890/healthz", 200, f"http://{TAIL}:8890/"),
    "journal-viewer":   ("service", f"http://{TAIL}:8891/", 401, f"http://{TAIL}:8891/"),
    "nav-proxy":        ("service", f"http://{TAIL}:8893/healthz", 200, f"http://{TAIL}:8893/board"),
}

TIMERS = ["journal-prompt", "journal-nudge-2", "journal-nudge-3", "journal-nudge-4"]


def sh(cmd: str, timeout: int = 20) -> str:
    try:
        p = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=timeout)
        return p.stdout.strip()
    except Exception:
        return ""


def unit_active(name: str) -> str:
    return sh(f"systemctl --user is-active {name}.service 2>/dev/null")


def timer_state(name: str) -> dict:
    out = sh(f"systemctl --user show {name}.timer -p ActiveState -p NextElapseUSecRealtime "
             f"-p LastTriggerUSec --value 2>/dev/null")
    props = sh(f"systemctl --user show {name}.timer -p ActiveState -p NextElapseUSecRealtime "
               f"-p LastTriggerUSec 2>/dev/null")
    d = {}
    for ln in props.splitlines():
        if "=" in ln:
            k, _, v = ln.partition("=")
            d[k] = v
    return d


def probe(url: str, expect: int | None, timeout: int = 8) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception as e:
        return {"code": 0, "ok": False, "note": type(e).__name__}
    ok = (code == expect) if expect is not None else (200 <= code < 400)
    return {"code": code, "ok": ok, "expect": expect}


def gather(do_probe: bool) -> dict:
    snap = {"services": {}, "timers": {}, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    for name, (kind, url, expect, link) in SERVICES.items():
        if kind == "system":
            unit = "strata-necromancer.service"
            st = sh("systemctl is-active strata-necromancer.service 2>/dev/null")
        elif kind == "prefix":
            unit = resolve_unit(name)
            if not unit:
                snap["services"][name] = {"active": "missing", "healthy": False,
                                          "note": "no matching unit found"}
                continue
            st = unit_active(unit.rsplit(".", 1)[0])
        else:
            unit = f"{name}.service"
            st = unit_active(name)
        entry = {"active": st, "unit": unit}
        if link:
            entry["url"] = link
        # A oneshot that drained successfully is fine; only "failed" is not.
        if st == "inactive":
            res = sh(f"systemctl --user show {name}.service -p Result --value")
            entry["result"] = res or "n/a"
            entry["healthy"] = res in ("success", "", "n/a")
            entry["note"] = "oneshot drained"
        else:
            entry["healthy"] = st == "active"
        if url and do_probe:
            p = probe(url, expect)
            entry["http"] = p
            if not p["ok"]:
                entry["healthy"] = False
        snap["services"][name] = entry

    for t in TIMERS:
        info = timer_state(t)
        snap["timers"][t] = {
            "active": info.get("ActiveState", "?"),
            "next": info.get("NextElapseUSecRealtime", "-"),
            "last": info.get("LastTriggerUSec", "-"),
            "healthy": info.get("ActiveState") == "active",
        }
    return snap


def flag_regressions(snap: dict, base: dict | None) -> list[str]:
    """Only claim a regression if the baseline was previously healthy."""
    if not base:
        return []
    out = []
    for name, cur in snap["services"].items():
        was = base.get("services", {}).get(name)
        if was and was.get("healthy") and not cur.get("healthy"):
            out.append(f"SERVICE {name}: was healthy, now "
                       f"{cur.get('active')}/{cur.get('result','')}")
    for name, cur in snap["timers"].items():
        was = base.get("timers", {}).get(name)
        if was and was.get("healthy") and not cur.get("healthy"):
            out.append(f"TIMER {name}: was active, now {cur.get('active')}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(prog="svc-standard")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--baseline", action="store_true", help="record current health as reference")
    args = ap.parse_args()

    snap = gather(args.probe)
    base = None
    if STATE.is_file():
        try:
            base = json.loads(STATE.read_text())
        except json.JSONDecodeError:
            base = None

    regressions = flag_regressions(snap, base)

    if args.baseline:
        STATE.write_text(json.dumps(snap, indent=2))
        print(f"baseline recorded to {STATE} at {snap['at']}")

    if args.json:
        print(json.dumps({"snapshot": snap, "baseline": base,
                          "regressions": regressions}, indent=2))
        return 1 if regressions else 0

    print(f"services & watchers — {snap['at']}\n")
    print(f"{'unit':<22} {'state':<10} {'health':<8} detail")
    print("-" * 74)
    for name, e in sorted(snap["services"].items()):
        h = "OK" if e.get("healthy") else "FAIL"
        bits = []
        if e.get("result"):
            bits.append(f"result={e['result']}")
        if e.get("note"):
            bits.append(e["note"])
        if e.get("http"):
            bits.append(f"http={e['http']['code']}(want {e['http'].get('expect','2xx')})")
        print(f"{name:<22} {e['active']:<10} {h:<8} {' '.join(bits)}")

    print(f"\n{'timer':<22} {'state':<10} {'health':<8} next")
    print("-" * 74)
    for name, e in sorted(snap["timers"].items()):
        nxt = e.get("next", "-")
        nxt = time.strftime("%m-%d %H:%M", time.localtime(nxt)) if nxt[:10].isdigit() else nxt
        print(f"{name:<22} {e['active']:<10} {'OK' if e['healthy'] else 'FAIL':<8} {nxt}")

    print()
    if base is None:
        print("no baseline yet — run `svc-standard --baseline` once healthy, "
              "afterwards regressions are flagged.")
    elif regressions:
        print(f"REGRESSIONS ({len(regressions)}):")
        for r in regressions:
            print(f"  ! {r}")
    else:
        print("no regressions vs baseline.")
    return 1 if regressions else 0


if __name__ == "__main__":
    sys.exit(main())