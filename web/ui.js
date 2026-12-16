/* Inkwell web journal (shared by the Python, Rust and TypeScript builds).
 * Michael L. McKnight (ML), ML Innovations Research Lab - contributor: Korg (AI assistant) - MIT
 *
 * Opt-in cadence sensing: when the user turns it on, this page counts key timing in memory
 * (when a key was pressed, and whether it was a correction). It never records which key.
 * On submit it sends four aggregate numbers and resets. Nothing else leaves the text box.
 */
(function () {
  "use strict";
  var MODES = { mirror: "Mirror", feynman: "Feynman", flesh_out: "Flesh-Out" };
  var BURST_PAUSE_MS = 2500;

  function serverBackend() {
    function call(path, body) {
      var opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Inkwell": "1" }, body: JSON.stringify(body) };
      return fetch(path, opts).then(function (r) {
        return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || ("HTTP " + r.status)); return j; });
      });
    }
    return {
      state: function () { return call("/api/state"); },
      turn: function (text, signals) { return call("/api/turn", { text: text, signals: signals }); },
      setMode: function (m) { return call("/api/mode", { mode: m }); },
      setSetting: function (k, v) { return call("/api/settings", { key: k, value: v }); },
      setWindow: function (w) { return call("/api/window", { window: w }); },
      save: function () { return call("/api/save", {}); },
      newSession: function (m) { return call("/api/new", { mode: m }); },
      openSession: function (id) { return call("/api/open", { id: id }); },
      sessions: function () { return call("/api/sessions"); },
      map: function () { return call("/api/map"); },
      analytics: function () { return call("/api/analytics"); },
      exportFile: function (fmt) { return call("/api/export?format=" + encodeURIComponent(fmt)); }
    };
  }

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function Meter() { this.reset(); }
  Meter.prototype.reset = function () { this.prompt = performance.now(); this.first = -1; this.last = -1; this.keys = 0; this.deletes = 0; this.bursts = 0; };
  Meter.prototype.key = function (correction) {
    var t = performance.now();
    if (this.first < 0) this.first = t; else if (t - this.last > BURST_PAUSE_MS) this.bursts++;
    this.last = t; this.keys++; if (correction) this.deletes++;
  };
  Meter.prototype.finish = function (words) {
    var t = performance.now();
    if (this.first < 0) return { pause_before_start_ms: Math.round(t - this.prompt), typing_wpm: 0, edit_ratio_pct: 0, burst_pause_count: 0 };
    var span = Math.max(1, t - this.first);
    return { pause_before_start_ms: Math.round(this.first - this.prompt), typing_wpm: Math.floor(words * 60000 / span),
             edit_ratio_pct: this.keys ? Math.floor(this.deletes * 100 / this.keys) : 0, burst_pause_count: this.bursts };
  };

  function windowLabel(w) { return w === "open" ? "this whole session" : w === "1000" ? "1,000 words" : w + " words"; }

  function download(name, mime, text) {
    var a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: mime }));
    a.download = name; document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }

  function start(backend) {
    var $ = function (id) { return document.getElementById(id); };
    var journal = $("journal"), entry = $("entry"), status = $("status"), panel = $("panel");
    var state = null, meter = new Meter(), busy = false;

    function setStatus(text) { status.textContent = text; }
    function badgeText(b) {
      return "What Inkwell noticed: " + Math.floor(b.pause_before_start_ms / 1000) + "s before you started, " + b.typing_wpm +
        " wpm, " + b.edit_ratio_pct + "% corrections, " + b.burst_pause_count + " long pauses, length " + b.length_vs_usual_pct +
        "% of usual (" + b.state.toLowerCase() + ")";
    }
    function addTurn(t) {
      journal.appendChild(el("p", "you", t.text));
      if (t.badge) journal.appendChild(el("div", "badge", badgeText(t.badge)));
      journal.appendChild(el("p", "ink", t.reply));
    }
    function render() {
      journal.textContent = "";
      journal.appendChild(el("p", "ink", state.session.opener));
      state.session.entries.forEach(function (e) {
        if (e.kind === "mode") journal.appendChild(el("div", "modechange", "Switched to " + MODES[e.mode] + " mode"));
        else if (e.kind === "window") journal.appendChild(el("div", "modechange", "Now looking at " + windowLabel(e.window)));
        else addTurn(e);
      });
      $("mode").value = state.session.mode;
      $("insightsBtn").hidden = !state.settings.analytics_mode;
      var resume = $("resume"); resume.textContent = ""; resume.hidden = true;
      if (state.session.entries.length === 0 && state.unfinished && state.unfinished.length) {
        var u = state.unfinished[0];
        resume.appendChild(document.createTextNode("You have an unfinished entry (" + u.turns + " entries" + (u.preview ? ": \u201c" + u.preview + "\u2026\u201d" : "") + "). "));
        var b = el("button", "", "Continue it"); b.onclick = function () { backend.openSession(u.id).then(load); };
        var n = el("button", "", "Start fresh"); n.onclick = function () { resume.hidden = true; };
        resume.appendChild(b); resume.appendChild(n); resume.hidden = false;
      }
      window.scrollTo(0, document.body.scrollHeight);
      meter.reset();
    }
    function load() { return backend.state().then(function (s) { state = s; render(); setStatus(s.settings.auto_save_journal ? "Autosave is on" : "Autosave is off - use Save or Ctrl+S"); }); }

    function submit() {
      var text = entry.value.trim();
      if (!text || busy) return;
      busy = true;
      var signals = state.settings.cadence_sensing ? meter.finish(text.split(/\s+/).length) : null;
      backend.turn(text, signals).then(function (r) {
        entry.value = "";
        $("resume").hidden = true;
        addTurn({ text: text, reply: r.reply, badge: r.badge });
        state.session.entries.push({ kind: "turn", text: text, reply: r.reply, badge: r.badge });
        setStatus(state.settings.auto_save_journal ? "Autosaved" : "Not saved yet - Save or Ctrl+S");
        window.scrollTo(0, document.body.scrollHeight);
      }).catch(function (e) { setStatus("Could not reach Inkwell: " + e.message + ". Your text is still in the box."); })
        .then(function () { busy = false; meter.reset(); entry.focus(); });
    }
    function save() {
      return backend.save().then(function (r) {
        if (r.download) download(r.download.name, r.download.mime, r.download.text);
        setStatus(r.message || "Saved. Keep writing whenever you like.");
      })
        .catch(function (e) { setStatus("Save failed: " + e.message); });
    }

    entry.addEventListener("keydown", function (ev) {
      if ((ev.ctrlKey || ev.metaKey) && (ev.key === "s" || ev.key === "S")) { ev.preventDefault(); save(); return; }
      if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); submit(); return; }
      if (!state || !state.settings.cadence_sensing || ev.ctrlKey || ev.metaKey || ev.altKey) return;
      if (ev.key === "Backspace" || ev.key === "Delete") meter.key(true);
      else if (ev.key.length === 1) meter.key(false);
    });
    document.addEventListener("keydown", function (ev) {
      if ((ev.ctrlKey || ev.metaKey) && (ev.key === "s" || ev.key === "S") && ev.target !== entry) { ev.preventDefault(); save(); }
      if (ev.key === "Escape") panel.hidden = true;
    });
    $("composer").addEventListener("submit", function (ev) { ev.preventDefault(); submit(); });
    $("save").onclick = save;
    $("mode").onchange = function () {
      var m = $("mode").value;
      backend.setMode(m).then(function (r) {
        journal.appendChild(el("div", "modechange", "Switched to " + MODES[m] + " mode"));
        journal.appendChild(el("p", "ink", r.opener));
        state.session.mode = m; state.session.entries.push({ kind: "mode", mode: m });
        window.scrollTo(0, document.body.scrollHeight); entry.focus();
      });
    };
    $("closePanel").onclick = function () { panel.hidden = true; entry.focus(); };
    Array.prototype.forEach.call(document.querySelectorAll("[data-panel]"), function (b) {
      b.onclick = function () { openPanel(b.getAttribute("data-panel")); };
    });

    function list(parent, title, items) {
      parent.appendChild(el("h3", "", title));
      var ul = el("ul");
      (items.length ? items : ["(none yet)"]).forEach(function (i) { ul.appendChild(el("li", "", i)); });
      parent.appendChild(ul);
    }
    function table(parent, cols, rows) {
      var t = el("table"), tr = el("tr");
      cols.forEach(function (c) { tr.appendChild(el("th", "", c[1])); }); t.appendChild(tr);
      rows.forEach(function (r) { var row = el("tr"); cols.forEach(function (c) { row.appendChild(el("td", "", String(r[c[0]]))); }); t.appendChild(row); });
      parent.appendChild(t);
    }
    function openPanel(name) {
      var body = $("panelBody"); body.textContent = ""; panel.hidden = false;
      var title = $("panelTitle");
      if (name === "settings") {
        title.textContent = "Settings";
        body.appendChild(el("p", "", "Everything stays on this computer. Nothing is sent anywhere."));
        Object.keys(state.labels).forEach(function (k) {
          var box = el("div", "setting"), lab = el("label"), cb = document.createElement("input");
          cb.type = "checkbox"; cb.checked = !!state.settings[k];
          cb.onchange = function () { backend.setSetting(k, cb.checked).then(function () { state.settings[k] = cb.checked; $("insightsBtn").hidden = !state.settings.analytics_mode; meter.reset(); }); };
          lab.appendChild(cb); lab.appendChild(document.createTextNode(state.labels[k]));
          box.appendChild(lab); box.appendChild(el("p", "", state.help[k])); body.appendChild(box);
        });
        if (state.window && backend.setWindow) {
          var wbox = el("div", "setting"), wlab = el("label"), sel = document.createElement("select");
          Object.keys(state.window.choices).forEach(function (k) {
            var o = document.createElement("option"); o.value = k; o.textContent = state.window.choices[k]; sel.appendChild(o);
          });
          sel.value = state.window.value;
          sel.onchange = function () {
            var w = sel.value;
            backend.setWindow(w).then(function () {
              state.window.value = w; state.window["default"] = w;
              if (state.session.entries.length) {
                journal.appendChild(el("div", "modechange", "Now looking at " + windowLabel(w)));
                state.session.entries.push({ kind: "window", window: w });
              }
              setStatus("Inkwell now looks at " + windowLabel(w) + ". Your journal still keeps every word.");
            }).catch(function (e) { setStatus("Could not change that: " + e.message); });
          };
          wlab.appendChild(document.createTextNode(state.window.label + " "));
          wlab.appendChild(sel);
          wbox.appendChild(wlab); wbox.appendChild(el("p", "", state.window.help)); body.appendChild(wbox);
        }
      } else if (name === "map") {
        title.textContent = "Reflection Map";
        backend.map().then(function (m) {
          body.appendChild(el("p", "", "Drawn only from what you wrote" + (m.window ? ", looking at " + windowLabel(m.window) : "") + "."));
          list(body, "What you kept coming back to", m.top_concepts.map(function (c) { return c.concept + " (" + c.turns + " entries)"; }));
          list(body, "Threads you left open", m.unresolved_threads.map(function (c) { return c.concept; }));
          list(body, "Where you hedged", m.hedged_claims);
          list(body, "Where you spoke in absolutes", m.absolute_claims);
          list(body, "Questions you asked yourself", m.questions_you_asked);
        });
      } else if (name === "insights") {
        title.textContent = "Session insights";
        backend.analytics().then(function (a) {
          var s = a.summary;
          body.appendChild(el("p", "", s.turns + " entries, " + s.words + " words, " + s.unique_concepts + " ideas. " + s.revisit_rate_pct +
            "% of mentions returned to an earlier idea. Hedging per 100 words: " + s.hedges_per_100_words_first_half + " early, " +
            s.hedges_per_100_words_second_half + " later. Open threads: " + s.open_threads + "."));
          if (state.settings.cadence_sensing) {
            table(body, [["state", "Rhythm"], ["n", "Entries"]], Object.keys(s.cadence_counts).map(function (k) { return { state: k.toLowerCase(), n: s.cadence_counts[k] }; }));
          }
          body.appendChild(el("h3", "", "Which questions drew you out"));
          table(body, [["family", "Kind of question"], ["uses", "Asked"], ["avg_next_words", "Avg words next"], ["stall_rate_pct", "Stalls %"]], a.families);
          var c = el("button", "", "Download CSV"); c.onclick = function () { backend.exportFile("csv").then(function (f) { download(f.name, f.mime, f.text); }); };
          body.appendChild(c);
        });
      } else if (name === "sessions") {
        title.textContent = "Sessions";
        var nb = el("button", "", "Start a new session"); nb.onclick = function () { backend.newSession($("mode").value).then(function () { panel.hidden = true; return load(); }); };
        body.appendChild(nb);
        ["md", "json"].forEach(function (fmt) {
          var b = el("button", "", fmt === "md" ? "Download as Markdown" : "Download as JSON");
          b.onclick = function () { backend.exportFile(fmt).then(function (f) { download(f.name, f.mime, f.text); }); };
          body.appendChild(document.createTextNode(" ")); body.appendChild(b);
        });
        if (backend.importFile) {
          var pick = el("input"); pick.type = "file"; pick.accept = ".json,application/json"; pick.hidden = true;
          pick.onchange = function () {
            var f = pick.files && pick.files[0]; if (!f) return;
            f.text().then(function (txt) { return backend.importFile(txt); })
              .then(function () { panel.hidden = true; return load(); })
              .catch(function (e) { setStatus("Could not open that file: " + e.message); });
          };
          var ob = el("button", "", "Open a saved file"); ob.onclick = function () { pick.click(); };
          body.appendChild(document.createTextNode(" ")); body.appendChild(ob); body.appendChild(pick);
        }
        backend.sessions().then(function (r) {
          body.appendChild(el("h3", "", "Saved sessions"));
          if (!r.sessions.length) body.appendChild(el("p", "", "Nothing saved yet."));
          r.sessions.forEach(function (s) {
            var row = el("div", "session-row"), info = el("div");
            info.appendChild(document.createTextNode(s.preview || "(empty)"));
            info.appendChild(el("small", "", s.updated.slice(0, 16).replace("T", " ") + " - " + s.turns + " entries - " + MODES[s.mode] + (s.status === "open" ? " - unfinished" : "")));
            var b = el("button", "", "Continue"); b.onclick = function () { backend.openSession(s.id).then(function () { panel.hidden = true; return load(); }); };
            row.appendChild(info); row.appendChild(b); body.appendChild(row);
          });
        });
      } else {
        title.textContent = "Help";
        [["Write", "Type whatever is on your mind and press Enter. Inkwell asks back using only your own words. It won't give advice or opinions."],
         ["Save anytime", "Press Save or Ctrl+S. Saving never ends your session. With autosave on, every reply is saved too."],
         ["Modes", "Mirror reflects your words back. Feynman helps you test how well you can explain something. Flesh-Out helps an idea grow."],
         ["Map", "Shows what you kept coming back to, threads you left open, where you hedged, and questions you asked yourself."],
         ["How far back", "In Settings, choose whether Inkwell looks at your last 300 words, your last 1,000 (the default), or this whole session. Your journal always keeps everything."],
         ["Privacy", "Inkwell runs only on this computer. Typing-rhythm sensing and insights are off unless you turn them on."]
        ].forEach(function (p) { body.appendChild(el("h3", "", p[0])); body.appendChild(el("p", "", p[1])); });
      }
    }

    load().then(function () { entry.focus(); }).catch(function (e) { setStatus("Could not start: " + e.message); });
  }

  window.InkwellUI = { start: start, serverBackend: serverBackend, Meter: Meter };
})();
