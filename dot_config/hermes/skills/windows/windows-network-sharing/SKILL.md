---
name: windows-network-sharing
description: Use when a second NIC in a Windows PC serves another device.
---

# Windows Network Sharing (second-NIC setups)

Share a Windows PC's internet/LAN with another device (Steam Deck dock, console, second PC) through an add-in NIC. Covers the three wiring options and the scripted ICS path.

## When to use
- User asks for "ethernet passthrough" / "internet sharing" / "direct link" to a device via a NIC in the PC.
- A second network adapter exists (or was just installed) and the user wants to cable a device directly to the PC.

## Decide the wiring first — 3 options, tradeoffs spelled out
Ask which one (clarify tool, single question, up to 4 choices — user preference) BEFORE touching config:

1. Direct static link — static IPs on both ends of the cable (e.g. PC 192.168.2.1/24, client .2/24). Zero NAT, lowest latency, best for streaming (Moonlight/Steam Remote Play). Client keeps Wi-Fi for internet; two networks to manage; streaming apps may pick the wrong route unless pinned.
2. Internet Connection Sharing (ICS) — PC NATs its uplink out the private NIC. Client gets internet + a direct host path in one cable. Host must be on; Windows forces 192.168.137.x; client sees ONLY the host + internet (not the rest of the LAN).
3. Bridge — join both NICs; client gets a normal LAN address like a switch port. No NAT, LAN-visible, but Windows bridging is the least reliable option.

## Identify adapters (before deciding or plugging)
```powershell
Get-NetAdapter | Sort-Object ifIndex | Format-Table ifIndex,Name,InterfaceDescription,Status,LinkSpeed
Get-NetIPAddress -AddressFamily IPv4 | ? {$_.IPAddress -ne '127.0.0.1'} | ft InterfaceAlias,IPAddress,PrefixLength
```
- The adapter holding the LAN IP (192.168.1.x) is the router uplink → the PUBLIC side.
- Plug the client in, re-run: the adapter that flips to Up is the PRIVATE side.
- Distinguish card vs onboard via PCI location:
```powershell
Get-PnpDevice -Class Net | ? {$_.FriendlyName -like '*Realtek*'} | % { "{0} => {1}" -f $_.FriendlyName, ($_ | Get-PnpDeviceProperty DEVPKEY_Device_LocationInfo).Data }
```
- Check the LinkSpeed column: 100 Mbps (not 1000) on a gigabit pair = third-party USB hub with a 10/100 chip, or a bad cable. Report the cap (~94 Mbit/s) rather than debugging it.

## Enable ICS (scripted, no GUI)
ICS needs elevation. From a non-elevated shell (typical for an agent terminal):
1. Check elevation: `([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)` → False = need UAC.
2. Write `scripts/enable-ics.ps1` (in this skill) — HNetCfg COM: DisableSharing on both, EnableSharing(0) on public, EnableSharing(1) on private.
3. Launch elevated and WAIT:
```
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','C:\path\enable-ics.ps1' -Wait"
```
4. TELL THE USER a UAC prompt is coming and to click Yes. "The operation was canceled by the user" = they declined or missed it — just retry.
5. The elevated process's stdout does NOT come back to the caller — the script writes a log file; read it after the run.

## Verify
```powershell
Get-NetIPAddress -InterfaceAlias '<private NIC>' -AddressFamily IPv4   # expect 192.168.137.1/24
arp -a | Select-String "192.168.137"                                    # client DHCP lease appears
ping -n 3 192.168.137.<client>                                          # round-trip
Get-Service SharedAccess                                                # must be Running
```
Client (e.g. Steam Deck) should show 192.168.137.x + working internet in its network settings.

## Pitfalls
- EnableSharing throws if sharing is already enabled anywhere → DisableSharing both connections first, wrapped in try/catch.
- EnableSharing arg semantics: 0 = public/internet side, 1 = private side (private gets 192.168.137.1 + DHCP allocator + NAT).
- ICS NAT: client cannot reach other LAN devices (192.168.1.x) — expected; offer Bridge instead if LAN visibility is needed later.
- Adapter names ("Ethernet 2") can change after OS reinstalls — match by InterfaceDescription or PCI bus if a name match fails.
- A 169.254 APIPA on the private NIC before ICS is normal; it disappears when ICS assigns 192.168.137.1.
- ICS survives reboots; no re-run needed unless sharing is disabled.

## Support files
- scripts/enable-ics.ps1 — known-good ICS enabler (params: -PublicName / -PrivateName / -Log)
- references/steam-deck-ics-setup.md — worked example: Steam Deck via PCIe card on the B550M rig
