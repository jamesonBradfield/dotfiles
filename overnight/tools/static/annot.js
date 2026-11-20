/* annot.js — text-anchored notes for the runbook.
 *
 * One file, two surfaces: the standalone viewer (runbook_viewer.py, :8892) and
 * the Hermes dashboard plugin (~/.config/hermes/plugins/runbook) load this same
 * file, so the two can never drift. The host page supplies
 *   window.ANNO_CFG = { endpoint, doc, token, root }
 *
 * Scope: select text -> highlight + note, anchored to the quote (not to a DOM
 * id), listed in a drawer, exportable to the journal. Drawing was removed:
 * that job belongs to a browser extension, and ink in the page meant owning
 * pointer capture, canvas projection and touch-action, which cost more bugs
 * than it returned.
 *
 * Highlights use the CSS Custom Highlight API, so the document DOM is never
 * mutated. That kills the whole class of offset bugs that came from splitting
 * text nodes with <mark> wrappers: ranges are recomputed from the rendered text
 * on every load, and a mark whose quote is gone shows as stale instead of
 * silently landing in the wrong place.
 *
 * Legacy "ink" records from the withdrawn drawing layer are still listed,
 * jumpable and deletable. They are no longer painted.
 */
(function () {
  "use strict";

  var CFG = window.ANNO_CFG || {};
  var DOC = CFG.doc || "";
  var ENDPOINT = CFG.endpoint || "/annot/api";
  var ROOT_SEL = CFG.root || "#view-pane";
  var CTX = 40;                  /* chars of prefix/suffix stored per mark */
  var MAX_EXACT = 4000;

  var COLORS = {
    yellow: "#ffe066",
    green: "#8ce99a",
    blue: "#8ecbff",
    pink: "#ffa8c5"
  };

  var state = {
    root: null,
    items: [],
    enabled: false,
    restore: null,               /* survives unmount -> mount across doc swaps */
    sel: null,
    bound: false,
    drawer: null,
    tray: null,
    pop: null,
    busy: false
  };

  /* ------------------------------------------------------------ plumbing */

  function api(path, opts) {
    opts = opts || {};
    var init = { method: opts.method || "GET", headers: { "Content-Type": "application/json" } };
    if (CFG.token) init.headers["X-Runbook-Token"] = CFG.token;
    if (opts.body) init.body = JSON.stringify(opts.body);
    return fetch(ENDPOINT + path, init).then(function (r) {
      return r.text().then(function (t) {
        var body = null;
        try { body = t ? JSON.parse(t) : null; } catch (e) { body = null; }
        if (!r.ok) {
          var why = (body && (body.error || body.detail)) || (t || "").slice(0, 160);
          throw new Error("HTTP " + r.status + (why ? ": " + why : ""));
        }
        return body || {};
      });
    });
  }

  function normWs(s) { return (s || "").replace(/\s+/g, " ").trim(); }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function toast(msg) {
    var t = document.querySelector(".anno-toast");
    if (!t) { t = el("div", "anno-toast"); document.body.appendChild(t); }
    t.textContent = msg;
    t.classList.remove("out");
    clearTimeout(t._t);
    t._t = setTimeout(function () { t.classList.add("out"); }, 3200);
  }

  /* ------------------------------------------------------- text anchors */

  /* Flat text map of the rendered document, so a quote can be located by
   * character offset without walking the DOM per lookup. */
  function buildMap(root) {
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: function (n) {
        if (!n.nodeValue) return NodeFilter.FILTER_REJECT;
        var p = n.parentNode;
        if (p && /^(SCRIPT|STYLE|NOSCRIPT)$/.test(p.nodeName)) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    var nodes = [], pos = 0, text = "", n;
    while ((n = walker.nextNode())) {
      nodes.push({ node: n, start: pos, end: pos + n.nodeValue.length });
      text += n.nodeValue;
      pos += n.nodeValue.length;
    }
    return { nodes: nodes, text: text };
  }

  function offsetToNode(map, offset) {
    var lo = 0, hi = map.nodes.length - 1;
    while (lo <= hi) {
      var mid = (lo + hi) >> 1, e = map.nodes[mid];
      if (offset < e.start) hi = mid - 1;
      else if (offset > e.end) lo = mid + 1;
      else return e;
    }
    return null;
  }

  function offsetsToRange(map, start, end) {
    var a = offsetToNode(map, start), b = offsetToNode(map, end);
    if (!a || !b) return null;
    try {
      var r = document.createRange();
      r.setStart(a.node, start - a.start);
      r.setEnd(b.node, end - b.start);
      return r;
    } catch (e) {
      return null;
    }
  }

  /* Find a stored quote in the current rendering. Multiple occurrences are
   * disambiguated by the stored prefix/suffix; no match means the mark is stale
   * rather than misplaced. */
  function locate(map, item) {
    var needle = normWs(item.exact || "");
    if (!needle) return null;
    var hay = normWsMap(map);
    var hits = [], from = 0, i;
    while ((i = hay.text.indexOf(needle, from)) !== -1) {
      hits.push(i);
      from = i + 1;
      if (hits.length > 40) break;
    }
    if (!hits.length) return null;
    if (hits.length === 1) return { start: hay.map[hits[0]], end: endOf(hay, hits[0], needle.length) };

    var pre = normWs(item.prefix || ""), suf = normWs(item.suffix || "");
    var best = null, bestScore = -1;
    for (var k = 0; k < hits.length; k++) {
      var s = hits[k], score = 0;
      if (pre) {
        var windowPre = hay.text.slice(Math.max(0, s - pre.length - 8), s);
        score += windowPre.lastIndexOf(pre) !== -1 ? pre.length : 0;
      }
      if (suf) {
        var windowSuf = hay.text.slice(s + needle.length, s + needle.length + suf.length + 8);
        score += windowSuf.indexOf(suf) === 0 ? suf.length : 0;
      }
      if (score > bestScore) { bestScore = score; best = s; }
    }
    if (best == null) return null;
    return { start: hay.map[best], end: endOf(hay, best, needle.length) };
  }

  function endOf(hay, start, len) {
    var last = Math.min(hay.map.length - 1, start + len - 1);
    return hay.map[last] + 1;
  }

  /* Whitespace-normalised text plus an index from normalised position back to
   * the raw one, so a quote spanning markup (bold in the middle, a newline from
   * the renderer) still matches. */
  function normWsMap(map) {
    var out = "", idx = [], prevSpace = false;
    for (var i = 0; i < map.text.length; i++) {
      var ch = map.text[i];
      if (/\s/.test(ch)) {
        if (prevSpace) continue;
        prevSpace = true;
        out += " ";
        idx.push(i);
        continue;
      }
      prevSpace = false;
      out += ch;
      idx.push(i);
    }
    var lead = 0;
    while (lead < out.length && out[lead] === " ") lead++;
    var tail = out.length;
    while (tail > lead && out[tail - 1] === " ") tail--;
    return { text: out.slice(lead, tail), map: idx.slice(lead, tail) };
  }

  function makeAnchor(range) {
    var root = state.root;
    var pre = document.createRange();
    pre.setStart(root, 0);
    pre.setEnd(range.startContainer, range.startOffset);
    var before = pre.toString();
    var post = document.createRange();
    post.setStart(range.endContainer, range.endOffset);
    post.setEnd(root, root.lastChild || root);
    var after = post.toString();
    return {
      exact: normWs(range.toString()).slice(0, MAX_EXACT),
      prefix: before.slice(Math.max(0, before.length - CTX)),
      suffix: after.slice(0, CTX)
    };
  }

  /* --------------------------------------------------------- highlights */

  var supported = !!(window.CSS && CSS.highlights && window.Highlight);

  function paint() {
    var map = buildMap(state.root);
    var roster = {};
    state.items.forEach(function (item) {
      item._range = null;
      if (item.kind && item.kind !== "text") return;      /* legacy ink: not painted */
      var hit = locate(map, item);
      if (!hit) { item._stale = true; return; }
      var r = offsetsToRange(map, hit.start, hit.end);
      if (!r) { item._stale = true; return; }
      item._stale = false;
      item._range = r;
      var colour = COLORS[item.color] ? item.color : "yellow";
      (roster[colour] = roster[colour] || []).push(r);
    });
    if (!supported) return;
    Object.keys(COLORS).forEach(function (name) {
      if (CSS.highlights.has("anno-" + name)) CSS.highlights.delete("anno-" + name);
      if (roster[name] && roster[name].length) CSS.highlights.set("anno-" + name, new Highlight(...roster[name]));
    });
  }

  function clearPaint() {
    if (!supported) return;
    Object.keys(COLORS).forEach(function (name) {
      if (CSS.highlights.has("anno-" + name)) CSS.highlights.delete("anno-" + name);
    });
  }

  /* Click a painted range to reopen its note. */
  function onClickMark(ev) {
    if (!state.enabled || !state.root || !state.root.contains(ev.target)) return;
    var s = window.getSelection();
    if (s && String(s)) return;                       /* a fresh selection wins */
    var off = offsetOfPoint(ev.clientX, ev.clientY);
    if (off == null) return;
    var hit = state.items.filter(function (i) { return i._range && i.kind !== "ink"; })
      .find(function (i) {
        var pre = document.createRange();
        pre.setStart(state.root, 0);
        pre.setEnd(i._range.startContainer, i._range.startOffset);
        var start = pre.toString().length;
        return off >= start - 1 && off <= start + i._range.toString().length + 1;
      });
    if (hit) openPopover(null, null, hit);
  }

  function offsetOfPoint(x, y) {
    var r = null;
    if (document.caretRangeFromPoint) r = document.caretRangeFromPoint(x, y);
    else if (document.caretPositionFromPoint) {
      var p = document.caretPositionFromPoint(x, y);
      if (p) { r = document.createRange(); r.setStart(p.offsetNode, p.offset); r.setEnd(p.offsetNode, p.offset); }
    }
    if (!r || !state.root.contains(r.startContainer)) return null;
    var pre = document.createRange();
    pre.setStart(state.root, 0);
    pre.setEnd(r.startContainer, r.startOffset);
    return pre.toString().length;
  }

  /* ----------------------------------------------------------- selection */

  function onSelectionEnd() {
    if (!state.enabled || state.pop || state.busy) return;
    var sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return;
    var range = sel.getRangeAt(0);
    if (!state.root || !state.root.contains(range.commonAncestorContainer)) return;
    if (!normWs(range.toString())) return;
    var anchor = makeAnchor(range);
    state.sel = anchor;
    openPopover(range.getBoundingClientRect(), function (colour, note) {
      state.busy = true;
      api("", {
        method: "POST",
        body: {
          path: DOC, op: "add",
          payload: { kind: "text", color: colour, note: note,
                     exact: anchor.exact, prefix: anchor.prefix, suffix: anchor.suffix }
        }
      }).then(function (res) {
        state.items = res.items || [];
        paint(); refreshDrawer();
        toast("saved");
        var s = window.getSelection();
        if (s) s.removeAllRanges();
      }).catch(function (e) {
        toast("save failed: " + e.message);
      }).then(function () { state.busy = false; });
    });
  }

  function bindSelection() {
    if (state.bound) return;
    state.bound = true;
    document.addEventListener("pointerup", onSelectionEnd, true);
    document.addEventListener("click", onClickMark, true);
  }

  function unbindSelection() {
    if (!state.bound) return;
    state.bound = false;
    document.removeEventListener("pointerup", onSelectionEnd, true);
    document.removeEventListener("click", onClickMark, true);
  }

  /* ------------------------------------------------------------ popover */

  /* Only tears down the panel. It must not clear state.sel: openPopover() runs
   * this first and then reads the anchor, so clearing here silently turned every
   * save into a no-op. */
  function closePopover() {
    if (state.pop && state.pop.parentNode) state.pop.parentNode.removeChild(state.pop);
    state.pop = null;
  }

  function openPopover(rect, onSave, existing) {
    closePopover();
    var panel = el("div", "anno-panel anno-open");
    var hd = el("div", "anno-hd");
    hd.appendChild(el("span", null, existing ? "Edit note" : "New note"));
    var x = el("button", "anno-btn anno-x", "\u2715");
    x.onclick = closePopover;
    hd.appendChild(x);
    panel.appendChild(hd);

    var quote = existing ? existing.exact : (state.sel ? state.sel.exact : "");
    panel.appendChild(el("div", "anno-quote", "\u201c" + normWs(quote).slice(0, 180) + "\u201d"));

    var sw = el("div", "anno-swatches");
    var chosen = existing && COLORS[existing.color] ? existing.color : "yellow";
    Object.keys(COLORS).forEach(function (name) {
      var b = el("button", "anno-swatch");
      b.style.background = COLORS[name];
      b.title = name;
      b.style.border = "2px solid " + (name === chosen ? "currentColor" : "transparent");
      b.onclick = function () {
        chosen = name;
        Array.prototype.forEach.call(sw.children, function (c) { c.style.border = "2px solid transparent"; });
        b.style.border = "2px solid currentColor";
      };
      sw.appendChild(b);
    });
    panel.appendChild(sw);

    var ta = el("textarea");
    ta.placeholder = "Note (optional)";
    ta.rows = 3;
    ta.value = existing ? (existing.note || "") : "";
    panel.appendChild(ta);

    var acts = el("div", "anno-actions");
    if (existing) {
      var del = el("button", "anno-del", "Delete");
      del.onclick = function () { removeItem(existing.id); closePopover(); };
      acts.appendChild(del);
    }
    var save = el("button", "anno-save", existing ? "Update" : "Save");
    save.onclick = function () {
      if (existing) {
        state.busy = true;
        /* records are append-only: an edit is delete-then-add */
        api("", { method: "POST", body: { path: DOC, op: "delete", id: existing.id } })
          .then(function () {
            return api("", { method: "POST", body: { path: DOC, op: "add",
              payload: { kind: "text", color: chosen, note: ta.value,
                         exact: existing.exact, prefix: existing.prefix, suffix: existing.suffix } } });
          })
          .then(function (res) {
            state.items = res.items || []; paint(); refreshDrawer(); toast("updated");
          })
          .catch(function (e) { toast("update failed: " + e.message); })
          .then(function () { state.busy = false; closePopover(); });
        return;
      }
      if (onSave) onSave(chosen, ta.value);
      closePopover();
    };
    acts.appendChild(save);
    panel.appendChild(acts);

    document.body.appendChild(panel);
    state.pop = panel;
    if (rect) {
      var top = rect.bottom + 8, left = rect.left;
      if (top + 240 > window.innerHeight) top = Math.max(8, rect.top - 248);
      if (left + 320 > window.innerWidth) left = Math.max(8, window.innerWidth - 328);
      panel.style.top = Math.round(top) + "px";
      panel.style.left = Math.round(left) + "px";
    } else {
      panel.style.top = "80px";
      panel.style.left = "24px";
    }
    ta.focus();
  }

  /* -------------------------------------------------------------- drawer */

  function refreshDrawer() {
    if (!state.drawer) return;
    var list = state.drawer.querySelector(".anno-list");
    if (!list) return;
    list.textContent = "";
    if (!state.items.length) {
      list.appendChild(el("div", "anno-empty", "No notes on this page yet. Select text to add one."));
      return;
    }
    state.items.forEach(function (item) {
      var row = el("div", "anno-row");
      var hd = el("div", "anno-row-hd");
      hd.appendChild(el("span", "anno-chip anno-" + (COLORS[item.color] ? item.color : "yellow")));
      hd.appendChild(el("span", "anno-kind", item.kind === "ink" ? "ink" : "note"));
      hd.appendChild(el("span", "anno-when", String(item.at || "").replace("T", " ").slice(0, 16)));
      row.appendChild(hd);

      var label = item.kind === "ink"
        ? (normWs(item.block_key) ||
           (item.region_key ? "marginalia \u00b7 near \u201c" + normWs(item.region_key).slice(0, 60) + "\u201d"
                            : "marginalia \u00b7 page position"))
        : normWs(item.exact).slice(0, 140);
      row.appendChild(el("div", "anno-quote", "\u201c" + label + "\u201d"));
      if (item.note) row.appendChild(el("div", "anno-note", item.note));
      if (item._stale) row.appendChild(el("span", "anno-stale", "quote not found"));

      var acts = el("div", "anno-acts");
      var jump = el("button", "anno-mini", "show");
      jump.onclick = function () { jumpTo(item); };
      acts.appendChild(jump);
      var del = el("button", "anno-mini anno-mini--del", "delete");
      del.onclick = function () { removeItem(item.id); };
      acts.appendChild(del);
      row.appendChild(acts);
      list.appendChild(row);
    });
  }

  function jumpTo(item) {
    if (item.kind === "ink") {
      var pt = item.points && item.points[0];
      var h = document.documentElement.scrollHeight;
      var y = pt && pt[1] != null ? pt[1] : 0;
      window.scrollTo({ top: Math.max(0, y * h - window.innerHeight / 3), behavior: "smooth" });
      return;
    }
    if (!item._range) paint();
    if (!item._range) { toast("quote no longer in this document"); return; }
    var r = item._range.getBoundingClientRect();
    window.scrollTo({ top: Math.max(0, r.top + window.scrollY - window.innerHeight / 3), behavior: "smooth" });
  }

  function removeItem(id) {
    api("", { method: "POST", body: { path: DOC, op: "delete", id: id } })
      .then(function (res) {
        state.items = res.items || [];
        paint(); refreshDrawer();
        toast("deleted");
      })
      .catch(function (e) { toast("delete failed: " + e.message); });
  }

  function exportMarks() {
    api("/export", { method: "POST", body: { path: DOC } })
      .then(function (res) { toast("appended to " + (res.file || "journal")); })
      .catch(function (e) { toast("export failed: " + e.message); });
  }

  function clearAll() {
    if (!window.confirm("Delete every note on this document?")) return;
    api("", { method: "POST", body: { path: DOC, op: "clear" } })
      .then(function (res) {
        state.items = res.items || [];
        paint(); refreshDrawer();
        toast("cleared");
      })
      .catch(function (e) { toast("clear failed: " + e.message); });
  }

  /* ---------------------------------------------------------------- tray */

  function markTray() {
    if (!state.tray) return;
    var d = state.tray.querySelector('button[data-role="drawer"]');
    if (d) d.classList.toggle("on", !!(state.drawer && state.drawer.classList.contains("open")));
  }

  function buildTray() {
    if (state.tray) return;
    var t = el("div", "anno-tray");
    t.id = "anno-tray";

    var notes = el("button", "anno-btn", "\ud83d\udcdd Notes");
    notes.setAttribute("data-role", "drawer");
    notes.onclick = function () { toggleDrawer(); };
    t.appendChild(notes);

    var exp = el("button", "anno-btn", "Export");
    exp.onclick = exportMarks;
    t.appendChild(exp);

    var clr = el("button", "anno-btn", "Clear");
    clr.onclick = clearAll;
    t.appendChild(clr);

    var off = el("button", "anno-btn", "\u2715");
    off.title = "Hide annotations";
    off.onclick = function () { Anno.disable(); };
    t.appendChild(off);

    document.body.appendChild(t);
    state.tray = t;
    markTray();
  }

  function buildDrawer() {
    if (state.drawer) return;
    var d = el("div", "anno-drawer");
    d.id = "anno-drawer";
    var hd = el("div", "anno-drawer-hd");
    hd.appendChild(el("span", null, "Notes"));
    var x = el("button", "anno-btn", "\u2715");
    x.onclick = function () { toggleDrawer(false); };
    hd.appendChild(x);
    d.appendChild(hd);
    d.appendChild(el("div", "anno-list"));
    document.body.appendChild(d);
    state.drawer = d;
  }

  function toggleDrawer(force) {
    if (!state.drawer) buildDrawer();
    var open = typeof force === "boolean" ? force : !state.drawer.classList.contains("open");
    state.drawer.classList.toggle("open", open);
    if (open) refreshDrawer();
    markTray();
  }

  /* ------------------------------------------------------------ lifecycle */

  function load() {
    return api("?p=" + encodeURIComponent(DOC)).then(function (res) {
      state.items = res.items || [];
      paint();
      refreshDrawer();
      return state.items;
    }).catch(function (e) {
      toast("notes unavailable: " + e.message);
      return [];
    });
  }

  var Anno = {
    state: state,

    mount: function (cfg) {
      if (cfg) {
        if (cfg.endpoint) ENDPOINT = cfg.endpoint;
        if (cfg.doc) DOC = cfg.doc;
        if (cfg.root) ROOT_SEL = cfg.root;
        if (cfg.token) CFG.token = cfg.token;
      }
      state.root = document.querySelector(ROOT_SEL);
      if (!state.root || !DOC) return Promise.resolve([]);
      /* Annotating is a mode the reader chose; a document swap in the dashboard
       * is unmount -> mount, and that mode must survive it. */
      var restore = state.restore;
      state.restore = null;
      buildTray();
      buildDrawer();
      bindSelection();
      if (!supported) toast("this browser cannot paint highlights; notes still save");
      var p = load();
      if (restore && restore.enabled) { state.enabled = true; markTray(); }
      return p;
    },

    unmount: function () {
      closePopover();
      unbindSelection();
      clearPaint();
      state.restore = { enabled: state.enabled };
      state.enabled = false;
      state.items = [];
      state.root = null;
      if (state.tray && state.tray.parentNode) state.tray.parentNode.removeChild(state.tray);
      if (state.drawer && state.drawer.parentNode) state.drawer.parentNode.removeChild(state.drawer);
      state.tray = null;
      state.drawer = null;
    },

    enable: function () {
      if (!state.root) return;
      state.enabled = true;
      buildTray();
      bindSelection();
      paint();
      refreshDrawer();
      markTray();
    },

    disable: function () {
      state.enabled = false;
      state.restore = null;              /* an explicit off is not restored */
      closePopover();
      if (state.drawer) state.drawer.classList.remove("open");
      markTray();
    },

    toggle: function () {
      if (state.enabled) Anno.disable();
      else Anno.enable();
      return state.enabled;
    },

    reload: function () { return load(); }
  };

  window.Anno = Anno;
})();
