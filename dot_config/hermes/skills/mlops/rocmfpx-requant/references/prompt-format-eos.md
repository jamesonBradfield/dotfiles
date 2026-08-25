# First-token-EOS garbage rows: prompt format vs broken file vs zombie (2026-08-07)

Session 007 investigation. ~2h wasted on the wrong theory — the skill's own old advice ("warmup dies at 1 token = broken file") was WRONG. This is the corrected ladder.

## Symptom

Bench rows like `tps=1000000.0, prefill_tps=1600, pred_tok=1` — a response with REAL prefill (`tokens_evaluated`>0) but `predicted_n=1, predicted_ms=0.001, content=""`. The model sampled EOS as its FIRST token.

## The three causes, in probability order

1. **PROMPT FORMAT (the 2026-08-07 culprit).** Chat-tuned instruct models given raw continuation text (`chat_format` unset -> Content-only) EOS immediately. LFM2.5-1.2B-Instruct did this on "Write a detailed technical explanation..."; the agentic-trained 2.6B/8B/Opus/Fabliq tolerated the same prompt. Family members can differ! Only the instruct member produced garbage rows — which looked exactly like "broken quants on one model."
2. **Broken quant file.** Real, but rare — and in this session the files were NEVER broken.
3. **Stolen request.** A zombie llama-server on the same port (SO_REUSEADDR) answering some connections. Real orphans existed (PID 12100 survived Stop-Process pre-DDU) but were NOT the cause of the garbage rows.

## The definitive diagnostic sequence (do this BEFORE re-quantizing)

1. Run ONE server on 9086; verify sole ownership:
   `Get-NetTCPConnection -LocalPort 9086 -State Listen` -> exactly one PID.
2. Send the EXACT bench payload (raw prompt) -> note signature.
3. Re-send with the prompt chat-wrapped:
   `<|im_start|>user\n<PROMPT><|im_end|>\n<|im_start|>assistant\n`
4. Interpretation:
   - Raw=EOS-first, wrapped=256 tokens -> PROMPT FORMAT. Fix the harness (wrap for ALL models), no re-quantize, files fine.
   - Both EOS-first on a verified-sole server -> broken file -> re-quantize from known-good BF16 (check quant mtimes first: files unchanged since the last good run = not a re-quantize accident).
   - Raw EOS-first but the combo server log shows warmup-generates-then-no-measure-task -> zombie stole it -> port check + hard kill.

Evidence from the session: same BF16 file, raw payload -> `predicted_n=1, content_len=0, tps=1e6` (prefill real 1345-1690); chat-wrapped -> `predicted_n=256, content_len=1221, tps=125.3`. The 1.2B Q3/FP4F/FP4C/Q6 "broken quants" were fine all along.

## Notes

- The WARMUP prompt ("Warmup request for kernel JIT and GPU clock ramp.") is ALSO raw text — a chat-tuned model EOS's on it too. Warmup-dies-at-1-token does NOT prove a broken file.
- Imatrix has nothing to do with this failure class (calibration != decode correctness).
- The 8B/Fabliq Q6 "stopped at exactly 30 tokens" rows were the same prompt-format artifact (short raw-prompt answer), re-measured fine after chat-wrapping.
- Harness state after the fix: `bench-lfm25.sh` builds chat-wrapped payloads once at start (bench-payload.json n_predict 256, bench-burn-payload.json n_predict 1024); killservers() polls port free + taskkill /F /T /PID the owner. Run 4 (raw prompt, 2.6B/8B/Opus/Fabliq valid) preserved in `C:/AI/bench-lfm25-run4.csv`; run 5 (chat-wrapped, all 25 combos) is authoritative.
