# Reaching a loopback-only web UI from a phone (CoolerControl case)

CoolerControl is the worked example, but the shape recurs for any local daemon that serves its own UI (llama-swap, LightRAG, honcho, dashboards).

## Facts about the CoolerControl daemon

- One port serves both the REST API and the Web UI: default `11987`; the gRPC API takes port+1 (`11988`). Both bind **loopback only** (`127.0.0.1` + `::1`) — nothing on the network can reach the UI until that changes. Bind address/port live in `/etc/coolercontrol/config.toml` `[settings]` (`ipv4_address`, `ipv6_address`, `port`); env overrides are `CC_PORT`, `CC_HOST_IP4`, … (full list: `coolercontrold env`).
- **There is no first-party iOS/Android app.** The Web UI is a PWA (`/manifest.webmanifest`, `display: standalone`, 192/512 + maskable icons, `theme-color`) → Safari → Share → **Add to Home Screen** gives a full-screen app-like launch. Don't go hunting for an app; this is the whole mobile story.
- Auth: single fixed admin user `CCAdmin` (username not changeable), HTTP Basic to establish a session cookie (365-day idle life; all sessions invalidated on password change). A factory-default password exists that must be changed on first use and cannot be reused; `sudo coolercontrold --reset-password` restores it.
- Testing a credential without the UI: `curl -X POST -u CCAdmin:<pw> http://127.0.0.1:11987/login` → **200 = that password is correct, 401 = wrong**. A **GET** on `/login` returns 405 (the docs show a GET; the endpoint is POST). Auth is enforced: `/status` → 401 unauthenticated, while `/` still serves the SPA shell.
- Access tokens (UI → Access Protection) are what scripted/integrated consumers should use: `cc_<uuid>`, `Authorization: Bearer`, read-only vs write scope, optional expiry, last-used tracking. Never put the admin password in a Home Assistant/dashboard/monitoring config.

## TLS: the self-signed cert does not cover your LAN IP

- TLS is ON by default; a self-signed cert is auto-generated at first start into `/etc/coolercontrol/` (`coolercontrol.crt` / `.key`). Non-localhost HTTP is 301-redirected to HTTPS (plain HTTP from localhost is always allowed; `allow_unencrypted_http` in `[settings]` permits it from other hosts too).
- The generated cert's SANs are `localhost*` + `127.0.0.1`, `::1`, `0.0.0.0` — **not** the machine's LAN IP. So installing that cert on the phone does NOT stop the browser warning; only a cert minted with the LAN IP in its SAN (or a real cert) does. Expect to tap through "Not Private → visit this website" unless you fix the cert path.
- Clean-cert options, best first: `tailscale serve --bg --https=443 http://127.0.0.1:11987` → `https://<host>.<tailnet>.ts.net/` with a real Let's Encrypt cert, reachable from anywhere, daemon still loopback-bound and zero router ports opened; or a TLS-terminating reverse proxy (then set `protocol_header = "X-Forwarded-Proto"` and `origins = ["https://your.name"]` — CORS defaults to localhost origins only; SSE needs `proxy_buffering off` + a long read timeout).
- **Having the `tailscale` binary is not being on a tailnet — check before offering it as a one-liner.** Verify all of: `systemctl is-enabled tailscaled`, `systemctl is-active tailscaled`, an existing `tailscale0` interface, and `journalctl -u tailscaled` having ANY entries. A box with the package installed and the unit `disabled`/`inactive`, no journal history and no state has never joined, so `serve` cannot work and the advice is wrong. The real flow is: `systemctl enable --now tailscaled` → `tailscale up --hostname=<name> --accept-dns=false` → **it blocks and prints a `login.tailscale.com` URL that must be opened on another device (the phone) to create/join the tailnet** → only then `tailscale serve`. Serve also needs HTTPS certificates enabled for the tailnet (admin console → DNS → HTTPS Certificates); without it the command fails, and that is a console change, not a local fix. Undo is `tailscale serve reset` (this build has no `--https=443 off`), plus `systemctl disable --now tailscaled`.
- Check the flags against the installed binary before scripting them — `tailscale serve --help` is offline and lists what that version actually accepts (`--bg`, `--https=443`, `--yes` exist here; the accept/undo forms differ between releases).

## Exposing it on the LAN

- Binding is not enough on a box with ufw: add the firewall rule explicitly, limited to the LAN subnet — `ufw allow from <lan-subnet> to any port 11987 proto tcp`.
- Prefer `ipv4_address = "0.0.0.0"` over a DHCP-assigned IP: if the lease changes, the daemon fails to bind and the UI disappears entirely. Leave `ipv6_address = "::1"`. Note 0.0.0.0 also listens on the docker bridges (172.x); the ufw source restriction is what actually limits reach.
- **Never port-forward this to the internet.** It is a hardware control plane behind a single password and a self-signed cert.
- Restarting the daemon re-applies saved device settings (`apply_on_boot`, `startup_delay`) → fan duties can blip for a couple of seconds. Firmware GPU curves and fancontrol are separate and unaffected.
- **Every step here needs root, so hand the user a script instead of pasting blocks** (`sudo bash <path>`): the config edit, `ufw allow`, and the restart all fail silently-ish without it, and `sudo -n` cannot be assumed (`sudo -n -l` refusing means an unprivileged agent session cannot apply any of it). Ports can still be *inspected* without root: read `/etc/ufw/user.rules` for the ACCEPT lines, and `ss -ltn` for what is actually bound. Working scripts kept on this box: `~/coolercontrol-phone-lan.sh` (bind + ufw + validate + restart + verify + printed undo) and `~/tailscale-bringup.sh` (daemon, join, serve, prints the phone URL).

## Safe scripted config edit (the pattern that works)

1. Refuse to proceed without root; refuse if `[settings]` is absent.
2. Back up: `cp -a config.toml config.toml.bak-$(date +%Y%m%d-%H%M%S)`.
3. Edit with a tiny python regex pass (tomllib only reads; `[settings]` has no explicit `ipv4_address` key by default, so insert one under the header, else replace the existing active line).
4. **Validate before restarting**: `coolercontrold check`; on failure restore the backup.
5. `systemctl restart coolercontrold`, then verify with `ss -ltn | grep 11987` **and** an actual fetch to the LAN IP (`curl -sk https://<lan-ip>:11987/ -o /dev/null -w '%{http_code}'`).
6. Print the undo line (restore backup + `ufw delete allow …`) in the same output.

Dry-run the edit against a copy of the real config (`CC_CONFIG=/tmp/x.toml` style override) and re-parse with `tomllib` to prove profiles/custom_sensors survive — cheaper than discovering a mangled config after a restart.
