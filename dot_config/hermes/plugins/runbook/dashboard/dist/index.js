/**
 * Hermes Runbook — Dashboard Plugin
 *
 * Browsable index over every markdown doc this box produces. The document
 * list, tag taxonomy and markdown rendering all come from the plugin's
 * backend (/api/plugins/runbook/), which imports the standalone viewer's
 * own collect()/md_render so the two surfaces cannot drift.
 *
 * Plain IIFE, no build step. React and the fetch helper come from
 * window.__HERMES_PLUGIN_SDK__.
 */
(function () {
  "use strict";

  var SDK = window.__HERMES_PLUGIN_SDK__;
  if (!SDK || !window.__HERMES_PLUGINS__) return;

  var React = SDK.React;
  var h = React.createElement;
  var useState = SDK.hooks.useState;
  var useEffect = SDK.hooks.useEffect;
  var useMemo = SDK.hooks.useMemo;
  var fetchJSON = SDK.fetchJSON;

  var BASE = "/api/plugins/runbook";
  var ASSET_V = String(Date.now());

  /* The annotation client is the standalone viewer's own static/annot.js,
   * served by the plugin backend. One file, two surfaces, no second copy. */
  function ensureAnnoAssets() {
    if (document.getElementById("anno-client-js")) return;
    var css = document.createElement("link");
    css.id = "anno-client-css";
    css.rel = "stylesheet";
    css.href = BASE + "/annot.css?v=" + ASSET_V;
    document.head.appendChild(css);
    var js = document.createElement("script");
    js.id = "anno-client-js";
    js.src = BASE + "/annot.js?v=" + ASSET_V;
    document.head.appendChild(js);
  }

  function mountAnno(doc) {
    ensureAnnoAssets();
    var tries = 0;
    (function attempt() {
      if (window.Anno) {
        window.ANNO_CFG = {
          endpoint: BASE + "/annot",
          doc: doc.path,
          token: "",
          root: ".rb-doc",
        };
        try { window.Anno.unmount(); } catch (e) { /* stale mount */ }
        window.Anno.mount(window.ANNO_CFG);
        return;
      }
      if (tries++ < 60) setTimeout(attempt, 100);
    })();
  }

  function unmountAnno() {
    /* A throw from the shared client used to escape a React effect cleanup,
     * which blanked the whole tab when the document changed. Client faults must
     * never take the page down with them. */
    try {
      if (window.Anno) window.Anno.unmount();
    } catch (e) {
      if (window.console) console.warn("annotate: unmount failed", e);
    }
  }

  function AnnoButton(props) {
    var onState = useState(false);
    var on = onState[0], setOn = onState[1];
    return h(
      "button",
      {
        className: "rb-btn" + (on ? " rb-btn--on" : ""),
        title: "Highlight text or draw on the page",
        onClick: function () {
          if (!window.Anno) return;
          setOn(window.Anno.toggle());
        },
      },
      "📝 Notes"
    );
  }

  function Copilot(props) {
    var cur = props.doc;
    var models = cur.chat_models || ["Spark-RTN"];
    var modelState = useState(models[0]);
    var model = modelState[0], setModel = modelState[1];
    var msgsState = useState([]);
    var msgs = msgsState[0], setMsgs = msgsState[1];
    var inputState = useState("");
    var input = inputState[0], setInput = inputState[1];
    var busyState = useState(false);
    var busy = busyState[0], setBusy = busyState[1];

    function send() {
      var text = input.trim();
      if (!text || busy) return;
      var next = msgs.concat([{ role: "user", content: text }]);
      setMsgs(next.concat([{ role: "assistant", content: "" }]));
      setInput("");
      setBusy(true);

      fetch(BASE + "/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: cur.path, model: model, messages: next }),
      })
        .then(function (res) {
          if (!res.body || !res.body.getReader) return res.text();
          var reader = res.body.getReader();
          var dec = new TextDecoder();
          var buf = "";
          var acc = "";
          function pump() {
            return reader.read().then(function (step) {
              if (step.done) return null;
              buf += dec.decode(step.value, { stream: true });
              var lines = buf.split("\n");
              buf = lines.pop();
              lines.forEach(function (line) {
                if (line.indexOf("data:") !== 0) return;
                var raw = line.slice(5).trim();
                if (!raw || raw === "[DONE]") return;
                try {
                  var obj = JSON.parse(raw);
                  if (obj.error) acc += "\n\n**" + obj.error + "**";
                  else if (obj.choices && obj.choices[0] && obj.choices[0].delta) {
                    acc += obj.choices[0].delta.content || "";
                  }
                } catch (e) { /* partial frame, ignore */ }
              });
              setMsgs(function (prev) {
                var copy = prev.slice();
                copy[copy.length - 1] = { role: "assistant", content: acc };
                return copy;
              });
              return pump();
            });
          }
          return pump();
        })
        .catch(function (e) {
          setMsgs(function (prev) {
            var copy = prev.slice();
            copy[copy.length - 1] = { role: "assistant", content: "error: " + (e.message || e) };
            return copy;
          });
        })
        .finally(function () { setBusy(false); });
    }

    return h(
      "div",
      { className: "rb-copilot" },
      h(
        "div",
        { className: "rb-copilot-hd" },
        h("b", null, "Copilot"),
        h(
          "select",
          { value: model, onChange: function (e) { setModel(e.target.value); } },
          models.map(function (m) { return h("option", { key: m, value: m }, m); })
        ),
        h("span", { className: "rb-copilot-spacer" }),
        h("button", { className: "rb-btn", onClick: props.onClose }, "✕")
      ),
      h(
        "div",
        { className: "rb-copilot-log" },
        msgs.length
          ? msgs.map(function (m, i) {
              return h(
                "div",
                { key: i, className: "rb-msg rb-msg--" + m.role },
                m.content || (busy ? "…" : "")
              );
            })
          : h("div", { className: "rb-empty" }, "Ask about this document. It is sent as context.")
      ),
      h(
        "div",
        { className: "rb-copilot-in" },
        h("textarea", {
          value: input,
          rows: 2,
          placeholder: "Question, or ask for a rewrite…",
          onChange: function (e) { setInput(e.target.value); },
          onKeyDown: function (e) {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send();
          },
        }),
        h("button", { className: "rb-btn rb-btn--primary", disabled: busy, onClick: send },
          busy ? "…" : "Send")
      )
    );
  }

  function fmtDate(ts) {
    if (!ts) return "";
    var d = new Date(ts * 1000);
    return d.toLocaleString(undefined, {
      year: "numeric", month: "short", day: "numeric",
      hour: "2-digit", minute: "2-digit",
    });
  }

  function fmtBytes(n) {
    if (!n && n !== 0) return "";
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
    return (n / 1024 / 1024).toFixed(1) + " MB";
  }

  function shortPath(p) {
    var home = "/home/";
    if (p && p.indexOf(home) === 0) {
      var rest = p.slice(home.length);
      var slash = rest.indexOf("/");
      if (slash > -1) return "~/" + rest.slice(slash + 1);
    }
    return p || "";
  }

  // md_render drops YAML frontmatter, so a claim would be read without its
  // instrument and a note without its question. Three levels only:
  //   1. status is a chip on the meta line (it is the state of the note),
  //   2. the question / verdict is the lead paragraph of the document,
  //   3. everything else is behind one collapsed "fields" row.
  var REST_FIELDS = {
    claim: ["instrument", "population", "date", "claim_id"],
    note: ["grounds", "created", "note_id"],
  };

  function DocList(props) {
    var docs = props.docs;
    if (!docs.length) {
      return h("div", { className: "rb-empty" }, "No documents match.");
    }
    return h(
      "div",
      { className: "rb-list" },
      docs.map(function (d) {
        var active = props.current && props.current.path === d.path;
        return h(
          "button",
          {
            key: d.path,
            className: "rb-item" + (active ? " rb-item--active" : ""),
            onClick: function () { props.onOpen(d.path); },
            title: d.path,
          },
          h("div", { className: "rb-item-title" }, d.title || d.name),
          h(
            "div",
            { className: "rb-item-meta" },
            h("span", { className: "rb-src" }, d.source),
            h("span", null, fmtDate(d.mtime))
          )
        );
      })
    );
  }

  function RunbookPage() {
    var docsState = useState([]);
    var docs = docsState[0], setDocs = docsState[1];
    var tagsState = useState([]);
    var tags = tagsState[0], setTags = tagsState[1];
    var countState = useState(0);
    var total = countState[0], setTotal = countState[1];

    var queryState = useState("");
    var query = queryState[0], setQuery = queryState[1];
    var tagState = useState("");
    var tag = tagState[0], setTag = tagState[1];
    var sortState = useState("newest");
    var sort = sortState[0], setSort = sortState[1];
    // Source facet: the corpus holds day-to-day operations reports and the
    // personal atomic notes in one index. "atomic notes" is a reading mode, not
    // a second tab, so it is a filter over the same list rather than a new page.
    var sourceState = useState("");
    var source = sourceState[0], setSource = sourceState[1];
    var sourcesState = useState([]);
    var sources = sourcesState[0], setSources = sourcesState[1];
    // Tags are a power filter, not a first move: 18 pills cost 193px of the
    // sidebar before the first document. Collapsed by default.
    var tagsOpenState = useState(false);
    var tagsOpen = tagsOpenState[0], setTagsOpen = tagsOpenState[1];
    // Narrow screens get one pane at a time: the list, or the reader. CSS only
    // acts on this below 900px; desktop shows both and ignores the attribute.
    var mviewState = useState("list");
    var mview = mviewState[0], setMview = mviewState[1];

    var curState = useState(null);
    var cur = curState[0], setCur = curState[1];
    var modeState = useState("read");
    var mode = modeState[0], setMode = modeState[1];
    var draftState = useState("");
    var draft = draftState[0], setDraft = draftState[1];
    var statusState = useState("");
    var status = statusState[0], setStatus = statusState[1];
    var errState = useState("");
    var err = errState[0], setErr = errState[1];
    var loadingState = useState(true);
    var loading = loadingState[0], setLoading = loadingState[1];
    var copilotState = useState(false);
    var copilot = copilotState[0], setCopilot = copilotState[1];

    function loadIndex() {
      setLoading(true);
      fetchJSON(BASE + "/docs")
        .then(function (data) {
          setDocs(data.docs || []);
          setTags(data.tags || []);
          setSources(data.sources || []);
          setTotal(data.count || 0);
          setErr("");
          if (!cur && data.docs && data.docs.length) {
            openDoc(data.docs[0].path, true);
          }
        })
        .catch(function (e) { setErr(e.message || String(e)); })
        .finally(function () { setLoading(false); });
    }

    function openDoc(path, initial) {
      setStatus("loading…");
      fetchJSON(BASE + "/doc?p=" + encodeURIComponent(path))
        .then(function (data) {
          setCur(data);
          setDraft(data.markdown || "");
          setMode("read");
          setStatus("");
          setErr("");
          // On a phone the reader sits below the list and a scroll-to-doc hid
          // the list entirely, so one tap cost a scroll back. Switch panes
          // instead; the toolbar's ‹ button returns to the list. The document
          // auto-opened on first load must not do this — it would hide the list
          // before the reader ever chose anything.
          if (!initial) setMview("doc");
        })
        .catch(function (e) { setErr(e.message || String(e)); setStatus(""); });
    }

    function saveDoc() {
      if (!cur) return;
      setStatus("saving…");
      fetchJSON(BASE + "/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: cur.path, markdown: draft }),
      })
        .then(function () {
          setStatus("saved");
          openDoc(cur.path);
          loadIndex();
        })
        .catch(function (e) { setErr(e.message || String(e)); setStatus(""); });
    }

    useEffect(function () { loadIndex(); }, []);

    var visible = useMemo(function () {
      var q = query.trim().toLowerCase();
      var out = docs.filter(function (d) {
        if (source && d.source !== source) return false;
        if (tag && (d.tags || []).indexOf(tag) === -1) return false;
        if (!q) return true;
        return (
          String(d.title || "").toLowerCase().indexOf(q) > -1 ||
          String(d.name || "").toLowerCase().indexOf(q) > -1 ||
          String(d.path || "").toLowerCase().indexOf(q) > -1 ||
          (d.tags || []).some(function (t) { return t.indexOf(q) > -1; })
        );
      });
      if (sort === "az") {
        out = out.slice().sort(function (a, b) {
          return String(a.title || "").localeCompare(String(b.title || ""));
        });
      } else if (sort === "source") {
        out = out.slice().sort(function (a, b) {
          return (
            String(a.source || "").localeCompare(String(b.source || "")) ||
            String(a.title || "").localeCompare(String(b.title || ""))
          );
        });
      }
      return out;
    }, [docs, query, tag, sort, source]);

    // Markdown links inside a rendered doc point at the standalone viewer's
    // /doc?p=… routes, which do not exist in the dashboard. Keep them in-tab.
    function onContentClick(ev) {
      var t = ev.target;
      var wl = t && t.closest ? t.closest("[data-wl]") : null;
      if (wl) {
        ev.preventDefault();
        openDoc(wl.getAttribute("data-wl"));
        return;
      }
      var a = t && t.closest ? t.closest("a") : null;
      if (!a) return;
      var href = a.getAttribute("href") || "";
      if (href.indexOf("/doc?p=") === 0) {
        ev.preventDefault();
        openDoc(decodeURIComponent(href.slice("/doc?p=".length).split("&")[0]));
      } else if (href.indexOf("http") !== 0 && href.indexOf("#") !== 0 && /\.md($|#)/.test(href)) {
        ev.preventDefault();
        openDoc(href.split("#")[0]);
      }
    }

    // Nav names, not corpus names: the source list is "overnight run" and
    // "runbook + queue", which are accurate and useless as tab labels.
    var SOURCE_LABELS = {
      "": "All",
      "overnight run": "Reports",
      "atomic notes": "Notes",
      "claims": "Claims",
      "journal": "Journal",
      "notes": "Home",
      "lanes": "Lanes",
      "systems wiki": "Wiki",
      "spark benchmarks": "Bench",
      "runbook + queue": "Queue",
    };
    function sourceLabel(s) { return SOURCE_LABELS[s] || s; }

    var sidebar = h(
      "aside",
      { className: "rb-sidebar" },
      h(
        "div",
        { className: "rb-tabs" },
        [""].concat(sources).map(function (s) {
          var n = s ? docs.filter(function (d) { return d.source === s; }).length : total;
          return h(
            "button",
            {
              key: s || "all",
              className: "rb-tab" + (source === s ? " rb-tab--on" : ""),
              onClick: function () { setSource(s); },
              title: s ? s + " (" + n + ")" : "everything in the index",
            },
            sourceLabel(s),
            s ? h("span", { className: "rb-tab-n" }, n) : null
          );
        })
      ),
      h(
        "div",
        { className: "rb-controls" },
        h("input", {
          className: "rb-search",
          type: "search",
          placeholder: "Filter title, path, or tag…",
          value: query,
          onChange: function (e) { setQuery(e.target.value); },
        }),
        h(
          "select",
          {
            className: "rb-sort",
            value: sort,
            title: "Sort order",
            onChange: function (e) { setSort(e.target.value); },
          },
          h("option", { value: "newest" }, "Newest"),
          h("option", { value: "az" }, "A–Z"),
          h("option", { value: "source" }, "Source")
        )
      ),
      h(
        "div",
        { className: "rb-tagrow" },
        h(
          "button",
          {
            className: "rb-tagtoggle" + (tagsOpen || tag ? " rb-tagtoggle--on" : ""),
            onClick: function () { setTagsOpen(!tagsOpen); },
            title: "Filter by tag",
          },
          tag ? "#" + tag + " ✕" : "Tags",
          tag ? null : h("span", { className: "rb-tab-n" }, tags.length),
          h("span", { className: "rb-caret" }, tagsOpen || tag ? "▴" : "▾")
        ),
        tagsOpen || tag
          ? h(
              "div",
              { className: "rb-pills" },
              tags.slice(0, tag ? 40 : 18).map(function (pair) {
                return h(
                  "button",
                  {
                    key: pair[0],
                    className: "rb-pill" + (tag === pair[0] ? " rb-pill--on" : ""),
                    onClick: function () { setTag(tag === pair[0] ? "" : pair[0]); },
                  },
                  "#" + pair[0],
                  h("span", { className: "rb-pill-n" }, pair[1])
                );
              })
            )
          : null
      ),
      h(
        "div",
        { className: "rb-count" },
        visible.length + " of " + total + " documents" + (loading ? " · loading…" : "")
      ),
      h(DocList, { docs: visible, current: cur, onOpen: openDoc })
    );

    // Mermaid: md_render emits <pre class="mermaid"> for diagrams. The standalone
    // viewer ships no mermaid.js, so it shows the source in a styled box; here we go
    // one better and render SVG when the CDN is reachable, silently keeping the
    // styled source block when it is not (offline box).
    useEffect(
      function () {
        if (!cur || !cur.html) return undefined;
        var nodes = document.querySelectorAll(".rb-doc pre.mermaid");
        if (!nodes.length) return undefined;
        var alive = true;
        import("https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs")
          .then(function (mod) {
            if (!alive) return null;
            var mermaid = mod.default || mod;
            mermaid.initialize({
              startOnLoad: false,
              theme: "dark",
              securityLevel: "strict",
              fontFamily: "inherit",
            });
            return mermaid.run({ nodes: Array.prototype.slice.call(nodes) });
          })
          .catch(function () {
            /* offline: the styled source block stays readable */
          });
        return function () {
          alive = false;
        };
      },
      [cur && cur.path, cur && cur.html]
    );

    /* Annotations: mount the shared client after React has painted the doc.
     * mountAnno() waits for annot.js to load, so the first paint never blocks. */
    useEffect(
      function () {
        if (!cur || !cur.path || mode !== "read") return undefined;
        var alive = true;
        var t = setTimeout(function () { if (alive) mountAnno(cur); }, 0);
        return function () {
          alive = false;
          clearTimeout(t);
          unmountAnno();
        };
      },
      [cur && cur.path, mode]
    );

    var toolbar = h(
      "div",
      { className: "rb-toolbar" },
      h(
        "div",
        { className: "rb-titlebar" },
        h(
          "button",
          {
            className: "rb-back",
            title: "Back to the list",
            onClick: function () { setMview("list"); },
          },
          "‹"
        ),
        h("div", { className: "rb-title" }, cur ? cur.title : "Runbook")
      ),
      h(
        "div",
        { className: "rb-actions" },
        status ? h("span", { className: "rb-status" }, status) : null,
        cur
          ? h(AnnoButton, { doc: cur })
          : null,
        cur
          ? h(
              "button",
              {
                className: "rb-btn",
                onClick: function () { setCopilot(!copilot); },
              },
              "🤖 Copilot"
            )
          : null,
        cur
          ? h(
              "a",
              {
                className: "rb-btn",
                href: BASE + "/raw?p=" + encodeURIComponent(cur.path),
                target: "_blank",
                rel: "noreferrer",
              },
              "⬇️ Raw"
            )
          : null,
        cur
          ? h(
              "button",
              {
                className: "rb-btn",
                onClick: function () { setMode(mode === "edit" ? "read" : "edit"); },
              },
              mode === "edit" ? "Preview" : "Edit"
            )
          : null,
        mode === "edit"
          ? h("button", { className: "rb-btn rb-btn--primary", onClick: saveDoc }, "Save to disk")
          : null
      )
    );

    var fm = (cur && cur.frontmatter) || {};
    var kind = fm.claim_id ? "claim" : fm.note_id ? "note" : "";
    var leadKey = kind === "claim" ? "verdict" : "question";
    var leadText = kind ? fm[leadKey] || "" : "";
    var restPairs = (REST_FIELDS[kind] || [])
      .filter(function (k) { return fm[k]; })
      .map(function (k) { return [k, fm[k]]; });
    var backlinks = (cur && cur.edges && cur.edges.in) || [];

    var body = !cur
      ? h("div", { className: "rb-empty" }, loading ? "Loading…" : "Select a document.")
      : mode === "edit"
      ? h("textarea", {
          className: "rb-editor",
          value: draft,
          spellCheck: false,
          onChange: function (e) { setDraft(e.target.value); },
        })
      : h(
          "div",
          { className: "rb-docwrap" },
          leadText
            ? h(
                "div",
                { className: "rb-lead" },
                h("span", { className: "rb-k" }, leadKey),
                leadText
              )
            : null,
          h("div", {
            className: "rb-doc",
            onClick: onContentClick,
            // Safe by construction: `html` is produced server-side by
            // ~/projects/theseus-ops/tools/md_render.py, which html.escape()s the source
            // before emitting any tag, so no author-supplied markup executes.
            // Same renderer the standalone viewer serves.
            dangerouslySetInnerHTML: { __html: cur.html },
          }),
          backlinks.length
            ? h(
                "div",
                { className: "rb-backlinks" },
                h("span", { className: "rb-k" }, "linked from"),
                backlinks.map(function (it, i) {
                  return h(
                    "button",
                    {
                      key: i,
                      className: "rb-pill rb-pill--tiny",
                      title: it.path,
                      onClick: function () { openDoc(it.path); },
                    },
                    (it.label ? it.label + " · " : "") + (it.title || it.source)
                  );
                })
              )
            : null
        );

    var meta = cur
      ? h(
          "div",
          { className: "rb-meta" },
          fm.status
            ? h("span", { className: "rb-status rb-status--" + fm.status }, fm.status)
            : null,
          h("span", null, fmtDate(cur.mtime)),
          h("span", null, fmtBytes(cur.bytes)),
          h("code", { className: "rb-path" }, shortPath(cur.path)),
          restPairs.length
            ? h(
                "details",
                { className: "rb-fields" },
                h("summary", null, "fields"),
                h(
                  "div",
                  { className: "rb-props" },
                  restPairs.map(function (pair) {
                    return h(
                      "div",
                      { key: pair[0], className: "rb-prop" },
                      h("span", { className: "rb-k" }, pair[0]),
                      h("span", { className: "rb-v" }, pair[1])
                    );
                  })
                )
              )
            : null,
          (cur.tags || []).map(function (t) {
            return h(
              "button",
              {
                key: t,
                className: "rb-pill rb-pill--tiny",
                onClick: function () { setTag(t); setQuery(""); },
              },
              "#" + t
            );
          })
        )
      : null;

    return h(
      "div",
      { className: "rb-root", "data-mview": mview },
      sidebar,
      h(
        "section",
        { className: "rb-main" },
        toolbar,
        meta,
        err ? h("div", { className: "rb-error" }, err) : null,
        h(
          "div",
          { className: "rb-stage" },
          body,
          copilot && cur
            ? h(Copilot, { doc: cur, key: cur.path, onClose: function () { setCopilot(false); } })
            : null
        )
      )
    );
  }

  window.__HERMES_PLUGINS__.register("runbook", RunbookPage);
})();
