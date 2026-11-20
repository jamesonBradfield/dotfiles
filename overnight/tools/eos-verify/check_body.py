#!/usr/bin/env python3
"""Verify the body-only quotations (those not carried in the provenance table)."""
import sys
sys.path.insert(0, '.')
from verify import load_text, norm

BODY = [
    ("2508.06471", "multi-source feedback system that synergizes rule-based feedback, human feedback (RLHF), and model-based feedback (RLAIF)"),
    ("2609.28765", "about 1% by the end of every leg"),
    ("2609.28765", "72 to 75% emit no valid answer"),
    ("2602.14798", "several model\u2013problem combinations did not terminate naturally"),
    ("2511.17006", "each tool is assigned a budget of 100"),
    ("2503.04697", "fixed at 0.0003"),
    ("2505.09388", "an empty think block"),
    ("2606.27009", "almost always terminated by a fixed iteration cap"),
]
ok = bad = 0
for aid, q in BODY:
    t = load_text(aid)
    if t is not None and norm(q) in norm(t):
        ok += 1
        print(f"[OK   ] {aid}: {q[:70]}")
    else:
        bad += 1
        print(f"[FAIL ] {aid}: {q[:70]}")
print(f"\nbody quotes: {ok} ok / {bad} fail")
