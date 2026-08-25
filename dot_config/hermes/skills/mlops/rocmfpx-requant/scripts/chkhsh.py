#!/usr/bin/env python3
"""Compute the tokenizer "chkhsh" that llama.cpp's convert_hf_to_gguf.py requires.

The converter's get_vocab_base_pre() matches a sha256 of the tokenizer's encoding
of a fixed probe string against a known-hash table to pick the pre-tokenizer.
New or UPDATED HF tokenizers produce hashes missing from the table -> conversion
fails on the LAST step with a "chkhsh not found" error. This script computes the
hash so you can add the mapping to convert_hf_to_gguf.py (and the _update.py twin).

Usage:
  python chkhsh.py <tokenizer.json> [--pre lfm2]
  python chkhsh.py <tokenizer.json> --converter C:/AI/llama-rocmfpx/convert_hf_to_gguf.py
  python chkhsh.py <tokenizer.json> --probe "custom probe string"
  python chkhsh.py <model-dir> --transformers-dir --pre lfm2

  --pre NAME           also prints the paste-ready mapping line using pre NAME
  --converter PATH     extract the exact probe string from this converter source
                       (default C:/AI/llama-rocmfpx/convert_hf_to_gguf.py); falls
                       back to the embedded probe if extraction fails
  --transformers-dir   use transformers AutoTokenizer on a model DIRECTORY instead
                       of tokenizers lib (identical ids for BPE tokenizers; needs a
                       complete dir - tokenizer.json alone can fail backend init)

Hash = sha256(str(ids)) where ids = tokenizer.encode(chktxt).ids
(tokenizers lib encode includes the BOS post-processor; matches transformers
AutoTokenizer.encode with add_special_tokens=True for BPE tokenizers.)
"""

import argparse
import ast
import hashlib
import re
import sys

# The converter's probe string, byte-exact. Verified against the fork's converter:
# LFM2.5-1.2B -> 1695bc99..., accepted by the converter, 211/211 tokenize parity.
# Only used if extraction from the converter source fails.
EMBEDDED_PROBE = (
    "\n \n\n \n\n\n \t \t\t \t\n  \n   \n    \n     \n\U0001F680 (normal) "
    "\U0001F636\u200d\U0001F32B\ufe0f (multiple emojis concatenated) \u2705 "
    "\U0001F999\U0001F999 3 33 333 3333 33333 333333 3333333 33333333 3.3 3..3 "
    "3...3 កាន់តែពិសេសអាច\U0001F601 ?我想在apple工作1314151天～ "
    "------======= нещо на Български \'\'\'\'\'\'\`\`\`\`\`\`\"\"\"\"\"\""
    "......!!!!!!?????? I\'ve been \'told he\'s there, \'RE you sure? "
    "\'M not sure I\'ll make it, \'D you like some tea? We\'Ve a\'lL"
)


def extract_probe(path):
    """Pull the single-line chktxt literal out of a converter source file."""
    try:
        with open(path, encoding="utf-8") as f:
            src = f.read()
    except OSError as e:
        print(f"[i] cannot read converter {path}: {e}", file=sys.stderr)
        return None
    m = re.search(r"chktxt\s*=\s*(.+?)\s*$", src, re.M)
    if not m:
        return None
    lit = m.group(1).rstrip().rstrip(";").strip()
    try:
        return ast.literal_eval(lit)
    except (ValueError, SyntaxError):
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tokenizer", help="path to tokenizer.json, or a model dir with --transformers-dir")
    ap.add_argument("--pre", help="pre-tokenizer name; prints a paste-ready mapping line")
    ap.add_argument("--converter", default="C:/AI/llama-rocmfpx/convert_hf_to_gguf.py",
                    help="converter source to extract the probe from")
    ap.add_argument("--probe", help="override the probe string")
    ap.add_argument("--transformers-dir", action="store_true",
                    help="use transformers AutoTokenizer on a model directory")
    args = ap.parse_args()

    probe = args.probe
    if probe is None:
        probe = extract_probe(args.converter)
        if probe is None:
            probe = EMBEDDED_PROBE
            print("[i] probe extraction failed; using embedded probe", file=sys.stderr)

    if args.transformers_dir:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(args.tokenizer, trust_remote_code=True)
        ids = tok.encode(probe)  # add_special_tokens=True default -> BOS included
    else:
        import tokenizers
        tok = tokenizers.Tokenizer.from_file(args.tokenizer)
        ids = tok.encode(probe).ids

    h = hashlib.sha256(str(ids).encode()).hexdigest()
    print(f"ids: {len(ids)}")
    print(f"chkhsh: {h}")
    if args.pre:
        print(f'if chkhsh == "{h}":')
        print(f"    # ref: tokenizer {args.tokenizer}")
        print(f'    res = "{args.pre}"')


if __name__ == "__main__":
    main()
