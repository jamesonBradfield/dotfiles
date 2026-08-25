# Worked example: Steam Deck via PCIe NIC (B550M rig)

Machine: ASRock B550M Pro4, Windows. Two Realtek GbE NICs:
- "Ethernet" — onboard (PCI bus 5, dev 0, fn 0), router uplink 192.168.1.17 → PUBLIC side
- "Ethernet 2" — "Realtek PCIe GbE Family Controller #2" (PCI bus 4, dev 0, fn 0), add-in card, wired to Steam Deck dock → PRIVATE side

Ask-first decision: presented direct link / ICS / bridge as clarify choices with tradeoffs; user picked ICS (internet through the PC in one cable).

Flow that worked:
1. User plugged the Deck; "Ethernet 2" flipped Up at 100 Mbps (Deck dock = third-party USB hub with a 10/100 chip → ~94 Mbit/s cap; official dock negotiates gigabit).
2. Wrote enable-ics.ps1 (defaults: public "Ethernet", private "Ethernet 2").
3. Elevated launch via Start-Process -Verb RunAs; first attempt failed with "The operation was canceled by the user" (UAC declined by accident) — retried, user clicked Yes.
4. Verified: Ethernet 2 = 192.168.137.1/24 Preferred; SharedAccess Running; `arp -a | Select-String 192.168.137` showed client lease 192.168.137.106 (MAC 6c-6e-07-2c-da-d4 — the dock's USB ethernet chip); ping 192.168.137.106 = 1 ms, 0% loss.

Notes handed to the user:
- ICS NAT: Deck reaches PC (192.168.137.1) + internet only; other 192.168.1.x LAN devices invisible. Bridge if LAN visibility needed later.
- Streaming from Deck: Moonlight/Steam Remote Play host = 192.168.137.1.
- Config survives reboots.
