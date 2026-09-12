#!/bin/bash
# Make `gitea.loc` resolve from EVERY tailnet machine.
#
# Run: sudo bash ~/benchmarks/gitea-loc-dns-fix.sh
#
# This is the theseus-cachy half. The other three pieces are not scriptable from here:
#
#   1. TALOS (the OptiPlex, 192.168.1.7 / 100.92.124.37) - it runs dnsmasq (pi-hole v2.93) and owns
#      the gitea.loc record. The record currently answers 192.168.1.7, which is LAN-only, so the
#      NAME breaks the moment a machine is off-LAN. Point it at the TAILNET address instead:
#        * Pi-hole web UI -> Local DNS -> DNS Records, or
#        * /etc/pihole/custom.list  (line format: `100.92.124.37 gitea.loc`), or
#        * /etc/dnsmasq.d/*.conf    (`address=/gitea.loc/100.92.124.37`)
#      then: `pihole restartdns` (or `systemctl restart dnsmasq` / `pihole-FTL`).
#      Verify from any machine: `dig +short @100.92.124.37 gitea.loc` should print 100.92.124.37.
#
#   2. TAILNET ADMIN CONSOLE (https://console.tailscale.com/admin/dns) - split DNS, so every device
#      asks talos about .loc instead of the public roots:
#        Nameservers -> Add nameserver -> Custom -> 100.92.124.37
#        tick "Restrict to domain" and enter: loc
#      Devices must have "Use Tailscale DNS settings" on (accept-dns) for this to apply.
#
#   3. THESEUS-JR - nothing to install: Tailscale's Windows DNS integration picks up split DNS
#      automatically once piece 2 is set. Check with: Resolve-DnsName gitea.loc
#
# This script does piece 4: fix THIS box's systemd-resolved/NetworkManager wiring and turn
# Tailscale DNS on, per https://tailscale.com/s/resolved-nm

set -uo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "Run me with sudo: sudo bash $0" >&2
    exit 1
fi

echo "=== before ==="
echo "  /etc/resolv.conf  : $(readlink -f /etc/resolv.conf)$([ -L /etc/resolv.conf ] && echo ' (symlink)' || echo ' (REGULAR FILE - wrong)')"
echo "  accept-dns        : $(tailscale debug prefs 2>/dev/null | grep -o '"CorpDNS":[a-z]*' || echo '?')"
printf "  gitea.loc resolves: "; getent hosts gitea.loc >/dev/null 2>&1 && getent hosts gitea.loc | head -1 || echo "no"

echo
echo "=== 1. resolv.conf -> systemd-resolved stub (the NM/resolved fix) ==="
if [ -L /etc/resolv.conf ] && [ "$(readlink /etc/resolv.conf)" = "/run/systemd/resolve/stub-resolv.conf" ]; then
    echo "  already correct, skipping"
else
    cp -a /etc/resolv.conf "/etc/resolv.conf.pre-dnsfix.$(date +%Y%m%d-%H%M%S)"
    ln -sf /run/systemd/resolve/stub-resolv.conf /etc/resolv.conf
    echo "  symlinked (backup kept: /etc/resolv.conf.pre-dnsfix.*)"
fi

echo
echo "=== 2. restart the DNS stack ==="
systemctl restart systemd-resolved
systemctl restart NetworkManager
systemctl restart tailscaled
sleep 5

echo
echo "=== 3. let Tailscale serve DNS (MagicDNS + split DNS) ==="
tailscale set --accept-dns=true
sleep 3
timeout 20 tailscale dns status 2>&1 | grep -iE 'Tailscale DNS|MagicDNS' | sed 's/^/  /'

echo
echo "=== after ==="
echo "  /etc/resolv.conf  : $(readlink -f /etc/resolv.conf)$([ -L /etc/resolv.conf ] && echo ' (symlink)' || echo ' (REGULAR FILE)')"
printf "  tailnet name      : "; getent hosts talos.tail48cc99.ts.net | head -1 || echo "still not resolving"
printf "  gitea.loc         : "; getent hosts gitea.loc | head -1 || echo "still not resolving"
printf "  resolves to the tailnet addr? "; getent hosts gitea.loc | grep -q '^100\.' && echo "YES (works off-LAN)" || echo "no - still LAN-only, fix piece 1 on talos"
printf "  http reachability : "; curl -s -o /dev/null -w 'HTTP %{http_code}\n' --max-time 8 http://gitea.loc/ 2>&1

cat <<'NOTES'

=== if it still does not resolve ===
Pieces 1-2 (talos record + admin-console split DNS) must exist first; this script only fixes the
client side. A same-machine stopgap, revertable and sudo-only, is a hosts entry:

    echo '100.92.124.37  gitea.loc' | sudo tee -a /etc/hosts

It works instantly but only on that machine, and it pins the name to an IP - prefer the DNS fix.

=== reverting ===
    sudo rm -f /etc/resolv.conf && sudo cp -a /etc/resolv.conf.pre-dnsfix.* /etc/resolv.conf
    sudo tailscale set --accept-dns=false
NOTES
