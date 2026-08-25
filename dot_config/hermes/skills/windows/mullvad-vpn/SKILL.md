---
name: mullvad-vpn
description: "Use when diagnosing Mullvad VPN or torrent issues."
---

# Mullvad VPN (this rig)

Mullvad runs as a service + tray app on this PC and is usually ON. The
`mullvad` CLI works from any shell (git-bash included).

## Rig facts

- User is in Utah (Tooele / SLC area) — `us-slc-wg-3xx` relays are the
  CLOSEST. A US relay in `mullvad status` is correct, not a misconfig.
- Mullvad has NO port forwarding since May 2023. While the tunnel is up, ALL
  inbound peer connections are impossible -> torrents run outbound-only
  (DHT/PEX + outbound TCP). Structural, not a config bug.
- Stremio IS a BitTorrent client: it seeds by default (Settings -> Streaming
  -> Upload ratio; set 0 to stop seeding). Its cache is a sliding buffer, not
  a whole-file pre-cache.

## Commands (exact spellings)

- `mullvad status` — relay, Features list, visible location/IP.
- `mullvad connect` / `mullvad disconnect`
- `mullvad relay set location auto` (or a city code)
- `mullvad tunnel set quantum-resistant off|on` — the flag is
  `quantum-resistant` (hyphenated), NOT `quantum-resistance`. Wrong spelling
  is rejected: "unrecognized subcommand 'quantum-resistance', tip: a similar
  subcommand exists: 'quantum-resistant'".
- Quantum Resistance is NOT toggleable from the desktop UI on this setup —
  use the CLI.
- After any `mullvad tunnel set` (or daemon hiccup), re-check `mullvad
  status`; if Disconnected, run `mullvad connect`. The Features line reflects
  active options — "Quantum Resistance" present = on, absent = off. Verified
  2026-08-20: after disabling, Features showed only "LAN Sharing".
- A MIS-TYPED `mullvad tunnel set ...` can DROP the tunnel (observed
  2026-08-20: status went Disconnected after a rejected subcommand) —
  always re-check `mullvad status` + `mullvad connect` after any failed
  set command, not just successful ones.
- `mullvad tunnel get` — full config dump (MTU, quantum resistance, DAITA,
  allowed IPs, IPv6). MTU unset = 1420 default (correct); only touch with
  `mullvad tunnel set mtu` if something is actually wrong.

## Diagnosing "stuck loading" (Stremio/torrents) while browsing works

A stream that spins forever while web browsing works is NOT a block — the
tunnel is up and DNS resolves. Check in this order:

1. Shared-link rule first: if the Steam Deck (second NIC, 100 Mbps hub) has
   torrents active, ALL large downloads on this PC stall (memory note) —
   including Stremio pieces. Check Deck torrents before anything else.
2. Addon outage: Torrentio (and friends) have had repeated DDoS/outage waves
   — if even the stream LIST is stuck, it's the addon, not the network.
3. Prove the tunnel moves traffic (2026-08-20 measured): `curl -s -m 8
   https://api.ipify.org` — if it returns the Mullvad egress IP (23.x for
   SLC relays), the tunnel is UP and carries traffic; the problem is
   protocol/app-specific, NOT a block. Then curl the app's own endpoint
   through the tunnel (`curl -s -m 12 -o /dev/null -w "%{http_code}" \
   https://torrentio.strem.fun/...`) — a fast HTTP response (0.65s
   measured) = addon + DNS + TLS all fine through the tunnel.
4. Dump the tunnel config before touching anything: `mullvad tunnel get` —
   MTU (unset = 1420 default, correct), quantum resistance, DAITA, IPv6.
5. Structural ceiling: with no port forwarding, thin/niche swarms can stall
   outbound-only. Fallbacks: pick a stream with more seeders, or watch that
   title without the VPN.

### VERDICT (2026-08-20, user-confirmed): QR was NOT the culprit

QR off + reconnect + retest = still "frozen". Config was textbook-clean
(MTU unset/1420, QR off, DAITA off, IPv6 off). The mechanism is
**uTP-over-WireGuard starvation**: libtorrent-family clients (Stremio)
prefer uTP, and uTP's congestion control collapses inside the tunnel —
HTTP apps work fine while torrent piece flow goes to ~0. Empirical
signature: *"loads but stuttery with VPN off, never loads with VPN on."*

### Working fixes (2026-08-20, in order of simplicity)

- **Per-title VPN off**: works immediately, zero config. Do NOT keep
  hunting VPN settings — the config was already clean.
- **qBittorrent TCP-only over the VPN**: Options -> BitTorrent -> uncheck
  "Enable uTP" — TCP flows ride the tunnel fine; the ONLY smooth +
  VPN-protected path. Download first, then play the local file (Stremio
  plays local files).
- **OpenVPN**: this CLI build is WireGuard-only — `mullvad tunnel set` has
  NO `protocol` subcommand (verify with `mullvad tunnel set --help`; don't
  guess subcommand names). If the desktop app still offers a
  tunnel-protocol picker, that is the only OpenVPN lever — untested here.
- **Streaming-diagnosis pitfall: check the PLAYER's playback speed before
  blaming the network.** Stremio at 2x consumes data twice as fast and
  stutters on any borderline swarm — the 2026-08-20 "stuttery with VPN
  off" mystery was exactly this (speed had been bumped to 2x). Fix: player
  speed control back to `1x` (`<<`/`>>`/`1x` button; keyboard shortcuts can
  brush it by accident).

## Coexistence with GPU training runs

- Watching streams during a training run is SAFE: video decode runs on the
  GPU's dedicated VCN engine (separate silicon from the compute cores ROCm
  uses), and training is local compute with zero network dependence — VPN or
  torrent traffic cannot slow it.
- The ONLY collision is VRAM headroom (~1 GB free of 12.9 GB during QLoRA on
  the 7700 XT): choppy/artifacted playback = VRAM pressure — pause the
  stream, it clears. (Heavy games are a different risk class: driver TDR —
  see fine-tuning-datasets Pitfalls.)
