import pathlib
p = pathlib.Path("/home/jamesontb/overnight/tools/static/annot.js")
s = p.read_text()
orig = s

# default tool is the pen
s = s.replace('    mode: "text",          // text | ink', '    mode: "ink",           // ink (pen) | text (highlight)')
s = s.replace('      setMode("text");\n      applyTextMarks();', '      setMode("ink");\n      applyTextMarks();')

# tray: colours + pen/text/notes/clear/close
t_start = s.index("    var bText = btn(")
t_end = s.index("    document.body.appendChild(t);", t_start)
TRAY_NEW = '''    function swatch(name) {
      var b = el("button", "");
      b.type = "button";
      b.title = name;
      b.dataset.color = name;
      b.style.cssText = "width:26px;height:26px;border-radius:50%;border:2px solid " +
        (name === (state.penColor || "yellow") ? "#e6edf3" : "transparent") +
        ";background:" + COLORS[name] + ";cursor:pointer;padding:0;";
      b.onclick = function () {
        state.penColor = name;
        Array.prototype.forEach.call(t.querySelectorAll("button[data-color]"), function (c) {
          c.style.borderColor = c === b ? "#e6edf3" : "transparent";
        });
      };
      return b;
    }

    var bPen = btn("🖊 Pen", "draw with the pen", function () { setMode("ink"); });
    var bText = btn("✍️ Text", "select text to highlight", function () { setMode("text"); });
    var bList = btn("📝 Notes", "all marks on this document", function () { toggleDrawer(); });
    var bClear = btn("🗑", "clear every mark on this document", function () { clearAll(); });
    var bOut = btn("✕", "leave annotate mode", function () { Anno.disable(); });
    bPen.dataset.mode = "ink";
    bText.dataset.mode = "text";
    t.appendChild(bPen);
    t.appendChild(bText);
    t.appendChild(el("span", "anno-tray-sep")).style.cssText = "width:1px;background:#30363d;margin:0 2px;";
    ["yellow", "green", "blue", "pink"].forEach(function (c) { t.appendChild(swatch(c)); });
    t.appendChild(bList);
    t.appendChild(bClear);
    t.appendChild(bOut);
'''
s = s[:t_start] + TRAY_NEW + s[t_end:]

# clear-all helper, before the tray function
anchor = "  function markTray() {"
CLEAR = '''  function clearAll() {
    if (!window.confirm("Clear every mark on this document?")) return;
    api("", { method: "POST", body: { path: DOC, op: "clear" } })
      .then(function (res) {
        state.items = res.items || [];
        applyTextMarks();
        scheduleDraw();
        refreshDrawer();
        toast("cleared");
      })
      .catch(function (e) { toast("clear failed: " + e.message); });
  }

'''
s = s.replace(anchor, CLEAR + anchor, 1)

# jumpTo: page-space ink scrolls to the stroke itself
old_jump = s[s.index("  function jumpTo(item) {"):s.index("  function removeItem(id) {")]
NEW_JUMP = '''  function jumpTo(item) {
    if (item.kind === "ink") {
      var r = docRect();
      if (r && item.points && item.points.length) {
        var target = r.top + item.points[0][1] * r.height - window.innerHeight / 2;
        window.scrollBy({ top: target, behavior: "smooth" });
        return;
      }
      var blk = blockFor(item.block_key || "");
      if (blk) blk.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    var mark = state.root && state.root.querySelector('mark[data-anno-id="' + item.id + '"]');
    if (mark) { mark.scrollIntoView({ behavior: "smooth", block: "center" }); return; }
    if (item.heading) {
      var heads = state.root.querySelectorAll("h1,h2,h3,h4,h5,h6");
      for (var i = 0; i < heads.length; i++) {
        if (normWs(heads[i].textContent) === normWs(item.heading)) {
          heads[i].scrollIntoView({ behavior: "smooth", block: "start" });
          return;
        }
      }
    }
    toast("that text is no longer in the document");
  }

'''
s = s.replace(old_jump, NEW_JUMP)

# unmount/disable cleanup
s = s.replace('      document.body.classList.remove("anno-inking");', '      document.body.classList.remove("anno-pen");')
s = s.replace('      document.body.classList.remove("anno-inking");\n      var t = document.getElementById("anno-tray");',
              '      document.body.classList.remove("anno-pen");\n      var t = document.getElementById("anno-tray");')

p.write_text(s)
print("changed:", s != orig, len(s))
