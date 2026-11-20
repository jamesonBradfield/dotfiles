#!/usr/bin/env python3
"""Render a JSONL prompt pool into the plain-text corpus llama-imatrix expects.

llama-imatrix takes a single text file and tokenizes it with
`common_tokenize(ctx, prompt, add_bos, parse_special)` (tools/imatrix/imatrix.cpp:804).
It has no JSONL reader and no chat-template support in upstream b10705, so a
chat-shaped pool must be rendered to text with the SAME template the serving lane
uses, or the calibration activations are over a distribution nobody serves.

The template is read from the model's own GGUF (`tokenizer.chat_template`), so the
corpus follows the exact template the quants carry -- including the Sharp template's
terseness block and the stock reasoning-effort instructions.

Usage:
  python3 imatrix_corpus.py \
      --pool   /mnt/newvolume/AI/eagle4-diag/data/pool_v2.jsonl \
      --model  /mnt/newvolume/models/sharp-spark/Sharp-Spark-X2.6-4B-Q6_K_XL.gguf \
      --out    /mnt/newvolume/AI/eagle4-diag/data/pool_v2.chat.txt

  # smoke test: render only the first 3 rows and dump them to stdout
  python3 imatrix_corpus.py --pool ... --model ... --out /tmp/x.txt --limit 3 --show

Notes:
  * rows are `{"system", "user", "src", "prompt_tokens"}`; assistant turns are absent,
    so the corpus is prompt-side only (system + user + generation prompt). That is the
    side the tool-choice decision is made from.
  * `--no-generation-prompt` renders the conversation without the trailing
    `<|Bot|><think>` if you want to match a different harness.
  * requires jinja2 (3.1.6 on this box).
"""
import argparse
import json
import struct
import sys

import jinja2
from jinja2.sandbox import ImmutableSandboxedEnvironment


def gguf_read(path, want):
    """Read selected metadata KVs from a GGUF header without loading tensors."""
    f = open(path, "rb")
    magic, version, n_tensors, n_kv = struct.unpack("<IIQQ", f.read(24))
    if magic != 0x46554747:
        raise SystemExit(f"{path}: not a GGUF file (magic={magic:#x})")

    def rd_str():
        (n,) = struct.unpack("<Q", f.read(8))
        return f.read(n).decode("utf-8", "replace")

    def rd_val(t):
        if t in (0, 1):
            return struct.unpack("<b", f.read(1))[0]
        if t in (2, 3):
            return struct.unpack("<h", f.read(2))[0]
        if t in (4, 5):
            return struct.unpack("<i", f.read(4))[0]
        if t == 6:
            return struct.unpack("<f", f.read(4))[0]
        if t == 7:
            return struct.unpack("<?", f.read(1))[0]
        if t == 8:
            return rd_str()
        if t == 9:
            (at,) = struct.unpack("<I", f.read(4))
            (an,) = struct.unpack("<Q", f.read(8))
            return [rd_val(at) for _ in range(an)]
        if t == 10:
            return struct.unpack("<Q", f.read(8))[0]
        if t == 11:
            return struct.unpack("<q", f.read(8))[0]
        if t == 12:
            return struct.unpack("<d", f.read(8))[0]
        raise ValueError(f"unsupported GGUF value type {t}")

    out = {}
    for _ in range(n_kv):
        k = rd_str()
        (vt,) = struct.unpack("<I", f.read(4))
        v = rd_val(vt)
        if k in want:
            out[k] = v
    f.close()
    return out


def make_env(template_str):
    env = ImmutableSandboxedEnvironment(
        trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=False
    )

    def raise_exception(msg):
        raise RuntimeError(msg)

    env.globals["raise_exception"] = raise_exception
    return env.from_string(template_str)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", required=True, help="JSONL with system/user fields")
    ap.add_argument("--model", required=True, help="GGUF to take tokenizer.chat_template from")
    ap.add_argument("--out", required=True, help="output text file for llama-imatrix -f")
    ap.add_argument("--limit", type=int, default=0, help="render only the first N rows (0 = all)")
    ap.add_argument("--show", action="store_true", help="print the first rendered prompt")
    ap.add_argument("--no-generation-prompt", action="store_true",
                    help="omit the trailing assistant prefix")
    ap.add_argument("--enable-thinking", choices=["on", "off"], default="on",
                    help="value passed as enable_thinking to the template (default on)")
    ap.add_argument("--reasoning-effort", default=None, help="pass-through template kwarg")
    ap.add_argument("--src", action="append", default=None,
                    help="only rows whose src field matches (repeatable)")
    args = ap.parse_args()

    kv = gguf_read(args.model, {"tokenizer.chat_template"})
    template_str = kv.get("tokenizer.chat_template")
    if not template_str:
        raise SystemExit(f"{args.model}: no tokenizer.chat_template in metadata")
    tpl = make_env(template_str)

    rows = []
    with open(args.pool) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    if args.src:
        keep = set(args.src)
        rows = [r for r in rows if r.get("src") in keep]
    if args.limit:
        rows = rows[: args.limit]

    kwargs = {"enable_thinking": args.enable_thinking == "on"}
    if args.reasoning_effort:
        kwargs["reasoning_effort"] = args.reasoning_effort

    rendered = []
    est_tokens = 0
    for i, r in enumerate(rows):
        messages = []
        if r.get("system"):
            messages.append({"role": "system", "content": r["system"]})
        messages.append({"role": "user", "content": r["user"]})
        try:
            text = tpl.render(
                messages=messages,
                add_generation_prompt=not args.no_generation_prompt,
                **kwargs,
            )
        except Exception as e:
            raise SystemExit(f"row {i} ({r.get('src')}): template render failed: {e}")
        rendered.append(text)
        est_tokens += r.get("prompt_tokens") or 0

    blob = "".join(rendered)
    with open(args.out, "w") as f:
        f.write(blob)

    print(f"rows_rendered={len(rendered)} chars={len(blob)} prompt_tokens_field_sum={est_tokens}")
    print(f"est_chunks_at_ctx4096={est_tokens // 4096} est_chunks_at_ctx512={est_tokens // 512}")
    print(f"wrote {args.out}")
    if args.show and rendered:
        print("---- first render ----")
        print(rendered[0][:1500])
        print("---- end ----")


if __name__ == "__main__":
    main()
