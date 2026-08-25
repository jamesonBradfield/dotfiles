# Bandwidth Contention: CDN Throttle vs LAN/ICS Link Saturation

Session 2026-08-19, downloading `empero-ai/Qwen3.8-9B` (19.31 GB single `model.safetensors`).
This rig's internet is shared with a Steam Deck docked via the 2nd Realtek NIC (Ethernet 2, ICS,
100 Mbps hub link). The Deck torrenting saturates the shared link.

## The two failure modes side by side

| Symptom | CDN per-connection throttle | CDN per-IP edge slow | LAN/ICS saturation (Deck torrent) |
|---|---|---|---|
| Which hosts affected | One CDN edge only | One CDN edge only | ALL large transfers, ANY host |
| Small HTTP (API, pages) | Fine | Fine | Fine (ping 12 ms, API 200 in 0.18 s) |
| Rate-limited transfer (`--limit-rate 1M`) | Works (slow) | Works (slow) | Stalls at 0 B/s — NOT a TCP-window issue |
| Rotation (kill + relaunch) | Restores burst (proven fix) | Sometimes helps briefly | Dead — 3 consecutive rotations all 0 B/s |
| File integrity | Untouched | Untouched | Untouched |
| Recovers when | New connection | Off-peak | Instantly when the torrent pauses |
| Fix | `--max-time` rotation / `hf_hub_download` | Wait or rotate | Pause/throttle the torrent; leave one downloader running to grab dips |

## Diagnostic ladder (in order, ~3 min total)

1. **Ping + small HTTP first** (rules out total outage):
   `ping -n 3 8.8.8.8` → 11-13 ms. `curl -o /dev/null -w "%{http_code} %{time_total}" https://huggingface.co/api/models/<repo>` → 200 in 0.18 s. `https://example.com` → 200 in 0.17 s.
2. **Large transfer from 2-3 DIFFERENT CDNs** (rules out single-edge throttle):
   github releases zip, `registry.npmjs.org/...tgz`, `files.pythonhosted.org`, `speed.cloudflare.com/__down?bytes=50000000` — all 0 B in 30-40 s while returning HTTP 200/206.
3. **Rate-limited transfer** (TCP-window discriminator):
   `curl --limit-rate 1M` on the cloudflare endpoint → also 0 B/s. A TCP autotuning/offload bug would move bytes slowly here; a stall means the LINK is starved, not the stack.
4. **Routing check before blaming VPN/tunnel** (Tailscale was running, adapter Up):
   `Get-NetRoute -DestinationPrefix '0.0.0.0/0'` → NextHop 192.168.1.1 via Ethernet (metric 0) — Tailscale NOT the default route. Tunnel Up ≠ traffic through it. Check the route, don't kill the tunnel.
5. **Ask the user / check LAN devices** — the fastest step, do it EARLY if this rig (shared ICS with Deck) is the context. The user's answer here: "we are sharing the connection with my steam deck which is torrenting rn."
6. **Do NOT `ipconfig /release` unilaterally.** An interrupted release can leave the box IP-less (observed: release printed subnet mask + empty gateway; the renew had to complete to restore 192.168.1.17). Prefer `Get-NetIPAddress` checks; if you must renew, always pair release with an immediate renew in the same command.

## Behavior once the cause is known

- Download resumed mid-saturation: 11.2-11.5 MiB/s bursts when the torrent dipped, then collapsed to 0.5-0 MiB/s when it ramped back up.
- Fresh rotation during full saturation: 0 B/s. Hammering is pointless — each rotation costs ~15 s overhead and stresses the edge for zero gain.
- Policy: leave ONE `hf_hub_download` process running (its internal retries + resume handle stalls; it claims bandwidth whenever contention drops), arm `notify_on_complete`, and give the user the single-line tradeoff: pausing the torrent ~15 min finishes at full speed (26-52 MiB/s bursts were normal pre-torrent); otherwise ETA is unknown.
- The downloader and .incomplete survive all rotations; every relaunch resumes from the recorded offset — no data is lost by stopping early.

## Stale-notification noise

Old background-process kill notifications (`download_repo.sh`, rotate scripts from earlier eras) deliver late, with exit codes that look alarming. Always match the notification's session_id/pid against the ACTIVE downloader before reacting; a stale `process.kill` notice is not a failure of the current run.
