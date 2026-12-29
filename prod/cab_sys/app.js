/* CAB · cc.cab · host page: which file, pin, the desk "active" message. */
(function () {
  "use strict";
  var app = document.getElementById("app");
  var statusEl = document.getElementById("status");
  var pathEl = document.getElementById("wherePath");
  var pinEl = document.getElementById("pin");
  var capEl = document.getElementById("capTitle");
  var state = { cid: "", selected: "" };
  var cab = { open: false, rel: "", data: null, dirty: false, draft: null, house: "io", folds: {}, focus: "" };
  var where = null;
  var pinned = false;
  /* DOCKED 20261119: in the Surface's side dock the header is not a window grip (the dock can't be dragged) */
  if (document.documentElement.hasAttribute("data-cab-dock")) {
    var capHead = document.querySelector("header[data-deck-chrome]");
    if (capHead) { capHead.removeAttribute("data-deck-drag"); capHead.removeAttribute("data-deck-drag-root"); }
  }

  function say(msg, bad, inline) {
    statusEl.textContent = msg || "";
    statusEl.classList.toggle("bad", !!bad);
    /* A refused save has its own persistent inline alert; show that message only there. */
    if (inline) {
      if (window.CabLux && window.CabLux.clearToasts) window.CabLux.clearToasts();
      return;
    }
    /* CAB_LUX 20261227: messages ride the standardized top-center Rosewood toast. */
    if (msg && window.CabLux) window.CabLux.toast(msg, bad ? "warn" : "success");
  }
  function api(path, opts) {
    return fetch(path, opts || {}).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok && j && j.ok) return { ok: false, error: j.error || "the save was refused" };
        return j;
      }).catch(function () { return { ok: false, error: "bad reply" }; });
    });
  }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  var panel = window.CabPanel({
    state: state, cab: cab, el: el, say: say, api: api, render: render, where: function () { return where; },
    formDirty: function () { return cabinetFormDirty(); },
    formGuard: function (next, force) { return formGuard(next, force); }
  });
  /* WORDHELPER 20261112: the strip lives outside #app so a cabinet repaint never wipes what you're typing. */
  var helper = window.CabHelper ? window.CabHelper({
    cab: cab, el: el, api: api, render: render,
    where: function () { return where; },
    save: function () { return panel.saveCab(); }
  }) : null;

  function render() {
    draw();
    if (helper) helper.paint();
    reportDirty();
    releaseHeldDeskSoon(); /* SIDECAB_UNSAVED 20261228: a save, confirm or cancel may have settled the edit */
  }

  /* CAB_HEADER 20261213: one title. Docked, the Surface's dock bar shows it (the slim header is hidden);
     popped out, this window's own header shows "sideCAB · name". The full path and house ride in the tooltip. */
  var docked = document.documentElement.hasAttribute("data-cab-dock");
  var lastTitle = null;
  function announce() {
    var name = where ? ((cab.data && cab.data.title) || where.name) : "";
    var tip = where ? (where.kind === "rosedoc" ? "ROSEDOC" : where.kind === "md" ? "MD" : "FILE") + " · " + where.connector + " · " + where.path : "";
    capEl.textContent = name ? "sideCAB · " + name : "sideCAB";
    document.title = capEl.textContent;
    capEl.title = tip;
    var key = name + "|" + tip;
    if (!docked || key === lastTitle) return;
    lastTitle = key;
    try { window.parent.postMessage({ desk: "cc.cab", t: "title", title: name ? "sideCAB · " + name : "sideCAB", tip: tip }, "*"); } catch (e) {}
  }

  /* DEVOPS_PORT 20261213: a repaint (the cabinet arriving, a 15s refresh, a save) never steals the box she is
     typing in. The focused [data-slot] input and its caret come back after the redraw, so CU loads its threads
     and tags on open even while FROM has focus (DevOps held the render instead and showed "0 tags"). */
  var heldSlot = null; /* {slot, caret}: the box a repaint took away while the cabinet was (re)loading */
  document.addEventListener("focusin", function (e) {
    if (heldSlot && !(e.target && e.target.getAttribute && e.target.getAttribute("data-slot") === heldSlot.slot)) heldSlot = null;
  });
  function draw() {
    var act = document.activeElement;
    var slotName = act && app.contains(act) && act.getAttribute ? act.getAttribute("data-slot") : "";
    var held = slotName
      ? { slot: slotName, caret: typeof act.selectionStart === "number" ? [act.selectionStart, act.selectionEnd] : null }
      : (!act || act === document.body ? heldSlot : null);
    var asked = cab.focus;
    paint();
    heldSlot = null;
    if (!held || asked) return;
    var back = app.querySelector('[data-slot="' + held.slot + '"]');
    if (!back) { heldSlot = held; return; } /* not painted yet (cabinet still loading): bring it back next paint */
    if (back === document.activeElement) return;
    try {
      back.focus();
      if (held.caret && back.setSelectionRange && back.value.length >= held.caret[1]) back.setSelectionRange(held.caret[0], held.caret[1]);
    } catch (e) {}
  }

  function paint() {
    announce();
    app.textContent = "";
    if (!where) {
      app.appendChild(el("p", "empty", "Open a file to see its cabinet."));
      return;
    }
    if (where.kind === "md") {
      var box = el("div", "loose");
      box.appendChild(el("p", "", "This page is a loose .md, so it has no cabinet yet. File it to turn it into a rosedoc beside it (the .md moves inside)."));
      var go = el("button", "", "File it");
      go.type = "button";
      go.addEventListener("click", fileIt);
      box.appendChild(go);
      app.appendChild(box);
      return;
    }
    if (where.kind !== "rosedoc") {
      app.appendChild(el("p", "empty", "Only rosedocs and .md pages have cabinets."));
      return;
    }
    if (!cab.data) return;
    if (!cab.open) {
      var show = el("button", "ghost", "Show cabinet");
      show.type = "button";
      show.addEventListener("click", function () { cab.open = true; render(); });
      app.appendChild(show);
      return;
    }
    app.appendChild(panel.paintCab());
  }

  /* SIDECAB_UNSAVED 20261228: a desk selection (a clear or a switch to another item) must never throw away
     text she typed into sideCAB but has not confirmed yet. cab.dirty only turns on once a change is filed,
     so an open edit form (meta / stamp dialog, note slip, TPS event, CU loom, word helper) is checked too. */
  function txt(v) { return v == null ? "" : String(v); }
  function sameValue(a, b) {
    if (typeof a === "boolean" || typeof b === "boolean") return !!a === !!b;
    return txt(a) === txt(b);
  }
  function helperHasTyped() {
    if (ignoreHelper) return false;
    if (helper && helper.hasUnsaved && helper.hasUnsaved()) return true;
    var root = document.getElementById("helper");
    if (!root || root.hidden) return false;
    var boxes = root.querySelectorAll("textarea, .wh-slots input");
    for (var i = 0; i < boxes.length; i++) if (String(boxes[i].value || "").trim()) return true;
    return !!root.querySelector(".wh-plan, .wh-prop"); /* a proposal waiting for Apply or Discard */
  }
  function openFormHasChanges() {
    var ui = cab.ui, dr = cab.draft, data = cab.data;
    if (!data) return false;
    if (ui && ui.dlg && dr) {
      if (ui.dlg.kind === "meta") {
        var f = dr.field || {};
        var was = f.edit >= 0 ? (((data[ui.dlg.house] || {}).fields || [])[f.edit] || null) : null;
        if (!was) { if (txt(f.label).trim() || txt(f.value).trim() || f.value === true) return true; }
        else if (!sameValue(f.label || "", was.label || "") || !sameValue(f.value, was.value) ||
                 (f.type || "input") !== (was.type || "input")) return true;
      } else if (ui.dlg.kind === "stamp") {
        var s = dr.stamp || {};
        var prev = s.edit >= 0 ? (((data.tps || {}).stamps || [])[s.edit] || null) : null;
        if (!prev) {
          /* a new stamp starts at "now" (minute precision) and grain day */
          if (txt(s.title).trim() || (s.grain || "day") !== "day") return true;
          if (s.at && Math.abs(unixToMinute(s.at) - unixToMinute(Date.now() / 1000)) > 1) return true;
        }
        else if (txt(s.title) !== txt(prev.title) || txt(s.grain || "day") !== txt(prev.grain || "day") ||
                 unixToMinute(s.at) !== unixToMinute(prev.at)) return true;
      }
    }
    if (ui && ui.note && dr && dr.note) {
      var n = dr.note, o = n.edit && typeof n.edit === "object" ? n.edit : null;
      if (!o) {
        if ([n.title, n.classification, n.body, n.pins, n.threads, n.on].some(function (v) { return txt(v).trim(); })) return true;
      } else {
        var oPins = (o.pins || []).join(", ");
        var oThreads = (o.threads || []).map(function (t) { return (t.rel || "") + " " + (t.word || ""); }).join("\n");
        if (txt(n.title) !== txt(o.title) || txt(n.classification) !== txt(o.classification) || txt(n.body) !== txt(o.body) ||
            txt(n.on) !== txt(o.on) || txt(n.pins) !== oPins || txt(n.threads) !== oThreads) return true;
      }
    }
    if (ui && ui.era) {
      var e = ui.era, oe = null;
      if (e.edit) (cab.eras || []).forEach(function (x) { if (x.id === e.edit) oe = x; });
      if (!oe) { if ([e.title, e.code, e.perspective, e.body].some(function (v) { return txt(v).trim(); })) return true; }
      else if (txt(e.title) !== txt(oe.title) || txt(e.code) !== txt(oe.code) ||
               txt(e.perspective) !== txt(oe.perspective) || txt(e.body) !== txt(oe.body)) return true;
    }
    if (dr && dr.loom && [dr.loom.from, dr.loom.rel, dr.loom.to].some(function (v) { return txt(v).trim(); })) return true;
    return helperHasTyped();
  }
  function unixToMinute(ts) { var n = Number(ts); return isNaN(n) ? 0 : Math.floor(n / 60); }
  function cabinetFormDirty() {
    try {
      var u = cab.ui;
      if (cab.pendingEvent) return true;
      /* helperHasTyped is separate: typing in the helper must not block opening a cabinet field. */
      ignoreHelper = true;
      try { return openFormHasChanges(); } finally { ignoreHelper = false; }
    } catch (e) { return true; }
  }
  var ignoreHelper = false;

  function hasUnsavedEdits() {
    if (cab.dirty || cab.saving || cab.pendingEvent) return true;
    try { return openFormHasChanges(); } catch (e) { return true; } /* unsure: keep her text */
  }

  var unsavedDialog = null;
  function askDiscard(next) {
    if (unsavedDialog) return;
    var back = document.activeElement;
    var d = el("dialog", "rw-dialog cab-unsaved");
    d.id = "cabUnsaved";
    d.setAttribute("aria-labelledby", "cabUnsavedTitle");
    var h = el("h3", "rw-dialog-title", "Leave unsaved changes?");
    h.id = "cabUnsavedTitle";
    d.appendChild(h);
    d.appendChild(el("p", "", "What you typed in this cabinet hasn't been saved. Keep editing to save or copy it, or discard it."));
    var row = el("div", "rw-dialog-row");
    var keep = el("button", "rw-btn-primary", "Keep editing");
    var drop = el("button", "rw-btn-quiet", "Discard changes");
    keep.type = drop.type = "button";
    function finish(discard) {
      if (!unsavedDialog) return;
      unsavedDialog = null;
      if (d.open) d.close();
      d.remove();
      if (discard) next();
      else if (back && back.isConnected && back.focus) back.focus();
      reportDirty();
    }
    keep.addEventListener("click", function () { finish(false); });
    drop.addEventListener("click", function () { finish(true); });
    d.addEventListener("cancel", function (e) { e.preventDefault(); finish(false); });
    d.addEventListener("keydown", function (e) { e.stopPropagation(); });
    row.appendChild(drop);
    row.appendChild(keep);
    d.appendChild(row);
    document.body.appendChild(d);
    unsavedDialog = d;
    d.showModal();
    keep.focus();
  }

  function formGuard(next, force) {
    if (cab.saving) {
      say("Still saving. Try again in a moment.", true);
      /* A normal click while a fast save is running is ignored; the current text stays. */
      return true;
    }
    if (!force && !cabinetFormDirty()) return false;
    askDiscard(function () {
      if (cab.saving) {
        say("Still saving. Try again in a moment.", true);
        return;
      }
      if (!force) panel.resetForms();
      next();
      /* Cancel and the toggles render immediately; a confirmed discard happens later
         and must repaint too, or the discarded text stays on screen looking saved. */
      render();
      reportDirty();
    });
    return true;
  }

  var lastDirty = "";
  function reportDirty(force) {
    var dirty = hasUnsavedEdits();
    document.documentElement.dataset.dirty = dirty ? "true" : "false";
    window.__rosewoodDirty = dirty;
    var stateNow = { dirty: dirty, title: document.title || "sideCAB", item: "" };
    var key = JSON.stringify(stateNow);
    if (window.parent === window || (!force && key === lastDirty)) return;
    lastDirty = key;
    try {
      if (window.__DESK_EMBED) window.__DESK_EMBED.post("dirty", stateNow);
      else window.parent.postMessage({ desk: "cc.cab", t: "dirty", dirty: dirty, title: stateNow.title, item: "" }, "*");
    } catch (e) {}
  }

  /* A desk selection held back by unsaved edits. Once she confirms or cancels the edit (and nothing else is
     unsaved), sideCAB catches up to the latest held selection, so sync resumes without another click. */
  var heldDesk = null; /* null: nothing held; {path}: the latest desk selection sideCAB held back */
  var heldTimer = null;
  function holdDesk(path) { heldDesk = { path: String(path || "") }; }
  function releaseHeldDesk() {
    if (!heldDesk || pinned || hasUnsavedEdits()) return;
    var next = heldDesk.path;
    heldDesk = null;
    if (!next) { clearFromDesk(); return; }
    openPath(next, true);
  }
  function releaseHeldDeskSoon() {
    if (!heldDesk || heldTimer) return;
    heldTimer = setTimeout(function () { heldTimer = null; releaseHeldDesk(); }, 0);
  }
  ["click", "input", "change", "keyup", "submit"].forEach(function (t) {
    document.addEventListener(t, releaseHeldDeskSoon, true);
  });

  var openSequence = 0;
  function openPath(raw, fromDesk, approved) {
    raw = String(raw || "").trim();
    if (!raw) return;
    if (fromDesk && pinned) return;
    if (fromDesk && where && hasUnsavedEdits()) { holdDesk(raw); return; } /* SIDECAB_UNSAVED 20261228 */
    if (where && where.path === raw) { if (fromDesk) heldDesk = null; return; }
    if (cab.saving) {
      say("Still saving your changes. Try opening the other file in a moment.", true);
      return;
    }
    if (!fromDesk && where && hasUnsavedEdits() && !approved) {
      if (cab.dirty && !cab.stale && !cab.saveError && !cabinetFormDirty() && !helperHasTyped()) {
        panel.saveCab().then(function (ok) {
          if (ok && !hasUnsavedEdits()) openPath(raw, false, true);
          else if (hasUnsavedEdits()) askDiscard(function () { openPath(raw, false, true); });
        });
      } else {
        askDiscard(function () { openPath(raw, false, true); });
      }
      return;
    }
    heldDesk = null; /* this selection (or a path she opened herself) supersedes a held one */
    var seq = ++openSequence;
    var startWhere = where;
    api("/api/where?path=" + encodeURIComponent(raw)).then(function (j) {
      if (seq !== openSequence) return;
      if (!j.ok) {
        // A path the desk pushed (a rom's own file, e.g. a MED paper in its own store) that is not under an
        // connector is not something she asked CAB to open: stay on the neutral prompt, no red. A path she types,
        // drops or opens by link still gets the red error.
        if (fromDesk) { say(""); return; }
        say(j.error || "could not find that file", true);
        return;
      }
      /* She may have typed while the next file was being looked up. */
      var apply = function () {
        if (seq !== openSequence) return;
        where = j;
        pathEl.value = j.path;
        cab.data = null; cab.dirty = false; cab.draft = null; cab.rel = ""; cab.ui = null; cab.eras = [];
        cab.base = null; cab.saveError = ""; cab.stale = false; cab.staleMsg = ""; cab.clashes = [];
        cab.eventError = ""; cab.pendingEvent = null; cab.restoredRefusal = false;
        state.cid = j.c;
        state.selected = j.p;
        panel.clearSubmissions();
        if (helper && helper.clearDrafts) helper.clearDrafts();
        heldSlot = null;
        cab.focus = "";
        say("");
        if (j.kind === "rosedoc") panel.loadCab();
        render();
      };
      /* Even an approved discard only covers the text that existed when it was approved. */
      if (where === startWhere && where && hasUnsavedEdits()) {
        if (fromDesk) { if (!pinned) holdDesk(raw); return; }
        if (!approved || snapshotChanged()) { askDiscard(apply); return; }
      }
      apply();
    }).catch(function () { if (seq === openSequence) say("the cabinet did not answer", true); });
    var before = editSnapshot();
    function snapshotChanged() { return before !== editSnapshot(); }
  }
  function editSnapshot() {
    try {
      return JSON.stringify([cab.data && cab.dirty ? cab.data : null, cab.draft, cab.ui, cab.pendingEvent || null,
        [].map.call(document.querySelectorAll("#helper textarea, #helper .wh-slots input"), function (x) { return x.value; })]);
    } catch (e) { return String(Date.now()); }
  }

  /* SIDECAB_SELECT 20261228: {desk: "cc.srf", t: "active", path: ""} means the front ROM cleared its selection.
     Go back to the neutral prompt, unless pinned or there are unsaved cabinet edits. */
  function clearFromDesk() {
    if (pinned || !where) return;
    if (hasUnsavedEdits()) { holdDesk(""); return; } /* SIDECAB_UNSAVED 20261228: keep unconfirmed typed text */
    where = null;
    pathEl.value = "";
    cab.data = null; cab.dirty = false; cab.draft = null; cab.rel = ""; cab.ui = null; cab.eras = [];
    state.cid = ""; state.selected = "";
    if (helper && helper.clearDrafts) helper.clearDrafts();
    say("");
    render();
  }

  function fileIt() {
    if (!where || where.kind !== "md") return;
    heldDesk = null;
    say("filing…");
    api("/api/tfc/convert?c=" + encodeURIComponent(where.c) + "&p=" + encodeURIComponent(where.p), { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      .then(function (j) {
        if (!j.ok) { say(j.error || "could not file it", true); return; }
        var dir = where.path.replace(/[\\/][^\\/]*$/, "");
        where = null;
        openPath(dir + "\\" + j.name + "\\file.md");
        say("filed as " + j.name);
      });
  }

  function setPin(on) {
    pinned = !!on;
    pinEl.setAttribute("aria-pressed", pinned ? "true" : "false");
    pinEl.classList.toggle("is-on", pinned);
    var label = pinned ? "Unpin cabinet" : "Pin cabinet to this file";
    if (window.CabLux && window.CabLux.svg) pinEl.innerHTML = window.CabLux.svg(pinned ? "unpin" : "pin");
    pinEl.setAttribute("aria-label", label);
    pinEl.setAttribute("data-tip", label);
    pinEl.setAttribute("data-tip-keys", "Ctrl+P");
  }
  pinEl.addEventListener("click", function () { setPin(!pinned); });

  document.getElementById("whereCancel").addEventListener("click", function () { document.getElementById("whereMenu").close(); });
  document.getElementById("whereMenu").addEventListener("click", function (e) {
    if (e.target !== this) return;
    var r = this.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) this.close();
  });
  document.getElementById("whereForm").addEventListener("submit", function (e) {
    e.preventDefault();
    document.getElementById("whereMenu").close();
    heldDesk = null; /* she chose a path herself */
    openPath(pathEl.value);
  });
  document.addEventListener("dragover", function (e) { e.preventDefault(); });
  document.addEventListener("drop", function (e) {
    e.preventDefault();
    var dt = e.dataTransfer;
    var txt = dt.getData("text/uri-list") || dt.getData("text/plain") || "";
    if (!txt && dt.files && dt.files[0] && dt.files[0].path) txt = dt.files[0].path;
    txt = txt.split(/\r?\n/)[0].trim();
    if (/^file:\/\/\//i.test(txt)) txt = decodeURIComponent(txt.slice(8)).replace(/\//g, "\\");
    if (txt) openPath(txt);
    else say("drop a path as text (the browser hides dropped file paths)", true);
  });

  /* Desk: {desk: "cc.srf", t: "active", path: "<full path>"} from the Surface. */
  window.addEventListener("message", function (e) {
    if (window.parent === window || e.source !== window.parent) return;
    var d = e.data || {};
    if (d.desk !== "cc.srf" || d.t !== "active") return;
    if (!d.path) { clearFromDesk(); return; } /* SIDECAB_SELECT 20261228: the front ROM has nothing selected */
    openPath(d.path, true);
  });
  window.addEventListener("beforeunload", function (e) {
    if (hasUnsavedEdits()) { e.preventDefault(); e.returnValue = ""; return ""; }
  });
  window.addEventListener("message", function (e) {
    if (window.parent === window || e.source !== window.parent) return;
    var d = e.data || {};
    if (d.desk !== "cc.srf" || d.t !== "query-dirty") return;
    var de = window.__DESK_EMBED;
    if (de && de.desk && e.origin !== de.desk) return;
    reportDirty(true);
    var reply = { query_id: d.query_id, dirty: hasUnsavedEdits(), title: document.title || "sideCAB", item: "" };
    try {
      if (de) de.post("dirty-state", reply);
      else window.parent.postMessage(Object.assign({ desk: "cc.srf", t: "dirty-state" }, reply), e.origin || "*");
    } catch (err) {}
  });
  ["input", "change", "click", "keyup", "submit", "focusout"].forEach(function (t) {
    document.addEventListener(t, function () { setTimeout(function () { reportDirty(); }, 0); }, true);
  });
  document.addEventListener("keydown", function (e) {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && (e.key === "s" || e.key === "S")) {
      e.preventDefault();
      if (!unsavedDialog && panel.saveShortcut) panel.saveShortcut();
      setTimeout(function () { reportDirty(); }, 0);
    }
  });

  var first = new URLSearchParams(location.search).get("path");
  if (first) openPath(first);
  if (new URLSearchParams(location.search).get("pin") === "1") setPin(true);
  /* CAB_LUX 20261227: hooks for the overflow menu, right-click menu and shortcuts. */
  window.CabLuxHost = {
    where: function () { return where; },
    openWhere: function () {
      var m = document.getElementById("whereMenu");
      if (!m.open) m.showModal();
      try { pathEl.focus(); pathEl.select(); } catch (e) {}
    }
  };
  render();
})();
