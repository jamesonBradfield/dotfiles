---
name: cachyos-kernel-rebuild
description: "Rebuild linux-cachyos (AUR) w/ custom patches on this box."
---

# Rebuilding linux-cachyos with a custom patch (this box)

Use when a kernel driver fix must be baked into the running CachyOS kernel (e.g. the MI25 Vega10 PSP-handshake fix), or after any `pacman -Syu` kernel update that silently dropped a locally-patched kernel. CachyOS is rolling: linux-cachyos updates every 1-4 weeks and a stock update REPLACES a locally built kernel. Pin with `IgnorePkg = linux-cachyos linux-cachyos-headers` in /etc/pacman.conf and rebuild deliberately. The pin ONLY works inside `[options]`: appending it with `tee -a` drops it into whatever section is last (`[multilib]`), where pacman silently ignores it and only warns `directive 'IgnorePkg' in section 'multilib' not recognized` — the kernel stays unpinned while looking pinned. Verify: `grep -n IgnorePkg /etc/pacman.conf` (line must sit inside [options]) and `pacman -Q <pkg>` must print no warning. Fix = delete the stray line, insert after the `[options]` header.

## Procedure

1. Build in a PERSISTENT dir with ~15GB+ free: `~/kernel-build` (symlink to /mnt/newvolume/kernel-build). /tmp is tmpfs (wiped every reboot — a restart costs the full ~200MB re-download + prepare). Root fs here only had ~12GB free: not enough for a clang-LTO kernel build.
2. Fetch the AUR snapshot (CachyOS's own kernel PKGBUILD, maintained by ptr1337; the github CachyOS/kernel-pkgbuilds repo path was unreliable):
   `curl -sL -o lc.tar.gz 'https://aur.archlinux.org/cgit/aur.git/snapshot/linux-cachyos.tar.gz' && tar xzf lc.tar.gz && cd linux-cachyos`
   The AUR pkgver can be AHEAD of the installed repo kernel — building the newer point release with the patch is fine.
3. `makepkg -o` (fetch + prepare, no compile). Missing makedeps are reported ALL AT ONCE: needs `bc`, `rust-bindgen`, `rust-src` (cachyos config sets CONFIG_RUST=y). If installs 404: the local pacman db is stale and the mirror pruned the old builds — `sudo pacman -Sy` fixes, then install.
4. Source PGP verification needs the CachyOS signing key (unknown-key failure otherwise):
   `gpg --keyserver hkps://keyserver.ubuntu.com --recv-keys C8A2A4774B8B63C4`
5. Generate the patch against the REAL source file — never hand-write it:
   - extract the pristine file from the tarball: `tar xzf cachyos-*.tar.gz -C /tmp/pg <path>`
   - copy it into `a/<path>` and `b/<path>` trees; edit b/; `cd /tmp/pg && diff -u a/<path> b/<path> > patch`
   - diff MUST be run with RELATIVE a/ b/ paths: absolute paths in the ---/+++ headers make `patch -p1` fail with "can't find file to patch" (bitten twice). Hand-written patches must preserve TAB indentation (kernel source is tab-indented; space-indented hunks reject).
6. Wire the PKGBUILD: patch filename FIRST in `source=(...)`; `'SKIP'` FIRST in `b2sums=(...)` (this PKGBUILD uses b2sums, not sha256sums); bump `pkgrel` (avoids version confusion with the repo package). prepare() auto-applies every `*.patch` in source= in order with `patch -Np1` — no other hook needed.
7. `makepkg` (no -s: deps already installed; -s would prompt for sudo). Full clang-LTO build: ~40-60 min at load ~37 on 32 threads; packaging phase shows cp/sign-file/llvm-strip workers. The vdso `$srcdir` packaging warning is cosmetic.
8. Install + pin: `sudo pacman -U linux-cachyos-<ver>-x86_64.pkg.tar.zst linux-cachyos-headers-<ver>-x86_64.pkg.tar.zst` (both files in the build dir), then the IgnorePkg line above. Reboot.
9. VERIFY after reboot (don't trust the build log alone): `uname -r` = the new pkgrel; both GPUs bound to amdgpu — `for c in /sys/class/drm/card*/; do basename $(readlink $c/device/driver); done` must NOT print vfio-pci; `vulkaninfo --summary | grep deviceName` lists both cards; and for the GPU hwmon sensors to exist (`/sys/class/hwmon/*/name` containing two `amdgpu`). Then re-check the fan mapping — every GPU/driver change shifts hwmon indexes (see cachyos-gpu-fan-control) — and run one inference request end to end before declaring the fix in.

## The MI25 fix is TWO parts, not one
- Kernel param `pci=realloc` AND the psp_v3_1.c patch. A patched kernel without pci=realloc still fails the 16GB BAR with `can't assign; no space` (the kernel must be allowed to re-carve the BIOS bridge windows); pci=nocrs was tested and does NOT fix it. Symptom when only the patch is present: the PSP lines disappear but BAR assignment fails identically.

## Sharing the fix upstream
- File against **CachyOS/kernel-patches** — that is the repo the PKGBUILD's `_patchsource` pulls its patchset from, and issues there reach the kernel maintainers. CachyOS/kernel-pkgbuilds 404s / is dead.
- Host the patch as a gist (`gh gist create <patch> --public -d "..."`) so the issue body can link it, then reference the gist URL in the body.
- `gh api -f body=@file` does NOT expand the file (unlike curl) — it posts the literal string `@/path` and clobbers the body. To send file content as a JSON field: `python3 -c "import json;open('p.json','w').write(json.dumps({'body':open('f.md').read()}))"` then `gh api --method PATCH repos/O/R/issues/comments/<id> --input p.json`. Creating is safe: `gh issue create --body-file <file>`.
- When the argument is 'this matters to many users', attach source links (project pages, wikis, forums, leaderboards). This user calls unsupported assertions 'empty words' and will send it back.

## Retry hygiene

- A long makepkg run is a background job: wait on its artifact and kill by exact process name, never with a pattern that also appears in your own command line (see the background-job-hygiene skill).
- A failed prepare() leaves the extracted tree; re-running is usually fine (patch -N skips applied hunks) but `rm -rf src pkg` guarantees a pristine apply when a patch failed mid-way.
- Re-verify the patch really applied: the prepare() log prints "Applying patch ... patching file ..." — hunks that FAIL print "Hunk #N FAILED ... saving rejects" and abort the build.
- The MI25 PSP fix (psp_v3_1.c): three `mdelay(20)` -> `mdelay(500)` hunks (lines ~108/149/266 in 7.2.4), each under the comment "handshake issue with hardware which needs delay". One-time boot delays only; fixes "PSP load sos failed" hw_init -22 on Vega10. Re-derive per kernel version with the a/b diff method; line numbers shift.
