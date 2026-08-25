"""audit_v2.py — read-only audit of a ShareGPT tool-call training JSONL against
trainer expectations. Usage: python audit_v2.py [path] (default: the v2 file).
Verifies: role set, FC JSON validity, target-call/schema consistency, call-
before-human, empty observations, truncation markers, MAX_CHARS violations,
<tools> JSON parseability, duplicate conversation blocks, char/token lengths.
PITFALL baked in: the FC preamble contains a literal "<tools> </tools>" mention
with no content — always take the LONGEST <tools> block match."""
import json, hashlib, re, sys
from collections import Counter

PATH = sys.argv[1] if len(sys.argv) > 1 else r"C:/AI/unsloth-dataset/train_v2.jsonl"
VALID_ROLES = {"system", "human", "gpt", "function_call", "observation"}

rows = []
with open(PATH, encoding="utf-8") as f:
    for i, line in enumerate(f, 1):
        if not line.strip():
            continue
        try:
            rows.append((i, json.loads(line)))
        except json.JSONDecodeError as e:
            print(f"FATAL row {i}: JSON parse error: {e}")
            sys.exit(1)

print(f"rows: {len(rows)}")
N = len(rows)

role_counts = Counter()
fc_json_bad = []          # function_call values that don't parse / lack name
call_not_in_schema = []   # call name missing from row's <tools> schema
call_before_human = []    # function_call with no prior human turn
empty_obs = []
trunc_markers = 0
max_chars_viol = []
len_chars = []
dups = {}
last_turn_not_fc = []
no_preamble = []
no_tools_tag = []
schema_names_missing = []  # row's <tools> JSON does not parse

tool_freq = Counter()
n_tools_in_schema = []

for row_no, r in rows:
    convs = r.get("conversations")
    if not isinstance(convs, list) or not convs:
        print(f"FATAL row {row_no}: no conversations list")
        sys.exit(1)

    sys_msg = convs[0].get("value", "") if convs[0].get("from") == "system" else ""
    if "function calling AI model" not in sys_msg:
        no_preamble.append(row_no)
    if "<tools>" not in sys_msg or "</tools>" not in sys_msg:
        no_tools_tag.append(row_no)

    # schema names from <tools> block (take LONGEST match — preamble also
    # contains a literal "<tools> </tools>" mention with no content)
    ms = re.findall(r"<tools>\s*(.*?)\s*</tools>", sys_msg, re.S)
    blk = max(ms, key=len) if ms else None
    schema_names = set()
    if blk:
        try:
            tools_json = json.loads(blk)
            for t in tools_json:
                fn = t.get("function", {})
                schema_names.add(fn.get("name", ""))
        except json.JSONDecodeError:
            schema_names_missing.append(row_no)
    else:
        schema_names_missing.append(row_no)
    n_tools_in_schema.append(len(schema_names))

    saw_human = False
    text_len = sum(len(c.get("value", "")) for c in convs)
    len_chars.append(text_len)
    if text_len > 13500:
        max_chars_viol.append(row_no)

    for c in convs:
        role, value = c.get("from"), c.get("value", "")
        role_counts[role] += 1
        if role not in VALID_ROLES:
            print(f"WARN row {row_no}: unknown role {role!r}")
        if role == "human":
            saw_human = True
        if "truncated" in value:
            trunc_markers += 1
        if role == "function_call":
            if not saw_human:
                call_before_human.append(row_no)
            try:
                call = json.loads(value) if isinstance(value, str) else value
            except json.JSONDecodeError:
                fc_json_bad.append(row_no)
                continue
            name = call.get("name") if isinstance(call, dict) else None
            args = call.get("arguments") if isinstance(call, dict) else None
            if not isinstance(name, str) or args is None:
                fc_json_bad.append(row_no)
                continue
            tool_freq[name] += 1
            if name not in schema_names:
                call_not_in_schema.append((row_no, name))
        if role == "observation" and not str(value).strip():
            empty_obs.append(row_no)

    if convs[-1].get("from") != "function_call":
        last_turn_not_fc.append(row_no)

    h = hashlib.md5(json.dumps(convs, sort_keys=True).encode()).hexdigest()
    dups.setdefault(h, []).append(row_no)

print(f"role counts: {dict(role_counts)}")
print(f"distinct tool names in calls: {len(tool_freq)}")
print(f"tool freq top15: {tool_freq.most_common(15)}")
print(f"tools per row schema: min {min(n_tools_in_schema)} max {max(n_tools_in_schema)} mean {sum(n_tools_in_schema)/N:.1f}")
fc_total = sum(1 for r in rows for c in r[1]['conversations'] if c.get('from') == 'function_call')
print(f"FC calls total: {fc_total}")
print("-- flags --")
print(f"function_call bad JSON/missing name/args: {len(fc_json_bad)} {fc_json_bad[:10]}")
print(f"call name NOT in row schema: {len(call_not_in_schema)} {call_not_in_schema[:10]}")
print(f"call before first human: {len(call_before_human)} {call_before_human[:10]}")
print(f"empty observation: {len(empty_obs)} {empty_obs[:10]}")
print(f"rows with '<key:truncated>': {trunc_markers}")
print(f"rows over MAX_CHARS 13500: {len(max_chars_viol)} {max_chars_viol[:10]}")
print(f"rows ending NOT in function_call: {len(last_turn_not_fc)} {last_turn_not_fc[:10]}")
print(f"rows missing FC preamble: {len(no_preamble)} {no_preamble[:10]}")
print(f"rows missing <tools> tag: {len(no_tools_tag)} {no_tools_tag[:10]}")
print(f"rows with unparseable <tools> JSON: {len(schema_names_missing)} {schema_names_missing[:10]}")
print(f"duplicate conversation blocks: {sum(len(v)-1 for v in dups.values() if len(v) > 1)}")
chars = sorted(len_chars)
print(f"chars: p50 {chars[N//2]} p90 {chars[int(N*.9)]} p95 {chars[int(N*.95)]} max {chars[-1]}")
print(f"est tokens (chars/3.5): p90 {chars[int(N*.9)]/3.5:.0f} p95 {chars[int(N*.95)]/3.5:.0f} max {chars[-1]/3.5:.0f}")
