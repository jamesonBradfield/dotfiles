Docs/guides/READMEs in ASD-STE100 style (asd-ste100 skill); older docs predate.
§
C: drive tight (~23GB free) — keep HF cache/temp off C:, models to F:/models. Background downloads: throttle; HF CDN single-conn ceiling ~21-24 MB/s, parallel beyond. User adjusts rate freely.
§
Prefers clarify questions (single, up to 4 choices) over prose dumps.
§
Prefers the SIMPLEST solution that works. Frustrated by overengineering (void-extension algorithm via shared-face detection when pure CSG draw order sufficed). When multiple approaches exist, choose the one with fewer moving parts — draw order over geometry math, container layout over manual positioning. Ask before adding complexity.
§
ROCmFPX requants = SPEED play (faster RDNA3 kernels), not size; lead with throughput, never "only X% smaller."
§
Wants the tradeoff spelled out (cost/benefit of each option) before committing to a choice.
§
Overnight runs: status on request, leave alone; early timeline projection once step data exists; hand PC back after launch.
§
On blocking issue: stop, explain in 1-2 lines, hand back the turn.
§
HF publishes must include the reproduction .py scripts on the repo — user corrected v1 publish lacking them.
§
User's technical stack hypotheses are usually correct (1M-context overflow into MAX_SEQ was real); treat as strong leads and verify with data immediately.