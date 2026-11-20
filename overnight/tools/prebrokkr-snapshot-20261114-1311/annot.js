/* annot.js - text-anchored notes for runbook docs. No dependencies. */
(function () {
  "use strict";
  var DOC = window.__ANNOT_DOC__;
  var PATH = window.__ANNOT_PATH__ || "";
  var API = "/annot/api";
  if (!DOC) return;

  var scope = null, today = [], activeId = null;
  var SKIP = { SCRIPT: 1, STYLE: 1, NOSCRIPT: 1, TEXTAREA: 1 };

  function el(tag, cls, txt) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (txt != null) n.textContent = txt;
    return n;
  }
  function toast(msg) {
    var t = el("div", "anno-toast", msg);
    document.body.appendChild(t);
    setTimeout(function () { t.classList.add("out"); }, 2200);
    setTimeout(function () { t.remove(); }, 2800);
  }

  /* ---------- geometry of rendered text ---------- */
  function textNodes(root) {
    var out = [], w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: function (n) {
        if (!n.nodeValue || !n.nodeValue.length) return NodeFilter.FILTER_REJECT;
        if (n.parentNode && SKIP[n.parentNode.nodeName]) return NodeFilter.FILTER_REJECT;
        if (n.parentNode && n.parentNode.classList && n.parentNode.classList.contains("anno-mark"))
          return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    while (w.nextNode()) out.push(w.currentNode);
    return out;
  }
  function flat(root) {
    var nodes = textNodes(root), parts = [], map = [], at = 0;
    for (var i = 0; i < nodes.length; i++) {
      var s = nodes[i].nodeValue;
      parts.push(s);
      for (var j = 0; j < s.length; j++) map.push({ node: nodes[i], off: j });
      at += s.length;
    }
    return { text: parts.join(""), map: map };
  }

  /* ---------- anchoring ---------- */
  function offsetsOf(sel) {
    var f = flat(scope), t = f.text;
    var exact = sel.exact, best = -1, bestScore = -1, from = 0;
    while (true) {
      var i = t.indexOf(exact, from);
      if (i < 0) break;
      var pre = t.slice(Math.max(0, i - 40), i), suf = t.slice(i + exact.length, i + exact.length + 40);
      var score = 0;
      if (sel.prefix && pre.slice(-20) === sel.prefix.slice(-20)) score += 2;
      if (sel.suffix && suf.slice(0, 20) === sel.suffix.slice(0, 20)) score += 2;
      if (score > bestScore) { bestScore = score; best = i; }
      from = i + 1;
      if (bestScore >= 4) break;
    }
    if (best < 0) return null;
    return { start: best, end: best + exact.length, flat: f };
  }

  function wrapRange(start, end, id) {
    var f = flat(scope), nodes = [];
    for (var k = start; k < end; k++) {
      var m = f.map[k];
      if (m && (nodes.length === 0 || nodes[nodes.length - 1] !== m.node)) nodes.push(m.node);
    }
    for (var n = 0; n < nodes.length; n++) {
      var node = nodes[n], rs = 0, re = node.nodeValue.length;
      var sIdx = f.map[start].node === node ? f.map[start].off : 0;
      if (sIdx > 0) { rs = sIdx; }
      if (f.map[end - 1].node === node) re = f.map[end - 1].off + 1;
      var target = node;
      if (rs > 0) target = target.splitText(rs);
      if (re - rs < target.nodeValue.length) target.splitText(re - rs);
      var mk = el("mark", "anno-mark");
      mk.dataset.id = id;
      mk.title = "click to read / delete";
      target.parentNode.insertBefore(mk, target);
      mk.appendChild(target);
    }
  }

  function paint() {
    var marks = scope.querySelectorAll("mark.anno-mark");
    for (var i = 0; i < marks.length; i++) {
      var m = marks[i];
      m.replaceWith(document.createTextNode(m.textContent));
    }
    scope.normalize();
    for (var a = 0; a < today.length; a++) {
      var rec = today[a], o = offsetsOf(rec);
      if (!o) continue;
      wrapRange(o.start, o.end, rec.id);
    }
  }

  /* ---------- UI ---------- */
  var btn, panel, drawer, list;

  function build() {
    btn = el("button", "anno-btn", "\u270e Annotate");
    btn.type = "button";
    btn.style.display = "none";
    document.body.appendChild(btn);
    btn.addEventListener("mousedown", function (e) { e.preventDefault(); openPanel(); });

    panel = el("div", "anno-panel");
    /* Static markup only: no doc text or user input is interpolated into these
       strings. Every dynamic value below is written with textContent/value. */
    panel.innerHTML =
      '<div class="anno-hd">New note</div>' +
      '<div class="anno-quote"></div>' +
      '<textarea class="anno-note" rows="4" placeholder="your note..."></textarea>' +
      '<input class="anno-tags" placeholder="tags, comma separated">' +
      '<div class="anno-actions"><button type="button" class="anno-save">Save</button>' +
      '<button type="button" class="anno-cancel">Cancel</button></div>';
    panel.style.display = "none";
    document.body.appendChild(panel);
    panel.querySelector(".anno-cancel").addEventListener("click", closePanel);
    panel.querySelector(".anno-save").addEventListener("click", save);

    drawer = el("div", "anno-drawer");
    drawer.innerHTML = '<div class="anno-hd">Notes on this page ' +
      '<button type="button" class="anno-x">\u00d7</button></div><div class="anno-list"></div>';
    document.body.appendChild(drawer);
    list = drawer.querySelector(".anno-list");
    drawer.querySelector(".anno-x").addEventListener("click", function () { drawer.classList.remove("open"); });

    document.addEventListener("mouseup", onSelect);
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { closePanel(); drawer.classList.remove("open"); }
    });
    document.addEventListener("click", function (e) {
      var mk = e.target.closest && e.target.closest("mark.anno-mark");
      if (mk) { showOne(mk.dataset.id, mk.getBoundingClientRect()); }
    });
  }

  var pending = null;
  function onSelect() {
    if (panel.contains(document.activeElement) || drawer.contains(document.activeElement)) return;
    var s = window.getSelection();
    if (!s || s.isCollapsed || !scope.contains(s.anchorNode)) { btn.style.display = "none"; return; }
    var exact = s.toString().trim();
    if (exact.length < 4) { btn.style.display = "none"; return; }
    var r = s.getRangeAt(0).getBoundingClientRect();
    var pre = "", suf = "";
    try {
      var f = flat(scope), i = f.text.indexOf(exact);
      if (i >= 0) { pre = f.text.slice(Math.max(0, i - 40), i); suf = f.text.slice(i + exact.length, i + exact.length + 40); }
    } catch (err) { /* anchoring degrades to exact-only */ }
    pending = { exact: exact.slice(0, 4000), prefix: pre, suffix: suf };
    btn.style.display = "block";
    btn.style.left = Math.max(8, Math.min(r.left, window.innerWidth - 140)) + "px";
    btn.style.top = (r.top > 44 ? r.top - 38 : r.bottom + 8) + window.scrollY + "px";
    btn.style.position = "absolute";
  }

  function openPanel() {
    var q = panel.querySelector(".anno-quote");
    q.textContent = pending.exact.length > 220 ? pending.exact.slice(0, 217) + "..." : pending.exact;
    panel.querySelector(".anno-note").value = "";
    panel.querySelector(".anno-tags").value = "";
    panel.style.display = "block";
    var top = btn.offsetTop + 34;
    panel.style.left = Math.max(8, Math.min(btn.offsetLeft - 120, window.innerWidth - 340)) + "px";
    panel.style.top = top + "px";
    panel.querySelector(".anno-note").focus();
    btn.style.display = "none";
  }
  function closePanel() { panel.style.display = "none"; }

  function save() {
    if (!pending) return;
    var note = panel.querySelector(".anno-note").value.trim();
    var tags = panel.querySelector(".anno-tags").value.split(",")
      .map(function (t) { return t.trim().replace(/^#/, ""); })
      .filter(function (t) { return t.length; });
    var body = {
      doc: DOC, doc_path: PATH, exact: pending.exact,
      prefix: pending.prefix, suffix: pending.suffix, note: note, tags: tags
    };
    fetch(API, {
      method: "POST", headers: { "Content-Type": "application/json" },
      credentials: "same-origin", body: JSON.stringify(body)
    }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(function (rec) {
      today.push(rec);
      closePanel();
      window.getSelection().removeAllRanges();
      paint();
      renderList();
      toast("saved");
    }).catch(function (e) { toast("save failed: " + e.message); });
  }

  function remove(id) {
    fetch(API + "?doc=" + encodeURIComponent(DOC) + "&id=" + encodeURIComponent(id), {
      method: "DELETE", credentials: "same-origin"
    }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      today = today.filter(function (r0) { return r0.id !== id; });
      if (activeId === id) activeId = null;
      paint(); renderList(); toast("deleted");
    }).catch(function (e) { toast("delete failed: " + e.message); });
  }

  function showOne(id, rect) {
    var rec = today.filter(function (r) { return r.id === id; })[0];
    if (!rec) return;
    panel.querySelector(".anno-quote").textContent = rec.exact;
    panel.querySelector(".anno-note").value = rec.note || "";
    panel.querySelector(".anno-tags").value = (rec.tags || []).join(", ");
    var act = panel.querySelector(".anno-actions");
    act.innerHTML = '<button type="button" class="anno-save">Update</button>' +
      '<button type="button" class="anno-del">Delete</button>' +
      '<button type="button" class="anno-cancel">Close</button>';
    act.querySelector(".anno-cancel").addEventListener("click", closePanel);
    act.querySelector(".anno-del").addEventListener("click", function () { remove(rec.id); closePanel(); });
    act.querySelector(".anno-save").addEventListener("click", function () {
      var note = panel.querySelector(".anno-note").value;
      var tags = panel.querySelector(".anno-tags").value.split(",").map(function (t) { return t.trim().replace(/^#/, ""); }).filter(Boolean);
      removeThenAdd(rec, note, tags);
    });
    panel.style.display = "block";
    panel.style.left = Math.max(8, Math.min(rect.left, window.innerWidth - 340)) + "px";
    panel.style.top = (rect.bottom + window.scrollY + 6) + "px";
    pending = rec;
  }
  function removeThenAdd(rec, note, tags) {
    var body = { doc: DOC, doc_path: PATH, exact: rec.exact, prefix: rec.prefix || "",
                 suffix: rec.suffix || "", note: note, tags: tags };
    fetch(API + "?doc=" + encodeURIComponent(DOC) + "&id=" + encodeURIComponent(rec.id), {
      method: "DELETE", credentials: "same-origin"
    }).then(function () {
      return fetch(API, { method: "POST", headers: { "Content-Type": "application/json" },
                          credentials: "same-origin", body: JSON.stringify(body) });
    }).then(function (r) { return r.json(); }).then(function (nr) {
      today = today.filter(function (r0) { return r0.id !== rec.id; });
      today.push(nr); closePanel(); paint(); renderList(); toast("updated");
    }).catch(function (e) { toast("update failed: " + e.message); });
  }

  function renderList() {
    if (!today.length) { drawer.classList.remove("open"); return; }
    drawer.classList.add("open");
    list.textContent = "";
    today.slice().sort(function (a, b) { return (a.created || "").localeCompare(b.created || ""); })
      .forEach(function (rec) {
        var card = el("div", "anno-card");
        var q = el("div", "anno-cq", rec.exact.length > 120 ? rec.exact.slice(0, 117) + "..." : rec.exact);
        var n = el("div", "anno-cn", rec.note || "(no note)");
        var d = el("button", "anno-del2", "delete");
        d.type = "button";
        d.addEventListener("click", function () { remove(rec.id); });
        card.appendChild(q); card.appendChild(n); card.appendChild(d);
        card.addEventListener("click", function (e) {
          if (e.target === d) return;
          var o = offsetsOf(rec);
          if (o) { var m = scope.querySelector('mark.anno-mark[data-id="' + rec.id + '"]');
                   if (m) m.scrollIntoView({ block: "center", behavior: "smooth" }); }
          showOne(rec.id, card.getBoundingClientRect());
        });
        list.appendChild(card);
      });
  }

  function boot() {
    scope = document.getElementById("view-pane");
    if (!scope) return;
    fetch(API + "?doc=" + encodeURIComponent(DOC), { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : []; })
      .then(function (recs) { today = Array.isArray(recs) ? recs : []; paint(); renderList(); })
      .catch(function () { /* annotation is optional; never break the doc */ });
    build();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
