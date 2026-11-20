import pathlib
p = pathlib.Path("/home/jamesontb/overnight/tools/static/annot.js")
s = p.read_text()

# 1. finger scroller, bound alongside the pen handlers
s = s.replace("""    bindPen();
    return cv;""", """    bindPen();
    bindTouchScroll();
    return cv;""")

SCROLL = r'''  /* ------------------------------------------------- finger scrolling ------
   *
   * In pen mode the document carries touch-action:none, otherwise Chrome also
   * scrolls the page when the *pen* drags across it. That buys clean ink and
   * costs native finger scrolling, so a finger is turned into a scroller here:
   * drag to scroll, flick for momentum, tap still clicks links.
   */

  function bindTouchScroll() {
    if (state.touchBound) return;
    state.touchBound = true;
    var passive = { capture: true, passive: true };
    window.addEventListener("pointerdown", touchDown, passive);
    window.addEventListener("pointermove", touchMove, passive);
    window.addEventListener("pointerup", touchUp, passive);
    window.addEventListener("pointercancel", touchUp, passive);
  }

  function touchDown(ev) {
    if (ev.pointerType !== "touch") return;
    if (!state.enabled || state.mode !== "ink") return;
    if (inChrome(ev.target)) return;
    if (state.touch) return;                       /* second finger: ignore */
    state.touch = {
      id: ev.pointerId,
      lastY: ev.clientY,
      startY: ev.clientY,
      vel: 0,
      at: performance.now(),
      moved: 0,
    };
    stopMomentum();
  }

  function touchMove(ev) {
    var t = state.touch;
    if (!t || ev.pointerId !== t.id) return;
    var dy = t.lastY - ev.clientY;
    var now = performance.now();
    var dt = Math.max(8, now - t.at);
    t.vel = (dy / dt) * 16;                        /* px per frame */
    t.at = now;
    t.lastY = ev.clientY;
    t.moved += Math.abs(dy);
    if (t.moved > 6) window.scrollBy(0, dy);
  }

  function touchUp(ev) {
    var t = state.touch;
    if (!t || ev.pointerId !== t.id) return;
    state.touch = null;
    if (t.moved > 6 && Math.abs(t.vel) > 1.2) momentum(t.vel);
  }

  function stopMomentum() {
    if (state.mom) {
      cancelAnimationFrame(state.mom);
      state.mom = 0;
    }
  }

  function momentum(v) {
    stopMomentum();
    function step() {
      v *= 0.94;
      if (Math.abs(v) < 0.4) { state.mom = 0; return; }
      window.scrollBy(0, v);
      state.mom = requestAnimationFrame(step);
    }
    state.mom = requestAnimationFrame(step);
  }

'''
s = s.replace("  function inChrome(target) {", SCROLL + "  function inChrome(target) {", 1)

# 2. pen mode sets the class that carries touch-action:none
s = s.replace('      document.body.classList.add("anno-pen");',
              '      document.body.classList.add("anno-pen");\n      document.documentElement.classList.add("anno-pen");')
s = s.replace('      document.body.classList.remove("anno-pen");',
              '      document.body.classList.remove("anno-pen");\n      document.documentElement.classList.remove("anno-pen");\n      stopMomentum();')

p.write_text(s)
print("bytes", len(s))
