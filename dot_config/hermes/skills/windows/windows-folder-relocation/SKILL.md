---
name: windows-folder-relocation
description: Move a Windows folder to another drive, symlink at old path.
---

# Windows Folder Relocation (move to another drive, keep old path working)

Use when a folder must live on another drive (full system drive, user moved data to F:) but old absolute paths (C:\Users\<u>\Projects, C:\AI, editor caches, tool configs) must keep resolving. Pattern: robocopy COPY (no /MOVE) → verify from log → rename original aside → mklink at old path → verify through link → delete old copy. Two-phase (copy-then-swap) means data is never in only one place.

## Prerequisites

- Target drive must have room: `df -h /f`
- Source size: `du -sh <src>` (can be slow on big trees)
- Symlink vs junction decision — check Developer Mode (symlinks need it unless elevated):
  `reg query "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\AppModelUnlock" /v AllowDevelopmentWithoutDevLicense`
  - 0x1 → `mklink /D` (real symlink) works without admin
  - absent/0 → use `mklink /J` (junction) instead — no admin needed, behaves identically for directories

## Steps

1. Copy with robocopy, background + log file (keeps 20GB+ copies from flooding and survives slow trees):
   `robocopy "C:\src" "F:\dst" /E /COPY:DAT /DCOPY:T /R:2 /W:2 /NFL /NDL /NP /LOG:"C:\Users\<u>\robocopy.log"`
   (background=true, notify_on_complete=true)

2. Interpret exit code as BITMASK (robocopy returns the OR of flags): 1=files copied, 2=extras, 4=mismatch, 8=some files FAILED (locked), 16=fatal. Exit 9 = 8+1 = copied fine but some files failed. <8 is clean.

3. Verify from the log summary, not a re-scan: `tail -25 log`. Success = `Files: Total == Copied`, `Mismatch 0`, `FAILED 0`. That IS the byte-for-byte verification (robocopy compares size+timestamp).

4. Swap: `mv "C:/src" "C:/src.old"` (same-volume rename, instant metadata op — fails fast if anything has files open), then:
   `MSYS_NO_PATHCONV=1 cmd /c 'mklink /D C:\src F:\dst'`

5. Verify the link actually resolves:
   - Read a real file through it: `head -c 200 ~/src/somefile`
   - Count through link: `find -L ~/src -maxdepth 1 -type d | wc -l` — MUST use `-L`; GNU find's default `-P` does not dereference a symlink given as the start point and returns 0 files, which looks like a broken link.

6. Delete the old copy (frees the space — the whole point): `MSYS_NO_PATHCONV=1 cmd /c 'rd /s /q C:\Users\<u>\src.old'` in background with notify; 20GB takes a few minutes. Optionally `df -h /c` after to confirm.

## Pitfalls

- **MSYS venv symlinks**: `.venv/bin/python` → `/usr/bin/python3` (MSYS-created venvs) trigger robocopy `ERROR 1920 Changing File Attributes` — robocopy without /SL can't set attrs on the symlink files. COSMETIC: file content copies fine (Files FAILED stays 0). Don't chase it; if the venv misbehaves, recreate it.
- **Pipe masks exit codes**: `ls /c/AI 2>/dev/null | head` returns head's exit code — `|| echo GONE` never fires even when the dir is missing. Use `if [ -e /c/AI ]` or check exit before piping.
- **MSYS ls quirk**: `ls ~/linkdir` may print the link itself with `@` suffix instead of contents. Trust `find -L` + direct file reads, not bare `ls`.
- **MSYS_NO_PATHCONV**: always prefix `cmd /c` mklink/rd invocations with it, or MSYS mangles `/D` (and similar flags) into path conversions.
- **Junction vs symlink**: junction (mklink /J) is the no-admin fallback; for plain directories it behaves identically. Only pick symlink when something specifically needs a real symlink.
- Don't use `robocopy /MOVE` — it deletes the source inline, leaving a window where data exists only on the target before verification.

## After

Update memory: record the new layout (e.g. "C:\X is a symlink → F:\X") so future sessions don't try to recreate real dirs or wonder why C:\ space didn't change. Check for other configs referencing the old path — with the symlink in place they keep working untouched.
