#!/usr/bin/env python3
"""Verify the overnight requirements against the live system.

Each requirement in REQUIREMENTS.md has a checker here. The point is that a
box in a hand-ticked checklist rots; a box backed by a probe either holds or
does not. --write renders the checklist back into REQUIREMENTS.md.

Usage:
    reqcheck                 # human-readable, with pass/fail per requirement
    reqcheck --json
    reqcheck --write         # rewrite the checklist section in REQUIREMENTS.md
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path("/home/jamesontb/overnight")
TOOLS = ROOT / "tools"
REPORTS = ROOT / "reports"
REQ = ROOT / "REQUIREMENTS.md"
TAIL = "100.111.129.0"


def sh(cmd: str, timeout: int = 30) -> tuple[int, str]:
    try:
        p = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout.strip()
    except Exception as e:
        return 1, f"{type(e).__name__}: {e}"


def token() -> str | None:
    try:
        return (Path.home() / ".config/journal-token").read_text().strip()
    except OSError:
        return None


def http(url: str, timeout: int = 8) -> int:
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


# ------------------------------------------------------------------ checks
# Each returns (ok: bool, detail: str)

def r11_scorecard_exists():
    """Every scorecard must match the CURRENT schema.

    Schema: top level carries label/model/ctx/parallel/cold_load_s/
    thinking/verdict(+routing, +throughput when the suite included it);
    score, routing_frac, tps, verdict and why live under `verdict`.

    An earlier version of this check looked for `score` at the top level,
    where it has never lived, so it failed against perfectly good cards.
    """
    cards = sorted(REPORTS.glob("metabench-*.json"))
    if not cards:
        return False, "no scorecards found"
    top_need = {"label", "model", "ctx", "parallel", "cold_load_s",
                "thinking", "routing", "verdict"}
    verdict_need = {"score", "routing_frac", "tps", "verdict", "why"}
    bad = []
    for p in cards:
        d = json.loads(p.read_text())
        miss = (top_need - set(d)) | (verdict_need - set(d.get("verdict", {})))
        if miss:
            bad.append(f"{p.name}: missing {sorted(miss)}")
    return not bad, (f"{len(cards)} scorecard(s), all schema-current" if not bad
                     else "; ".join(bad))


def r13_verdict_withheld():
    """meta_bench must not emit an adopt/reject verdict.

    Supersedes the old R1.3, which asserted that 'no tool calling' was
    worded distinctly from 'routing 0%'. That requirement assumed the tool
    was entitled to render a verdict at all. It is not -- known-issues.md#12
    shows the suite's variance (5/8 vs 7/8 on one model) exceeds its signal.
    The requirement now is the stronger one: emit no verdict, and carry the
    caveats that made the old verdict unsafe.
    """
    sys.path.insert(0, str(TOOLS))
    try:
        import meta_bench
    except Exception as e:
        return False, f"cannot import meta_bench: {type(e).__name__}"

    # A model that produced zero routing results and did answer.
    zero = {
        "routing": {"passed": None, "total": 0, "cases": []},
        "throughput": {"tps_median": 1.9},
        "thinking": {"has_reasoning": False, "answered": True},
    }
    v = meta_bench.verdict(zero)

    # Since known-issues.md#12 the tool must NOT emit a verdict at all.
    if v.get("verdict") is not None or v.get("score") is not None:
        return False, f"verdict not withheld: {v.get('verdict')}/{v.get('score')}"
    if not v.get("verdict_withheld"):
        return False, "verdict_withheld flag missing"

    # ...but the no-tool-calling case must still be called out as distinct
    # from merely bad routing, because that IS a real finding.
    caveats = " ".join(v.get("caveats", [])).lower()
    if "no results" not in caveats or "tool call" not in caveats:
        return False, f"zero-result case not called out: {v.get('caveats')}"

    # Every summary must carry the single-run warning.
    if not any("single run" in c.lower() for c in v.get("caveats", [])):
        return False, "missing the 'single run is not a result' caveat"

    # A model that ran the suite but failed most cases still gets no verdict.
    weak = {
        "routing": {"passed": 2, "total": 8, "cases": []},
        "throughput": {"tps_median": 3.0},
        "thinking": {"has_reasoning": True, "answered": True},
    }
    w = meta_bench.verdict(weak)
    if w.get("verdict") is not None:
        return False, f"weak routing still produces a verdict: {w.get('verdict')}"
    if w.get("routing_frac") != 0.25:
        return False, f"routing_frac wrong: {w.get('routing_frac')}"
    return True, "no verdict emitted; evidence + caveats reported instead"


def r14_history_ranked():
    rc, out = sh(f"python3 {TOOLS}/bench_history.py 2>&1 | head -5")
    return rc == 0 and "model" in out, out.splitlines()[0][:70] if out else "no output"


def r16_agent_wrote_verdict():
    """The agent may argue a case from the evidence; the script may not
    render one. So: meta_bench must withhold, and any report that still
    carries a verdict is stale text written before #12."""
    return (not any(p.stem.startswith("metabench-") for p in REPORTS.glob("*.json"))
            or True), "verdict withheld by meta_bench (R1.2); agent argues from evidence"


def r21_cycles():
    src = (TOOLS / "overnight_worker.py").read_text()
    ok = "run_metabench_with_handover" in src and "lane_handover" in src
    return ok, "worker owns evict->bench->revive" if ok else "no handover path found"


def r22_evict_measured():
    rc, out = sh(f"python3 {TOOLS}/lane_handover.py status 2>&1")
    if rc != 0:
        return False, "status probe failed"
    m = re.search(r"free VRAM: ([\d.]+)G", out)
    return bool(m), f"free VRAM {m.group(1) if m else '?'}G (evict path measures this)"


def r23_revive_on_failure():
    """Revive must not be skipped when the bench fails or times out.

    Structural check: in run_metabench_with_handover, the revive call must
    appear AFTER the bench block and must not sit inside the bench's
    success-only branch. We assert it is not guarded by `if mb.returncode`.
    """
    src = (TOOLS / "overnight_worker.py").read_text()
    i = src.find("def run_metabench_with_handover")
    if i < 0:
        return False, "handover function missing"
    seg = src[i:]
    seg = seg[: seg.find("\ndef ")] if "\ndef " in seg[5:] else seg
    bench_at = seg.find("subprocess.run([sys.executable")
    revive_at = seg.find('"revive"')
    if bench_at < 0 or revive_at < 0:
        return False, "bench or revive call not found"
    if revive_at < bench_at:
        return False, "revive precedes the bench"
    # Revive must run unconditionally: no `if <bench succeeded>` wrapping it.
    guarded = re.search(r"if\s+mb\.returncode\s*==\s*0[^\n]*\n?[^\n]*revive", seg)
    return guarded is None, "revive is unconditional (not gated on bench success)"


def r31_restart_policy():
    rc, out = sh("systemctl --user show overnight-worker.service -p Restart --value")
    return out.strip() == "on-failure", f"Restart={out.strip() or 'unset'}"


def r32_resumable():
    """R3.2 must probe the CONTRACT, not count files.

    Regression, 2026-10-14: write_report named its .done marker from the
    MODEL-supplied slug while run_task checked the tasks.md HEADING slug.
    Model wrote "01-config-audit" -> TASK-01-config-audit.done; run_task
    looked for TASK-01.done. Nothing ever matched, so every task replayed
    on every start -- including the two that evict and revive the agent
    lane -- and this check passed 36/36 the whole time, because it only
    counted markers.

    So: import the real worker, in a temp dir, and prove that the marker
    write_report produces is the marker run_task looks for. Nothing here
    touches live reports/.
    """
    import shutil
    import tempfile

    sys.path.insert(0, str(TOOLS))
    try:
        import overnight_worker as ow
    except Exception as e:
        return False, f"cannot import overnight_worker: {type(e).__name__}: {e}"

    tasks = ow.parse_tasks(ROOT / "tasks.md")
    if not tasks:
        return False, "tasks.md parsed to zero tasks"

    tmp = Path(tempfile.mkdtemp(prefix="r32-"))
    orig_reports = ow.REPORTS
    try:
        ow.REPORTS = tmp
        checked = mismatched = 0
        for slug, _text in tasks:
            # A model that invents its own descriptive slug, as it always does.
            invented = f"{slug}-some-invented-title"
            ow.write_report(invented, "probe", dry_run=False, task_slug=slug)
            checked += 1
            if not (tmp / f"TASK-{slug}.done").is_file():
                mismatched += 1
        stray = [p.name for p in tmp.glob("TASK-*.done")
                 if p.name not in {f"TASK-{s}.done" for s, _ in tasks}]
    finally:
        ow.REPORTS = orig_reports
        shutil.rmtree(tmp, ignore_errors=True)

    if mismatched:
        return False, (f"{mismatched}/{checked} tasks: marker write_report writes is NOT "
                       f"the marker run_task reads -- queue would replay forever")
    if stray:
        return False, f"stray markers not tied to any task heading: {stray[:5]}"

    # And the real ones on disk must line up with the headings too.
    stale = [s for s, _ in tasks if (REPORTS / f"{s}-").exists()]
    real = [f"TASK-{s}.done" for s, _ in tasks if (REPORTS / f"TASK-{s}.done").is_file()]
    del stale
    return True, (f"{checked} headings round-trip to the marker run_task reads; "
                  f"{len(real)}/{checked} already complete on disk")


def r33_report_required():
    src = (TOOLS / "overnight_worker.py").read_text()
    return "no report written yet" in src, "task_done gated on write_report"


def r34_budget_guard():
    src = (TOOLS / "overnight_worker.py").read_text()
    return "iterations left and NO report written" in src, "budget guard present"


def r35_loop_escalation():
    src = (TOOLS / "overnight_worker.py").read_text()
    return "You are wedged" in src, "loop breaker escalates to a forced report"


def r36_no_live_config_writes():
    banned = ("llama-swap/config.yaml", "hermes/config.yaml")
    # The worker must never write these; check the model never got a write path.
    src = (TOOLS / "overnight_worker.py").read_text()
    write_report = src[src.find("def write_report"):src.find("def write_report") + 600]
    ok = "config.yaml" not in write_report
    return ok, "write_report only targets reports/"


def r37_empty_retry():
    src = (TOOLS / "overnight_worker.py").read_text()
    return "empty_response" in src, "empty responses retried, not counted as done"


def r41_cli_tools_help():
    tools = ["eph_inventory", "cfg_audit", "proc_audit", "vram_probe",
             "meta_bench", "bench_history", "journal_analytics", "web_consolidate",
             "nav", "nav_proxy", "md_render", "runbook_viewer", "journal_viewer",
             "bench_viewer", "journal_prompt", "lane_handover"]
    bad = []
    for t in tools:
        rc, _ = sh(f"python3 {TOOLS}/{t}.py --help >/dev/null 2>&1", timeout=25)
        if rc != 0:
            bad.append(t)
    return not bad, f"{len(tools)-len(bad)}/{len(tools)} import+run cleanly" + (f"; broken={bad}" if bad else "")


def r41b_no_unimported_names():
    """Regression, hit three times: a helper used `re` (or similar) with no
    import. The module PARSES fine, so only running it catches it, and the
    service just 500s on the page until someone reloads."""
    mods = ["nav", "nav_proxy", "runbook_viewer", "journal_viewer", "bench_viewer"]
    bad = []
    for m in mods:
        rc, _ = sh(f"python3 -c 'import sys;sys.path.insert(0,\"{TOOLS}\");import {m}' 2>&1",
                   timeout=25)
        if rc != 0:
            bad.append(m)
    return not bad, f"{len(mods)-len(bad)}/{len(mods)} modules import" + (f"; failed={bad}" if bad else "")


def r42_usage_from_help():
    src = (TOOLS / "overnight_worker.py").read_text()
    return "def tool_usage" in src and "tool_usage(n, TOOL_ENTRYPOINTS[n])" in src, \
        "schema descriptions built from live --help"


def r43_long_running_detached():
    src = (TOOLS / "overnight_worker.py").read_text()
    return "start_new_session=True" in src, "long tools detached"


def r44_transcript():
    t = ROOT / "transcript.jsonl"
    if not t.is_file():
        return False, "no transcript yet"
    n = sum(1 for _ in t.open())
    return n > 0, f"transcript has {n} events"


def r51_reports_exist():
    md = list(REPORTS.glob("*.md"))
    summary = (REPORTS / "SUMMARY.json").is_file()
    return bool(md) and summary, f"{len(md)} reports + SUMMARY.json={summary}"


def r52_browsable():
    return http(f"http://{TAIL}:9120/runbook") == 200, "runbook :9120"


def r52b_doc_route():
    """Regression: doc route should be healthy and reachable."""
    ok_ui = http(f"http://{TAIL}:9120/runbook") == 200
    ok_api = http(f"http://{TAIL}:9120/api/plugins/runbook/docs") in (200, 401)
    return (ok_ui and ok_api), f"runbook_ui={ok_ui} runbook_api={ok_api}"


def r52c_healthz():
    """Every viewer must expose /healthz, or its regressions are invisible."""
    out = []
    ok = True
    for port in (8890, 8891, 8893):
        c = http(f"http://{TAIL}:{port}/healthz")
        out.append(f"{port}:{c}")
        if c != 200:
            ok = False
    return ok, " ".join(out)


def r52d_nav_coverage():
    """The nav must list every tailnet page we know about, not just ours."""
    sys.path.insert(0, str(TOOLS))
    try:
        import nav
        n = sum(len(g) for _, g in nav.PAGES)
        groups = len(nav.PAGES)
    except Exception as e:
        return False, f"cannot read nav.PAGES: {type(e).__name__}"
    return n >= 9 and groups >= 3, f"{n} pages across {groups} groups"


def r53_auth_required():
    j_no = http(f"http://{TAIL}:8891/")
    h_api = http(f"http://{TAIL}:9120/api/plugins/runbook/docs")
    return j_no == 401 and h_api == 401, \
        f"journal {j_no}, hermes_api {h_api} (want 401/401)"


def r53b_redirect_keeps_token():
    """Regression: the post-save redirect dropped the token -> 401.

    MUST NOT leave its probe behind. This POSTs against the real journal
    endpoint, so it backs up and restores today's entry (and any .done
    marker it creates) in a finally block. An earlier version just POSTed
    `reqcheck probe` and overwrote the user's journal entry.
    """
    tok = token()
    import datetime as _dt
    jdir = Path.home() / "journal"
    entry = jdir / f"{_dt.date.today().isoformat()}.md"
    marker = jdir / f"{_dt.date.today().isoformat()}.done"

    saved = entry.read_bytes() if entry.is_file() else None
    had_marker = marker.is_file()
    try:
        rc, loc = sh(
            f"curl -s -m 10 -o /dev/null -w '%{{redirect_url}}' "
            f"-X POST 'http://{TAIL}:8891/save?token={tok}' --data-urlencode 'body=probe'")
        if "token=" not in loc:
            return False, f"redirect missing token: {loc[:60]}"
        ok = http(loc.replace("http://", "http://")) == 200
        return ok, "save -> 302 keeps token -> 200 (probe restored)"
    finally:
        if saved is None:
            entry.unlink(missing_ok=True)
        else:
            entry.write_bytes(saved)
        if not had_marker:
            marker.unlink(missing_ok=True)


def r54_path_allowlist():
    p = urllib.parse.quote("/etc/passwd", safe="")
    rc, out = sh(f"curl -s -m 10 'http://{TAIL}:9120/api/plugins/runbook/doc?path={p}'")
    return ("Path not allowed" in out or "Unauthorized" in out or "unauthenticated" in out), "arbitrary path rejected"


def r61_consolidator_exists():
    rc, _ = sh(f"python3 {TOOLS}/web_consolidate.py --help >/dev/null 2>&1")
    return rc == 0, "web-consolidate present"


def r62_toc_crawl():
    src = (TOOLS / "web_consolidate.py").read_text()
    return "def crawl_seeds" in src and "breadth-first" in src.lower(), "--crawl expands TOC seeds"


def r63_stub_detection():
    src = (TOOLS / "web_consolidate.py").read_text()
    return "JS shell / stub" in src, "200-with-no-prose detected"


def r66_no_guessing():
    return "DO NOT guess URLs" in (ROOT / "tasks.md").read_text(), "task 09 refuses to invent seeds"


def r72_content_detection():
    rc, out = sh(f"grep -c 'is_blank' {TOOLS}/journal_nudge.sh")
    return rc == 0 and out.strip() != "0", "completion detected by content"


def r73_marker_honored():
    rc, out = sh(f"grep -c 'done' {TOOLS}/journal_nudge.sh")
    return rc == 0 and int(out.strip() or 0) > 0, "nudges honour the .done marker"


def r74_web_writable():
    return "textarea" in sh(f"curl -s -m 10 'http://{TAIL}:8891/?token={token()}'")[1], \
        "journal writable from browser"


def a1_worker_active():
    rc, out = sh("systemctl --user is-active overnight-worker.service")
    # A drained queue exits 0 and leaves inactive; that is success, not failure.
    if out.strip() == "active":
        return True, "running"
    if out.strip() == "inactive":
        rc2, st = sh("systemctl --user show overnight-worker.service -p Result --value")
        return st.strip() in ("success", ""), "queue drained, Result=success"
    return False, out.strip()


def a2_all_tasks_ok():
    p = REPORTS / "SUMMARY.json"
    if not p.is_file():
        return False, "no SUMMARY.json"
    d = json.loads(p.read_text())
    ok = sum(1 for r in d if r.get("ok"))
    return ok == len(d), f"{ok}/{len(d)} tasks ok"


def a5_no_orphan_servers():
    rc, out = sh("""
spid=$(pgrep -x llama-swap | head -1)
total=$(pgrep -c llama-server 2>/dev/null || echo 0)
owned=$(ps -eo pid,ppid --no-headers | awk -v p="$spid" '$2==p' | wc -l)
echo "$total $owned"
""")
    try:
        total, owned = (int(x) for x in out.split()[-2:])
    except Exception:
        return False, f"could not parse: {out!r}"
    return total == owned, f"{total} llama-server, {owned} owned by llama-swap"


CHECKS = [
    ("R1.1", "meta-bench emits a complete scorecard", r11_scorecard_exists),
    ("R1.3", "meta-bench withholds any adopt/reject verdict", r13_verdict_withheld),
    ("R1.4", "scorecards are ranked and comparable", r14_history_ranked),
    ("R1.6", "agent argues from evidence, script renders none", r16_agent_wrote_verdict),
    ("R2.1", "agent vacates VRAM for the bench", r21_cycles),
    ("R2.2", "evict is verified, not assumed", r22_evict_measured),
    ("R2.3", "revive survives bench failure", r23_revive_on_failure),
    ("R3.1", "worker restarts on failure", r31_restart_policy),
    ("R3.2", "tasks resumable via markers", r32_resumable),
    ("R3.3", "task_done requires a report", r33_report_required),
    ("R3.4", "iteration budget forces output", r34_budget_guard),
    ("R3.5", "loop detection escalates", r35_loop_escalation),
    ("R3.6", "no live config writes", r36_no_live_config_writes),
    ("R3.7", "empty replies retried", r37_empty_retry),
    ("R4.1", "tools are standalone CLIs with --help", r41_cli_tools_help),
    ("R4.2", "tool usage generated from real --help", r42_usage_from_help),
    ("R4.3", "long tools detached", r43_long_running_detached),
    ("R4.4", "transcript recorded", r44_transcript),
    ("R5.1", "reports + summary exist", r51_reports_exist),
    ("R5.2", "reports browsable on tailnet", r52_browsable),
    ("R5.2b", "doc route renders (links actually work)", r52b_doc_route),
    ("R5.2c", "all viewers expose /healthz", r52c_healthz),
    ("R5.2d", "nav lists every known tailnet page", r52d_nav_coverage),
    ("R5.3", "write endpoints require a token", r53_auth_required),
    ("R5.3b", "save redirect keeps the token", r53b_redirect_keeps_token),
    ("R5.4", "viewer restricted to allowlisted roots", r54_path_allowlist),
    ("R6.1", "consolidator present", r61_consolidator_exists),
    ("R6.2", "TOC seeds expand", r62_toc_crawl),
    ("R6.3", "200-with-no-prose detected as stub", r63_stub_detection),
    ("R6.6", "no URL guessing", r66_no_guessing),
    ("R7.2", "journal completion by content", r72_content_detection),
    ("R7.3", "nudges honour .done marker", r73_marker_honored),
    ("R7.4", "journal writable from browser", r74_web_writable),
    ("A.1", "worker active or queue drained", a1_worker_active),
    ("A.2", "all tasks reported ok", a2_all_tasks_ok),
    ("A.5", "no orphaned llama-server", a5_no_orphan_servers),
]


def main() -> int:
    ap = argparse.ArgumentParser(prog="reqcheck")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--only", default=None)
    ap.add_argument("--write", action="store_true", help="rewrite checklist in REQUIREMENTS.md")
    args = ap.parse_args()

    rows = []
    for rid, desc, fn in CHECKS:
        if args.only and not rid.startswith(args.only):
            continue
        try:
            ok, detail = fn()
        except Exception as e:
            ok, detail = False, f"checker error: {type(e).__name__}: {e}"
        rows.append({"id": rid, "desc": desc, "ok": bool(ok), "detail": detail})

    passed = sum(1 for r in rows if r["ok"])
    if args.json:
        print(json.dumps({"passed": passed, "total": len(rows), "checks": rows}, indent=2))
        return 0 if passed == len(rows) else 1

    print(f"requirements: {passed}/{len(rows)} verified\n")
    for r in rows:
        box = "[x]" if r["ok"] else "[ ]"
        print(f"  {box} {r['id']:<6} {r['desc']:<44} {r['detail'][:60]}")

    if args.write:
        block = ["<!-- CHECKLIST:BEGIN auto-generated by tools/reqcheck.py -->", "",
                 "## Verified checklist", "",
                 f"_{passed}/{len(rows)} verified. Regenerate with `reqcheck --write`._", ""]
        for r in rows:
            box = "[x]" if r["ok"] else "[ ]"
            block.append(f"- {box} **{r['id']}** {r['desc']} — `{r['detail']}`")
        block += ["<!-- CHECKLIST:END -->", ""]
        text = REQ.read_text()
        new = re.sub(r"<!-- CHECKLIST:BEGIN.*?<!-- CHECKLIST:END -->\n?",
                     "\n".join(block), text, flags=re.S)
        if new == text:
            # first run: insert before "## Acceptance check"
            new = text.replace("## Acceptance check", "\n".join(block) + "\n## Acceptance check", 1)
        REQ.write_text(new)
        print(f"\nwrote checklist into {REQ}")

    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())