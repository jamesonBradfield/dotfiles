import pathlib, sys
p = pathlib.Path("/home/jamesontb/overnight/tools/static/annot.js")
s = p.read_text()

INK_NEW = r'''  /* --------------------------------------------------- ink (page space) ---
   *
   * A stroke is normalised to the document container's own box, not to a block
   * of text. That is the whole difference between a highlighter and a pen: a
   * stroke lands wherever it went (margin, whitespace, across three paragraphs)
   * and it follows the page as you scroll, because every point is re-projected
   * through the container's current rect on each frame.
   *
   * The canvas is pointer-events:none, so it never eats a touch. Pen strokes
   * are captured on window in the capture phase; a finger is left alone and
   * scrolls the page natively, exactly as it should.
   */

  function rootChildren() {
    if (!state.root) return [];
    var kids = [];
    for (var i = 0; i < state.root.children.length; i++) kids.push(state.root.children[i]);
    return kids;
  }

  function blockKeyOf(node) {
    return normWs(node.textContent).slice(0, 120);
  }

  /* Legacy block-anchored strokes (pre page-space) still resolve for jump-to. */
  function blockFor(key) {
    if (!key) return null;
    var kids = rootChildren();
    for (var i = 0; i < kids.length; i++) {
      if (blockKeyOf(kids[i]).indexOf(key) === 0) return kids[i];
    }
    return null;
  }

  function docRect() {
    if (!state.root) return null;
    var r = state.root.getBoundingClientRect();
    if (!r.width || !r.height) return null;
    return r;
  }

  function toNorm(clientX, clientY) {
    var r = docRect();
    if (!r) return null;
    return [
      Math.min(1, Math.max(0, (clientX - r.left) / r.width)),
      Math.min(1, Math.max(0, (clientY - r.top) / r.height)),
    ];
  }

  function strokeWidth(pressure) {
    return 1.0 + 3.2 * (pressure == null ? 0.5 : pressure);
  }

  function drawInk() {
    var cv = state.canvas, ctx = state.ctx;
    if (!cv || !ctx) return;
    var r = docRect();
    ctx.setTransform(state.dpr, 0, 0, state.dpr, 0, 0);
    ctx.clearRect(0, 0, cv.width / state.dpr, cv.height / state.dpr);
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    if (!r) return;

    function paint(points, color, pressure) {
      if (!points || points.length < 2) return;
      ctx.strokeStyle = COLORS[color] || COLORS.yellow;
      ctx.beginPath();
      var p = pressure == null ? 0.5 : pressure;
      for (var i = 0; i < points.length; i++) {
        var q = points[i];
        var px = r.left + q[0] * r.width;
        var py = r.top + q[1] * r.height;
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
        if (q[2] != null) p = q[2];
      }
      ctx.lineWidth = strokeWidth(p);
      ctx.stroke();
    }

    (state.items || []).forEach(function (item) {
      if (item.kind === "ink") paint(item.points, item.color, null);
    });
    if (state.drawing) paint(state.drawing.pts, state.drawing.color, state.drawing.pressure);
  }

  function scheduleDraw() {
    if (state.raf) return;
    state.raf = requestAnimationFrame(function () {
      state.raf = 0;
      drawInk();
    });
  }

  function sizeCanvas() {
    var cv = state.canvas;
    if (!cv) return;
    state.dpr = Math.min(3, window.devicePixelRatio || 1);
    cv.width = Math.round(window.innerWidth * state.dpr);
    cv.height = Math.round(window.innerHeight * state.dpr);
    drawInk();
  }

  function ensureCanvas() {
    if (state.canvas) return state.canvas;
    var cv = el("canvas", "anno-canvas");
    /* pointer-events:none is the point: the pen is captured on window, and a
     * finger still reaches the page underneath to scroll it. */
    cv.style.cssText = "position:fixed;left:0;top:0;width:100vw;height:100vh;" +
      "z-index:60;pointer-events:none;";
    document.body.appendChild(cv);
    state.canvas = cv;
    state.ctx = cv.getContext("2d");
    sizeCanvas();
    window.addEventListener("resize", sizeCanvas);
    window.addEventListener("scroll", scheduleDraw, { passive: true });
    bindPen();
    return cv;
  }

  function inChrome(target) {
    return !!(target && target.closest &&
      target.closest("#anno-tray,#anno-drawer,#anno-list,#anno-pop,textarea,input,select,button"));
  }

  function bindPen() {
    if (state.penBound) return;
    state.penBound = true;
    var opts = { capture: true, passive: false };
    window.addEventListener("pointerdown", onDown, opts);
    window.addEventListener("pointermove", onMove, opts);
    window.addEventListener("pointerup", onUp, opts);
    window.addEventListener("pointercancel", onUp, opts);
  }

  function penWanted(ev) {
    if (!state.enabled || state.mode !== "ink" || !state.root) return false;
    if (inChrome(ev.target)) return false;
    if (ev.pointerType === "pen") return true;
    if (ev.pointerType === "touch") {
      /* palm resting on the screen while the pen is down: ignore it, but let a
       * deliberate finger drag scroll. */
      return ev.pointerType === "touch" && performance.now() - state.lastPenAt > PALM_MS && state.drawing !== null;
    }
    return ev.pointerType === "mouse" && ev.button === 0;
  }

  function onDown(ev) {
    if (ev.pointerType === "pen") state.lastPenAt = performance.now();
    if (!state.enabled || state.mode !== "ink" || !state.root) return;
    if (inChrome(ev.target)) return;
    /* Finger and mouse do not draw. Touch is left completely alone so the page
     * scrolls and pinches natively; that is what "scroll as I do" needs. */
    if (ev.pointerType !== "pen" && ev.pointerType !== "mouse") return;
    if (ev.pointerType === "mouse" && ev.button !== 0) return;
    var n = toNorm(ev.clientX, ev.clientY);
    if (!n) return;
    ev.preventDefault();
    state.drawing = {
      color: state.penColor || "yellow",
      pressure: ev.pressure || 0.5,
      pts: [[n[0], n[1], ev.pressure || 0.5]],
    };
    scheduleDraw();
  }

  function edgeScroll(ev) {
    /* Pen held near the top/bottom edge keeps the page moving, so a long doc
     * can be marked in one stroke without lifting. */
    var m = 70, step = 0;
    if (ev.clientY < m) step = -Math.round((m - ev.clientY) / 4);
    else if (ev.clientY > window.innerHeight - m) step = Math.round((ev.clientY - (window.innerHeight - m)) / 4);
    if (step) window.scrollBy(0, step);
  }

  function onMove(ev) {
    if (!state.drawing) return;
    if (ev.pointerType !== "pen" && ev.pointerType !== "mouse") return;
    var batch = ev.getCoalescedEvents ? ev.getCoalescedEvents() : null;
    var list = batch && batch.length ? batch : [ev];
    ev.preventDefault();
    for (var i = 0; i < list.length; i++) {
      var e = list[i];
      var n = toNorm(e.clientX, e.clientY);
      if (n) state.drawing.pts.push([n[0], n[1], e.pressure || state.drawing.pressure]);
    }
    edgeScroll(ev);
    scheduleDraw();
  }

  function onUp(ev) {
    var d = state.drawing;
    state.drawing = null;
    if (!d || d.pts.length < 2) { scheduleDraw(); return; }
    var payload = {
      kind: "ink",
      color: d.color,
      space: "page",
      points: d.pts,
      note: "",
    };
    api("", { method: "POST", body: { path: DOC, op: "add", payload: payload } })
      .then(function (res) { state.items = res.items || []; scheduleDraw(); refreshDrawer(); })
      .catch(function (e) { toast("ink save failed: " + e.message); scheduleDraw(); });
  }

'''

start = s.index("  /* --------------------------------------------------------- ink anchors */")
end = s.index("  /* ------------------------------------------------------------ popover */")
s = s[:start] + INK_NEW + s[end:]

# --- mode handling: pen is the default tool -------------------------------
m_start = s.index("  function setMode(mode) {")
m_end = s.index("  /* Text selection -> popover.")
MODE_NEW = r'''  function setMode(mode) {
    state.mode = mode === "text" ? "text" : "ink";
    if (state.mode === "ink") {
      ensureCanvas();
      document.body.classList.add("anno-pen");
    } else {
      document.body.classList.remove("anno-pen");
    }
    markTray();
    scheduleDraw();
  }

'''
s = s[:m_start] + MODE_NEW + s[m_end:]

p.write_text(s)
print("rewrote", len(s), "bytes")
