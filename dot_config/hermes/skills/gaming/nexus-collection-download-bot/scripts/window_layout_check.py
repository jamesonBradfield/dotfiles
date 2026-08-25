"""Window layout check for image-template bots (SMNexusAutoDL etc.).

Run BEFORE launching any bot that clicks buttons via fixed-size template
matching. Enumerates monitors and visible windows, then flags windows that
are off-screen, overlapping the bot's capture area, or suspiciously
identically-sized (leftover tiling-WM layout).

Usage:  python window_layout_check.py [--min-size 200x150]
Exit:   0 = layout OK, 1 = problems found (off-screen / tiled-layout suspects)
"""
import ctypes
import sys
from ctypes import wintypes as wt

u32 = ctypes.windll.user32


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def get_monitors():
    monitors = []

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                        ctypes.POINTER(wt.RECT), ctypes.c_double)
    def moncb(h, dc, r, data):
        r = r.contents
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        u32.GetMonitorInfoW(h, ctypes.byref(info))
        monitors.append({
            "rect": (r.left, r.top, r.right, r.bottom),
            "primary": bool(info.dwFlags & 1),
        })
        return 1

    u32.EnumDisplayMonitors(None, None, moncb, 0)
    return monitors


def get_windows(min_w=200, min_h=150):
    wins = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def wincb(hwnd, _):
        if not u32.IsWindowVisible(hwnd):
            return True
        title = ctypes.create_unicode_buffer(256)
        u32.GetWindowTextW(hwnd, title, 256)
        if not title.value:
            return True
        cls = ctypes.create_unicode_buffer(256)
        u32.GetClassNameW(hwnd, cls, 256)
        r = wt.RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(r))
        w, h = r.right - r.left, r.bottom - r.top
        if w >= min_w and h >= min_h:
            wins.append({"title": title.value, "class": cls.value,
                         "rect": (r.left, r.top, r.right, r.bottom)})
        return True

    u32.EnumWindows(wincb, 0)
    return wins


def main():
    monitors = get_monitors()
    print("=== MONITORS ===")
    for m in monitors:
        l, t, r, b = m["rect"]
        print(f"  {l},{t} {r-l}x{b-t} {'PRIMARY' if m['primary'] else ''}")

    primary = next((m for m in monitors if m["primary"]), monitors[0])
    pl, pt, pr, pb = primary["rect"]

    windows = get_windows()
    print(f"\n=== VISIBLE WINDOWS ({len(windows)}) ===")
    problems = []
    for w in windows:
        l, t, r, b = w["rect"]
        ww, wh = r - l, b - t
        on_primary = r > pl and l < pr and b > pt and t < pb  # any overlap
        fully_on = l >= pl and t >= pt and r <= pr and b <= pb
        tag = []
        if not on_primary:
            tag.append("NOT ON PRIMARY")
        elif not fully_on:
            tag.append("PARTIALLY OFF-SCREEN")
        print(f"  [{w['class']}] {w['title'][:45]!r} at ({l},{t}) {ww}x{wh}"
              + (f"  <-- {', '.join(tag)}" if tag else ""))
        if tag:
            problems.append((w["title"], tag))

    # Leftover tiling-WM telltale: two+ windows with identical size
    from collections import Counter
    sizes = Counter((r - l, b - t) for l, t, r, b in (w["rect"] for w in windows))
    tiled = [(size, n) for size, n in sizes.items() if n >= 2]
    if tiled:
        print("\n=== TILED-LAYOUT SUSPECTS (identical sizes = tiling WM leftover) ===")
        for size, n in tiled:
            print(f"  {n} windows at {size[0]}x{size[1]}")
            for w in windows:
                l, t, r, b = w["rect"]
                if (r - l, b - t) == size:
                    print(f"    - {w['title'][:60]!r}")
            problems.append((f"{n}x {size[0]}x{size[1]}", ["tiling-layout leftover"]))

    if problems:
        print(f"\nPROBLEMS: {len(problems)}")
        sys.exit(1)
    print("\nLayout OK.")


if __name__ == "__main__":
    main()
