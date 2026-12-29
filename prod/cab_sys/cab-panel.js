/* CAB · cc.cab · cabinet panel
 * The block between the REUSED markers is THE FILE CABINET's own cabinet panel
 * (FILE-CABINET\prod\tfc_sys\app.js, CAB_HINT .. saveCab, app.js?v=23),
 * copied as is. Only "/api/cabinets" was pointed at cc.cab's pass-through
 * ("/api/tfc/cabinets"). The host page supplies state, cab, el, say, api, render.
 * WWW_HOUSES 20261213: cc.cab now differs from tfc's panel in three marked places: the always-visible house
 * tab strip (Alt+1..5, arrow keys), line-only new fields (old text / yes-or-no / when fields still edit with
 * their own control), and label/value suggestions from /api/suggest.
 * DEVOPS_PORT 20261213: the panel paint (meta, notes, loom, stamps) is now the OIX DevOps rails ported into
 * the www chrome (see the DEVOPS_PORT block); the fold-out FIELDS/NOTES sections and their forms are gone.
 */
window.CabPanel = function (host) {
  "use strict";
  var state = host.state, cab = host.cab, el = host.el, say = host.say, api = host.api;
  var guardPass = false;
  function guarded(fn) {
    guardPass = true;
    try { return fn(); } finally { guardPass = false; }
  }
  function leaveForm(fn) {
    if (!guardPass && host.formGuard && host.formGuard(function () { guarded(fn); })) return;
    fn();
  }
  function render() { host.render(); }
  /* ---- REUSED from cc.tfc app.js ---- */
  var CAB_HINT = {
    io: "Librarian. Fields and notes on this page.",
    cu: "Gamemaker. Words, threads, fields, and notes.",
    ab: "Detective. Fields and notes on this page.",
    dx: "Developer. Fields and notes on this page.",
    tps: "Stamps. When this page happened, and notes."
  };
  var FIELD_TYPES = [["input", "Line"], ["textbox", "Text"], ["bool", "Yes or no"], ["time", "When"]];
  /* WWW_HOUSES 20261213: system names beside the two-letter codes */
  var HOUSE_ORDER = [["io", "IO", "Librarian"], ["cu", "CU", "Gamemaker"], ["ab", "AB", "Detective"], ["dx", "DX", "Developer"], ["tps", "TPS", "Stamps"]];
  var GRAINS = [["day", "Day"], ["clock", "Clock"], ["hour", "Hour"], ["month", "Month"], ["year", "Year"]];

  var submitting = null;
  var activeSubmission = null;
  function fileCab() {
    var submission = submitting;
    submitting = null;
    activeSubmission = submission;
    if (submission) submission.version = (cab.editVersion || 0) + 1;
    cab.dirty = true;
    cab.editVersion = (cab.editVersion || 0) + 1;
    var focus = cab.focus;
    render();
    cab.focus = focus;
    return Promise.resolve(saveCab()).then(function (ok) { if (ok) loadSug(true); return ok; });
  }

  function rememberForm(kind) {
    submitting = {
      kind: kind,
      rel: cab.rel, cid: state.cid, house: cab.house,
      data: cloneCab(cab.data),
      draft: copyItem(cab.draft),
      ui: {
        dlg: cab.ui && cab.ui.dlg ? copyItem(cab.ui.dlg) : null,
        note: cab.ui ? cab.ui.note : "",
        era: cab.ui && cab.ui.era ? copyItem(cab.ui.era) : null
      },
      dirty: !!cab.dirty,
      version: (cab.editVersion || 0) + 1
    };
    /* Notes are found again by id; keep the original reference so the same note is edited on retry. */
    if (cab.draft && cab.draft.note && cab.draft.note.edit && submitting.draft && submitting.draft.note)
      submitting.draft.note.edit = cab.draft.note.edit;
    return submitting;
  }

  function blankDrafts() {
    cab.draft = {
      field: { edit: -1, type: "input", label: "", value: "" },
      stamp: { edit: -1, title: "", at: Math.floor(Date.now() / 1000), grain: "day" },
      loom: { from: "", rel: "", to: "" },
      note: blankNote()
    };
  }

  function ensureDraft() {
    if (!cab.draft) blankDrafts();
  }

  function typeName(kind) {
    for (var i = 0; i < FIELD_TYPES.length; i++) {
      if (FIELD_TYPES[i][0] === kind) return FIELD_TYPES[i][1];
    }
    return kind || "Line";
  }

  function grainName(kind) {
    for (var i = 0; i < GRAINS.length; i++) {
      if (GRAINS[i][0] === kind) return GRAINS[i][1];
    }
    return kind || "Day";
  }

  function fmtWhen(ts) {
    var n = Number(ts);
    var d = new Date(n * 1000);
    if (!n || isNaN(d.getTime())) return "";
    return d.toLocaleString(undefined, {
      year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit"
    });
  }

  function fmtField(field) {
    var kind = field.type || "input";
    var val = field.value;
    if (kind === "bool") return val ? "yes" : "no";
    if (kind === "time") {
      var n = Number(val);
      if (n && String(val).trim() === String(n)) return fmtWhen(n);
      return String(val == null ? "" : val);
    }
    return String(val == null ? "" : val);
  }

  /* CAB_LINKS 20261213: crate links. The page index is DATBOX's (this server proxies /api/crate-index). A value that is
     a crate id, or [[Title]], shows as a link when a card has that id or title and as a red link when none does yet;
     it turns into a link by itself on a later paint. Nothing is stored beyond the value itself. */
  var xi = { rows: null, at: 0, busy: false, sig: "", dbx: "" };
  function loadIndex() {
    if (xi.busy || (xi.rows && Date.now() - xi.at < 15000)) return;
    xi.busy = true;
    api("/api/crate-index").then(function (j) {
      xi.busy = false;
      xi.at = Date.now();
      var rows = (j && j.ok && j.crates) || [];
      xi.dbx = (j && j.dbx) || xi.dbx;
      var sig = rows.map(function (r) { return r.crate + r.title; }).join("|");
      var first = xi.rows === null;
      xi.rows = rows;
      if (sig !== xi.sig || first) { xi.sig = sig; render(); }
    });
  }
  function crateIdOf(raw) {
    var m = String(raw == null ? "" : raw).trim().match(/^crate\.([0-9A-Fa-f]{16})$/);
    return m ? "crate." + m[1].toUpperCase() : "";
  }
  function wikiOf(raw) {
    var m = String(raw == null ? "" : raw).trim().match(/^\[\[\s*([^\]|]+?)\s*(?:\|[^\]]*)?\]\]$/);
    return m ? m[1].split(/\s+/).join(" ") : "";
  }
  function pageRow(id, title) {
    var rows = xi.rows || [], low = String(title || "").toLowerCase();
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      if (r.kind === "still") continue;
      if (id ? r.crate === id : String(r.title || "").split(/\s+/).join(" ").toLowerCase() === low) return r;
    }
    return null;
  }
  function pathLine(r) {
    var bits = String(r.path || "").split("/").filter(Boolean);
    bits.pop();
    return [r.deck_name || "", bits.length ? bits[bits.length - 1] : ""].filter(Boolean).join(" | ");
  }
  /* the same hand-off DATBOX uses to open a card in another rom: inside the desk, open_rom(sku, crate); outside it,
     a window on ?crate=. CAB follows DATBOX's current card on its own once DATBOX shows it. */
  function openInDbx(crate) {
    var host = window.pywebview && window.pywebview.api;
    if (host && typeof host.open_rom === "function") { host.open_rom("cc.dbx", crate); return; }
    var docked = document.documentElement.hasAttribute("data-cab-dock");
    if (window.parent !== window && !docked) {
      try { window.parent.postMessage({ desk: "cc.srf", t: "open-rom", rom: "cc.dbx", path: crate }, "*"); return; } catch (e) {}
    }
    var root = location.pathname.indexOf("/rom/") === 0 ? "/rom/cc.dbx/" : String(xi.dbx || "").replace(/\/+$/, "") + "/";
    if (root === "/") { say("DATBOX is not reachable from here", true); return; }
    window.open(root + "?crate=" + encodeURIComponent(crate), "_blank", "noopener");
  }
  function linkNode(raw) {
    var wiki = wikiOf(raw), id = wiki ? "" : crateIdOf(raw);
    if (!wiki && !id) return null;
    loadIndex();
    if (xi.rows === null) return el("span", "dv-xl dv-xl-wait", wiki || id);
    var row = pageRow(id, wiki);
    if (row) {
      var a = el("a", "dv-xl", row.title || row.crate);
      a.href = "#";
      a.title = row.crate + (pathLine(row) ? " · " + pathLine(row) : "") + " · peek at this card";
      a.addEventListener("click", function (e) { e.preventDefault(); pkOpen({ row: row }); });
      var wrap = el("span", "dv-xl-wrap");
      wrap.appendChild(a);
      var pl = pathLine(row);
      if (pl) wrap.appendChild(el("small", "dv-xl-path", pl));
      return wrap;
    }
    var gone = el("a", wiki ? "dv-xl dv-xl-red" : "dv-xl dv-xl-miss", wiki || id);
    gone.href = "#";
    gone.title = wiki ? "[[" + wiki + "]] · no page called that yet; it links itself once one exists" : id + " · not found in your decks";
    gone.addEventListener("click", function (e) { e.preventDefault(); pkOpen({ red: true, text: wiki || id }); });
    return gone;
  }
  /* CAB_PEEK 20261213: a click on a link (meta value or thread end) opens a small floating peek of that card inside CAB
     instead of leaving it. It is a non-modal <dialog> (the same element the File Cabinet uses for its own dialogs), kept on
     document.body so a cabinet repaint never wipes it. Read-only: title, deck path, then the card's fields, threads, stamps
     and notes house by house, painted with the DevOps rail classes. Buttons: Open in DATBOX (the old click), Close; Esc
     closes. A red link opens the same window with "No page yet". The card comes from /api/crate-peek (DATBOX's /api/crate). */
  var pk = { dlg: null, seq: 0, keyOn: false, back: null };
  function pkPath(r) {
    var bits = String(r.path || "").split("/").filter(Boolean);
    bits.pop();
    return [r.deck_name || ""].concat(bits).filter(Boolean).join(" / ");
  }
  function pkKey(e) {
    if (e.key !== "Escape" || !pk.dlg || !pk.dlg.open) return;
    e.preventDefault();
    e.stopPropagation();
    pkClose();
  }
  function pkClose() {
    var d = pk.dlg;
    pk.seq++;
    if (d && d.open) d.close();
    if (pk.keyOn) { document.removeEventListener("keydown", pkKey, true); pk.keyOn = false; }
    var back = pk.back;
    pk.back = null;
    if (back && back.isConnected && back.focus) { try { back.focus(); } catch (e) {} }
  }
  function pkMeta(box, fields) {
    var blk = el("div", "dv-block dv-meta");
    blk.appendChild(el("div", "dv-head", "meta"));
    fields.forEach(function (field) {
      var row = el("div", "dv-row");
      row.appendChild(el("span", "dv-type", field.type || "input"));
      row.appendChild(el("span", "dv-label", field.label || ""));
      var vcell = el("span", "dv-value");
      var vlink = (field.type || "input") === "input" ? linkNode(field.value) : null;
      if (vlink) vcell.appendChild(vlink); else vcell.textContent = fmtField(field);
      row.appendChild(vcell);
      blk.appendChild(row);
    });
    box.appendChild(blk);
    return true;
  }
  function pkLoom(box, cu) {
    var any = false;
    var threads = (cu && cu.threads) || [], pins = (cu && cu.pins) || [];
    if (threads.length) {
      any = true;
      var tb = el("div", "dv-block dv-cork dv-threads");
      tb.appendChild(el("div", "dv-head", "threads"));
      threads.forEach(function (thread) {
        var pin = el("div", "dv-pin dv-thread");
        var endFrom = el("span", "dv-end"), endTo = el("span", "dv-end");
        var lf = linkNode(thread.from), lt = linkNode(thread.to);
        if (lf) endFrom.appendChild(lf); else endFrom.textContent = thread.from || "";
        if (lt) endTo.appendChild(lt); else endTo.textContent = thread.to || "";
        pin.appendChild(endFrom);
        pin.appendChild(el("span", "dv-sep", "*"));
        pin.appendChild(el("span", "dv-rel", thread.rel || "is"));
        pin.appendChild(el("span", "dv-sep", ">"));
        pin.appendChild(endTo);
        tb.appendChild(pin);
      });
      box.appendChild(tb);
    }
    if (pins.length) {
      any = true;
      var gb = el("div", "dv-block dv-cork");
      gb.appendChild(el("div", "dv-head", "tags"));
      pins.forEach(function (p) {
        var pin = el("div", "dv-pin");
        pin.appendChild(el("span", "dv-name", String(p.leaf || p.id || "").replace(/^#+\s*/, "")));
        gb.appendChild(pin);
      });
      box.appendChild(gb);
    }
    return any;
  }
  function pkStamps(box, stamps) {
    var card = el("div", "dv-filed");
    card.appendChild(el("div", "dv-filed-head", "filed"));
    stamps.forEach(function (stamp) {
      var row = el("div", "dv-stamp");
      row.appendChild(el("span", "dv-stamp-title", stamp.title || ""));
      row.appendChild(el("span", "dv-stamp-when", slipWhen(stamp.at)));
      row.appendChild(el("span", "dv-stamp-at", grainName(stamp.grain).toLowerCase() + " · " + (stamp.at || "")));
      card.appendChild(row);
    });
    box.appendChild(card);
    return true;
  }
  function pkEras(box, eras) {
    var blk = el("div", "dv-block dv-eras");
    blk.appendChild(el("div", "dv-head", "worldline"));
    eras.forEach(function (era, n) {
      var slip = el("article", "dv-era dv-era-n" + ((n % 3) + 1));
      slip.appendChild(el("div", "dv-era-title", era.title || ""));
      if (era.code) slip.appendChild(el("p", "dv-era-code", era.code));
      if (era.body) slip.appendChild(el("p", "dv-era-body", era.body));
      var meta = el("div", "dv-era-meta");
      if (era.perspective) meta.appendChild(el("span", "dv-era-sit", era.perspective));
      var when = slipWhen(era.at);
      if (when) meta.appendChild(el("time", "dv-era-when", when));
      slip.appendChild(meta);
      blk.appendChild(slip);
    });
    box.appendChild(blk);
    return true;
  }
  function pkSlips(box, notes, all) {
    var blk = el("div", "dv-block dv-slips");
    blk.appendChild(el("div", "dv-head", "pinned"));
    notes.forEach(function (note, n) {
      var slip = el("article", "dv-slip dv-slip-n" + ((n % 3) + 1));
      slip.appendChild(el("div", "dv-slip-title", note.title || ""));
      if (note.on) {
        var up = null;
        all.forEach(function (x) { if (x && x.id === note.on) up = x; });
        slip.appendChild(el("div", "dv-slip-on", "↳ " + (note.rel || "insight") + " on " + (up ? up.title : note.on)));
      }
      if (note.body) slip.appendChild(el("p", "dv-slip-body", note.body));
      var meta = el("div", "dv-slip-meta");
      var when = slipWhen(note.created);
      if (when) meta.appendChild(el("time", "dv-when", when));
      if (note.classification) meta.appendChild(el("span", "dv-mind", note.classification));
      if (note.conflict) meta.appendChild(el("span", "cab-two", "⚠ two versions"));
      slip.appendChild(meta);
      blk.appendChild(slip);
    });
    box.appendChild(blk);
    return true;
  }
  function pkHouse(h, view) {
    var code = h[0];
    var fields = code === "cu" ? ((view.cu && view.cu.fields) || []) : code === "tps" ? [] : (view[code] || []);
    var notes = (view.notes || []).filter(function (n) { return n && n.house === code; });
    var box = el("div", "dv-stack");
    var any = false;
    if (code === "cu") any = pkLoom(box, view.cu) || any;
    if (fields.length) any = pkMeta(box, fields) || any;
    if (code === "tps") {
      if ((view.eras || []).length) any = pkEras(box, view.eras) || any;
      if ((view.tps || []).length) any = pkStamps(box, view.tps) || any;
    }
    if (notes.length) any = pkSlips(box, notes, view.notes || []) || any;
    if (!any) return null;
    var sec = el("section", "sidecar pk-house");
    sec.setAttribute("data-house", code);
    sec.appendChild(el("div", "dv-kicker pk-house-name", h[1] + " · " + h[2]));
    sec.appendChild(box);
    return sec;
  }
  /* an older CAB server (not restarted since the peek) answers "not here": say so, the card is still one click away */
  function pkWhy(j) {
    var e = (j && j.error) || "";
    return !e || e === "not here" ? "This CAB cannot read cards yet. Open in DATBOX to see it." : e;
  }
  function pkFill(body, view) {
    body.textContent = "";
    var any = false;
    HOUSE_ORDER.forEach(function (h) {
      var sec = pkHouse(h, view || {});
      if (sec) { body.appendChild(sec); any = true; }
    });
    if (!any) body.appendChild(el("p", "dv-empty pk-note", "Nothing filed on this page yet."));
  }
  /* spec: { row } for a page in DATBOX's index, or { red: true, text } for a link with no page yet */
  function pkOpen(spec) {
    var d = pk.dlg;
    if (!d) {
      d = document.createElement("dialog");
      d.className = "pk";
      d.setAttribute("aria-label", "Card peek");
      document.body.appendChild(d);
      pk.dlg = d;
    }
    if (!d.open) pk.back = document.activeElement;
    var seq = ++pk.seq;
    var row = spec.row || null;
    d.textContent = "";
    d.setAttribute("data-state", row ? "found" : "red");
    var head = el("header", "pk-head");
    head.appendChild(el("div", "pk-path", row ? (pkPath(row) || "DATBOX") : "red link"));
    head.appendChild(el("strong", "pk-title", row ? (row.title || row.crate) : spec.text));
    d.appendChild(head);
    var body = el("div", "pk-body");
    d.appendChild(body);
    var foot = el("footer", "pk-foot");
    var close = dvBtn("Close", "dv-cancel pk-close", pkClose, "Close (Esc)");
    var go = el("button", "cab-add pk-go", "Open in DATBOX");
    go.type = "button";
    if (row) {
      go.title = row.crate + " · opens this card in DATBOX";
      go.addEventListener("click", function () { openInDbx(row.crate); });
    } else {
      go.hidden = true; /* CAB_LUX: hide an action that cannot be completed */
    }
    foot.appendChild(close);
    foot.appendChild(go);
    d.appendChild(foot);
    if (!d.open) d.show();
    if (!pk.keyOn) { document.addEventListener("keydown", pkKey, true); pk.keyOn = true; }
    if (!row) {
      body.appendChild(el("p", "pk-none", "No page yet"));
      body.appendChild(el("p", "pk-note", "It links itself once a page with this title exists."));
      close.focus();
      return;
    }
    body.appendChild(el("p", "pk-note", "reading the card…"));
    close.focus();
    api("/api/crate-peek?crate=" + encodeURIComponent(row.crate)).then(function (j) {
      if (seq !== pk.seq) return;
      if (!j || !j.ok) {
        body.textContent = "";
        body.appendChild(el("p", "pk-note", pkWhy(j)));
        return;
      }
      pkFill(body, j.view);
    }).catch(function () {
      if (seq !== pk.seq) return;
      body.textContent = "";
      body.appendChild(el("p", "pk-note", "the card did not answer"));
    });
  }

  /* type-ahead on a value: a list of page titles under the field, one line each, hint in small text. Picking one
     stores its crate id; the last row stores [[typed]] as a red link. Enter takes the highlighted row only. */
  function typeahead(input, into) {
    var box = el("div", "dv-ta");
    box.hidden = true;
    box.setAttribute("role", "listbox");
    into.appendChild(box);
    var rows = [], on = -1, listAttr = input.getAttribute("list");
    function setValue(v) {
      input.value = v;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      close();
      input.focus();
    }
    function close() { box.hidden = true; box.textContent = ""; rows = []; on = -1; if (listAttr) input.setAttribute("list", listAttr); }
    function mark() {
      Array.prototype.forEach.call(box.querySelectorAll(".dv-ta-opt"), function (b, i) { b.classList.toggle("is-on", i === on); });
    }
    function paintBox() {
      var raw = String(input.value || "").trim();
      var typed = wikiOf(raw) || raw;
      box.textContent = "";
      rows = [];
      on = -1;
      if (!typed || crateIdOf(raw)) {
        var pv = crateIdOf(raw) ? linkNode(raw) : null;
        if (pv) { var line = el("div", "dv-ta-prev"); line.appendChild(pv); box.appendChild(line); box.hidden = false; } else box.hidden = true;
        return;
      }
      loadIndex();
      var low = typed.toLowerCase(), hits = [];
      (xi.rows || []).forEach(function (r) {
        if (r.kind === "still" || !r.title) return;
        var t = String(r.title).toLowerCase();
        if (t.indexOf(low) < 0) return;
        hits.push({ r: r, k: t === low ? 0 : t.indexOf(low) === 0 ? 1 : 2 });
      });
      hits.sort(function (a, b) { return a.k - b.k || String(a.r.title).localeCompare(String(b.r.title)); });
      hits.slice(0, 6).forEach(function (h) {
        var b = el("button", "dv-ta-opt", h.r.title);
        b.type = "button";
        b.setAttribute("role", "option");
        var pl = pathLine(h.r);
        if (pl) b.appendChild(el("small", "", pl));
        b.addEventListener("mousedown", function (e) { e.preventDefault(); });
        b.addEventListener("click", function () { setValue(h.r.crate); });
        box.appendChild(b);
        rows.push(h.r.crate);
      });
      if (!hits.length || hits[0].k !== 0) {
        var word = typed.replace(/[\[\]|]/g, "").split(/\s+/).join(" ").trim();
        if (word) {
          var rb = el("button", "dv-ta-opt is-red", "\u201c" + word + "\u201d");
          rb.type = "button";
          rb.setAttribute("role", "option");
          rb.appendChild(el("small", "", "red link \u00b7 no page yet"));
          rb.addEventListener("mousedown", function (e) { e.preventDefault(); });
          rb.addEventListener("click", function () { setValue("[[" + word + "]]"); });
          box.appendChild(rb);
          rows.push("[[" + word + "]]");
        }
      }
      if (rows.length && listAttr) input.removeAttribute("list");
      box.hidden = !rows.length;
    }
    input.addEventListener("input", paintBox);
    input.addEventListener("focus", paintBox);
    input.addEventListener("blur", function () { setTimeout(function () { if (document.activeElement !== input) close(); }, 150); });
    input.addEventListener("keydown", function (e) {
      if (box.hidden || !rows.length) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        on = e.key === "ArrowDown" ? (on + 1) % rows.length : (on < 0 ? rows.length - 1 : (on - 1 + rows.length) % rows.length);
        mark();
      } else if (e.key === "Enter" && on >= 0) {
        e.preventDefault();
        e.stopPropagation();
        setValue(rows[on]);
      } else if (e.key === "Escape") {
        e.stopPropagation();
        close();
      }
    });
    paintBox();
    return box;
  }

  function houseNotes(house) {
    var notes = (cab.data && cab.data.notes) || [];
    return notes.filter(function (n) { return n && n.house === house; });
  }

  function unixToLocal(ts) {
    var d = new Date(Number(ts) * 1000);
    if (isNaN(d.getTime())) return "";
    var p = function (n) { return (n < 10 ? "0" : "") + n; };
    return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + "T" + p(d.getHours()) + ":" + p(d.getMinutes());
  }

  function localToUnix(s) {
    if (!s) return 0;
    var d = new Date(s);
    if (isNaN(d.getTime())) return 0;
    return Math.floor(d.getTime() / 1000);
  }

  function lineInput(value, on) {
    var input = document.createElement("input");
    input.type = "text";
    input.value = value == null ? "" : String(value);
    input.autocomplete = "off";
    input.spellcheck = true;
    input.addEventListener("input", function () { on(input.value); });
    return input;
  }

  function areaInput(value, on) {
    var area = document.createElement("textarea");
    area.value = value == null ? "" : String(value);
    area.spellcheck = true;
    area.addEventListener("input", function () { on(area.value); });
    return area;
  }

  function pickInput(options, value, on) {
    var sel = document.createElement("select");
    options.forEach(function (pair) {
      var opt = document.createElement("option");
      opt.value = pair[0];
      opt.textContent = pair[1];
      sel.appendChild(opt);
    });
    sel.value = value;
    sel.addEventListener("change", function () { on(sel.value); });
    return sel;
  }

  function labeled(name, control) {
    var lab = el("label", "cab-lab");
    lab.appendChild(el("span", "", name));
    lab.appendChild(control);
    return lab;
  }

  function fieldValueControl(d) {
    if (d.type === "bool") {
      var check = document.createElement("input");
      check.type = "checkbox";
      check.checked = !!d.value;
      check.addEventListener("change", function () { d.value = check.checked; });
      var lab = el("label", "check");
      lab.appendChild(check);
      lab.appendChild(document.createTextNode(" yes"));
      return lab;
    }
    if (d.type === "textbox" || ((d.type || "input") === "input" && typeof d.value === "string" && d.value.indexOf("\n") >= 0)) {
      var area = areaInput(d.value, function (v) { d.value = v; });
      area.placeholder = "the value";
      return area;
    }
    var input = lineInput(d.value, function (v) { d.value = v; });
    input.placeholder = d.type === "time" ? "unix or 2026-08-30 15:00" : "the value";
    if ((d.type || "input") === "input") {
      input.setAttribute("list", "cabsv");
      input.addEventListener("focus", function () { fillSugValues(cab.house, d.label); });
    }
    return input;
  }

  function commitField(house) {
    rememberForm("field");
    var d = cab.draft.field;
    var editing = d.edit >= 0;
    var label = String(d.label || "").trim();
    if (!label) { say("a field needs a label", true); return; }
    var sec = cab.data[house] || (cab.data[house] = { fields: [] });
    if (!sec.fields) sec.fields = [];
    var item = {
      type: d.type || "input",
      label: label,
      value: d.type === "bool" ? !!d.value : (d.value == null ? "" : d.value)
    };
    if (editing && sec.fields[d.edit]) {
      var previous = sec.fields[d.edit];
      item = Object.assign({}, previous, item);
      if (typeof previous.label === "string" && previous.label.trim() === label) item.label = previous.label;
      if ((previous.type || "input") !== "bool" && d.type !== "bool" && String(previous.value == null ? "" : previous.value) === String(d.value == null ? "" : d.value))
        item.value = previous.value;
      sec.fields[d.edit] = item;
    }
    else sec.fields.push(item);
    cab.draft.field = { edit: -1, type: "input", label: "", value: "" };
    ui().dlg = null;
    var said = editing ? "kept " + label : "filed " + label;
    /* Only say it once the save really succeeded; a refused save says "Not saved" instead. */
    Promise.resolve(fileCab()).then(function (ok) { if (ok) say(said); });
  }

  function commitStamp() {
    rememberForm("stamp");
    var d = cab.draft.stamp;
    var editing = d.edit >= 0;
    var title = String(d.title || "").trim();
    if (!title) { say("a stamp needs a title", true); return; }
    var at = Number(d.at) || 0;
    var current = editing && cab.data.tps && cab.data.tps.stamps ? cab.data.tps.stamps[d.edit] : null;
    if (!at && !(current && !Number(current.at))) { say("a stamp needs a when", true); return; }
    var sec = cab.data.tps || (cab.data.tps = { stamps: [] });
    if (!sec.stamps) sec.stamps = [];
    var prev = editing ? sec.stamps[d.edit] : null;
    var item = {
      id: prev && prev.id ? prev.id : "",
      title: title,
      at: at,
      grain: d.grain || "day"
    };
    if (prev) sec.stamps[d.edit] = item;
    else sec.stamps.push(item);
    cab.draft.stamp = { edit: -1, title: "", at: Math.floor(Date.now() / 1000), grain: "day" };
    ui().dlg = null;
    fileCab();
  }
  function commitLoom() {
    rememberForm("loom");
    var d = cab.draft.loom;
    var from = String(d.from || "").trim();
    var rel = String(d.rel || "").trim();
    var to = String(d.to || "").trim();
    var filled = [from, rel, to].filter(Boolean);
    if (!filled.length) { say("nothing to add", true); return; }
    var sec = cab.data.cu || (cab.data.cu = { thoughts: [], threads: [] });
    if (!sec.thoughts) sec.thoughts = [];
    if (!sec.threads) sec.threads = [];
    var now = Math.floor(Date.now() / 1000);
    if (filled.length === 1) {
      var added = 0;
      (from || rel || to).split(",").forEach(function (part) {
        var word = part.trim();
        if (!word) return;
        var have = sec.thoughts.some(function (t) {
          return String(t.leaf || t.id || "").toLowerCase() === word.toLowerCase();
        });
        if (have) return;
        sec.thoughts.push({ id: word, at: now, leaf: word });
        added += 1;
      });
      if (!added) { say("already there", true); return; }
    } else {
      if (!from || !to) { say("a thread needs a from and a to", true); return; }
      if (!rel) rel = "is";
      sec.threads.push({ id: "", at: now, from: from, rel: rel, to: to });
    }
    cab.draft.loom = { from: "", rel: "", to: "" };
    cab.focus = "loom";
    fileCab();
  }

  /* DEVOPS_PORT 20261213 fix: a note is found again by its id (note_id / chip id), never by the object it was
     when Edit was clicked. A save replaces cab.data, so the old object was gone and Edit/Drop missed it (the
     DevOps rail's "no slip"); a Keep then filed a second copy instead of changing the first. */
  function noteKey(n) {
    return String((n && (n.note_id || n.id)) || "");
  }

  function noteIndex(ref) {
    var notes = (cab.data && cab.data.notes) || [];
    var key = noteKey(ref);
    if (key) {
      for (var i = 0; i < notes.length; i++) if (noteKey(notes[i]) === key) return i;
    }
    return notes.indexOf(ref);
  }

  function blankNote() {
    return { edit: null, title: "", classification: "", body: "", on: "", rel: "", pins: "", threads: "" };
  }

  function commitNote(house) {
    rememberForm("note");
    var d = cab.draft.note;
    var title = String(d.title || "").trim();
    if (!title && !String(d.body || "").trim()) { say("Blank slip — nothing kept.", true); return; }
    if (!title) title = String(d.body).trim().split(/\n/)[0].slice(0, 60);
    if (!cab.data.notes) cab.data.notes = [];
    var at = d.edit ? noteIndex(d.edit) : -1;
    var now = at >= 0 ? cab.data.notes[at] : d.edit;
    var item = {
      note_id: now && now.note_id ? now.note_id : "",
      house: house,
      title: title,
      classification: String(d.classification || "").trim(),
      date: (now && now.date) || Math.floor(Date.now() / 1000),
      body: d.body || ""
    };
    if (now && now.spawned) item.spawned = now.spawned;
    if (cab.data.chips) {
      /* NOTE_CHIPS 20261021: chip fields ride along; rev guards stale saves. */
      if (now) { item.id = now.id; item.rev = now.rev; item.created = now.created; }
      item.on = d.on || "";
      item.rel = d.on ? (String(d.rel || "").trim() || "insight") : "";
      item.pins = String(d.pins || "").split(",").map(function (w) { return w.trim(); }).filter(Boolean);
      item.threads = String(d.threads || "").split("\n").map(function (ln) {
        var t = ln.trim();
        if (!t) return null;
        var sp = t.search(/\s/);
        return sp < 0 ? { rel: t, word: "" } : { rel: t.slice(0, sp), word: t.slice(sp).trim() };
      }).filter(Boolean);
    }
    if (at >= 0) cab.data.notes[at] = item;
    else cab.data.notes.push(item);
    cab.draft.note = blankNote();
    ui().note = "";
    var saidNote = (at >= 0 ? "kept " : "pinned ") + title;
    Promise.resolve(fileCab()).then(function (ok) { if (ok) say(saidNote); });
  }

  function dropNote(note) {
    var at = noteIndex(note);
    if (at < 0) { say("that slip is already gone", true); return; }
    var key = noteKey(note);
    if (cab.draft.note.edit && (noteKey(cab.draft.note.edit) === key || cab.draft.note.edit === note)) {
      cab.draft.note = blankNote();
      ui().note = "";
    }
    cab.data.notes.splice(at, 1);
    say("dropped slip");
    submitting = null; fileCab();
  }
  function noteById(id) {
    var notes = (cab.data && cab.data.notes) || [];
    for (var i = 0; i < notes.length; i++) if (notes[i].id === id) return notes[i];
    return null;
  }

  function relList() {
    var list = document.getElementById("tfc-rels");
    if (!list) { list = document.createElement("datalist"); list.id = "tfc-rels"; document.body.appendChild(list); }
    list.textContent = "";
    ((cab.data && cab.data.rels) || ["insight", "counter", "echo"]).forEach(function (r) {
      var o = document.createElement("option"); o.value = r; list.appendChild(o);
    });
    return list.id;
  }

  /* WWW_HOUSES 20261213: one house at a time, switched in one click from an always-visible tab strip
     (Alt+1..5 anywhere in CAB, Left/Right/Home/End on the strip). */
  function houseRows() {
    var named = {};
    (cab.data && cab.data.houses || []).forEach(function (h) { if (h && h.id) named[h.id] = h; });
    return HOUSE_ORDER.map(function (r) {
      var h = named[r[0]];
      return [r[0], (h && h.name) || r[1], (h && h.place) || r[2]];
    });
  }

  /* CAB_DRAWERS 20261227: "" means every drawer is closed. */
  function switchHouse(id, fromKeys) {
    if (id !== "" && !CAB_HINT[id]) return;
    if (id === cab.house) return;
    if (!guardPass && host.formGuard && host.formGuard(function () {
      guarded(function () { switchHouse(id, fromKeys); });
    })) { if (fromKeys) cab.tabFocus = ""; return; }
    cab.house = id;
    blankDrafts();
    cab.ui = null;
    if (fromKeys) cab.tabFocus = id;
    render();
  }

  function houseCount(house) {
    var bits = [];
    var d = cab.data || {};
    var plural = function (n, one, many) { return n + " " + (n === 1 ? one : many); };
    if (house === "cu") {
      var cu = d.cu || {};
      if ((cu.threads || []).length) bits.push(plural(cu.threads.length, "thread", "threads"));
      if ((cu.thoughts || []).length) bits.push(plural(cu.thoughts.length, "tag", "tags"));
      if ((cu.fields || []).length) bits.push(cu.fields.length + " meta");
    } else if (house === "tps") {
      var stamps = ((d.tps || {}).stamps || []).length;
      var eras = (cab.eras || []).length;
      if (stamps) bits.push(plural(stamps, "stamp", "stamps"));
      if (eras) bits.push(plural(eras, "event", "events"));
    } else {
      var fields = (((d[house] || {}).fields) || []).length;
      if (fields) bits.push(fields + " meta");
    }
    var slips = houseNotes(house).length;
    if (slips) bits.push(plural(slips, "slip", "slips"));
    return bits.join(" · ");
  }

  function drawerHead(r, n, open) {
    var head = el("button", "cab-drawer-head cab-tab" + (open ? " is-on" : ""));
    head.type = "button";
    head.id = "cab-drawer-head-" + r[0];
    head.setAttribute("data-house", r[0]);
    head.setAttribute("aria-expanded", open ? "true" : "false");
    head.setAttribute("aria-controls", "cab-drawer-" + r[0]);
    head.setAttribute("data-tip", (open ? "Close " : "Open ") + r[1] + " · " + r[2]);
    head.setAttribute("data-tip-keys", "Alt+" + (n + 1));
    head.appendChild(el("span", "cab-drawer-chev", open ? "▾" : "▸"));
    head.appendChild(el("b", "cab-tab-code cab-drawer-code", r[1]));
    head.appendChild(el("span", "cab-tab-name cab-drawer-name", r[2]));
    var count = houseCount(r[0]);
    if (count) head.appendChild(el("span", "cab-drawer-count", count));
    head.addEventListener("click", function () {
      cab.drawerFocus = r[0];
      switchHouse(open ? "" : r[0], false);
    });
    return head;
  }

  /* ArrowUp / ArrowDown (and Home / End) move between drawer headers; Enter / Space open or close. */
  function drawerKeys(e) {
    var heads = [].slice.call(document.querySelectorAll(".cab-drawer-head"));
    var i = heads.indexOf(e.target);
    if (i < 0) return;
    var to = e.key === "ArrowDown" ? Math.min(heads.length - 1, i + 1) : e.key === "ArrowUp" ? Math.max(0, i - 1)
      : e.key === "Home" ? 0 : e.key === "End" ? heads.length - 1 : -1;
    if (to < 0) return;
    e.preventDefault();
    try { heads[to].focus(); } catch (err) {}
  }

  document.addEventListener("keydown", function (e) {
    if (!e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    var m = /^Digit([1-5])$/.exec(e.code || "");
    if (!m || !cab.open || !cab.data) return;
    e.preventDefault();
    switchHouse(HOUSE_ORDER[Number(m[1]) - 1][0], true);
  });

  /* WWW_HOUSES 20261213: label/value memory (one shared cab_suggest.yaml with DATBOX) */
  var sug = null, sugAt = 0;
  function sugBox() {
    var box = document.getElementById("cabsug");
    if (!box) {
      box = document.createElement("div");
      box.id = "cabsug";
      box.hidden = true;
      document.body.appendChild(box);
    }
    return box;
  }
  function sugList(id, words) {
    var dl = document.getElementById(id);
    if (!dl) { dl = document.createElement("datalist"); dl.id = id; sugBox().appendChild(dl); }
    dl.textContent = "";
    (words || []).slice(-200).reverse().forEach(function (w) {
      var o = document.createElement("option");
      o.value = w;
      dl.appendChild(o);
    });
  }
  function paintSug() {
    ["io", "cu", "ab", "dx"].forEach(function (h) { sugList("cabsl-" + h, sug && sug[h] ? sug[h].labels : []); });
    if (!document.getElementById("cabsv")) sugList("cabsv", []);
  }
  function loadSug(force) {
    if (!force && sug && Date.now() - sugAt < 60000) return;
    sugAt = Date.now();
    api("/api/suggest").then(function (j) {
      if (j && j.ok) { sug = j.houses || {}; paintSug(); }
    }).catch(function () {});
  }
  function fillSugValues(house, label) {
    var row = (sug && sug[house]) || {};
    var vals = row.values || {};
    var lab = String(label || "").trim();
    var key = lab && (vals[lab] ? lab : Object.keys(vals).filter(function (k) { return k.toLowerCase() === lab.toLowerCase(); })[0]);
    var words = key ? vals[key] : (lab ? [] : [].concat.apply([], Object.keys(vals).map(function (k) { return vals[k]; })));
    sugList("cabsv", words);
  }

  /* DEVOPS_PORT 20261213: each house is its OIX DevOps rail (OIX_DEVOPS prod/www_sys librarian.js + term-*.css),
     ported into the www chrome: meta rows (type, label, EDIT/DROP at the right, value underneath); meta add/edit
     in a small dialog (CANCEL/CONFIRM); notes as an inline slip form (KEEP/cancel, "save" while editing); AB's
     handwritten slips, DX's dev notes on a yellow rule, CU's always-open FROM * REL > TO loom, TPS's dashed sheet
     and red STAMP. No section toggles: every form opens and closes on its own buttons.
     Held for later: lore cards, the SHELL / THIS PAGE switch, TPS events + cover sheet / routing, crate links. */
  var DV = {
    io: { kicker: "terminal.io sidecar", slip: "Archivist slip", meta: "Add Meta Data", hint: "e.g. author",
      ph: ["a note", "in the margin (optional)", "the card"], empty: "No fields on this bag yet. Add meta data." },
    ab: { kicker: "Blotter", slip: "Archivist slip", meta: "meta", hint: "e.g. faction",
      ph: ["a thought", "mindset (optional)", "the fragment"], empty: "No slips on this bag yet. Pin a thought." },
    dx: { kicker: "Dev notes", slip: "Pin dev note", meta: "Add Meta Data", hint: "e.g. product codes",
      ph: ["a dev note", "context (optional)", "the note"], empty: "No dev notes on this bag yet." },
    cu: { kicker: "loom", slip: "slip", meta: "meta", hint: "e.g. realm",
      ph: ["a note", "in the margin (optional)", "the note"], empty: "Nothing on this page yet. A thread or a tag." },
    tps: { kicker: "stamps", slip: "slip", meta: "", hint: "",
      ph: ["a note", "in the margin (optional)", "the note"], empty: "No stamps on this page yet. Stamp a when." }
  };
  var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

  function ui() {
    if (!cab.ui) cab.ui = { dlg: null, note: "", era: null };
    return cab.ui;
  }

  /* "15 October 2026, 8:13pm", the DevOps slip date */
  function slipWhen(ts) {
    var n = Number(ts);
    var d = new Date(n * 1000);
    if (!n || isNaN(d.getTime())) return "";
    var h = d.getHours(), m = d.getMinutes();
    return d.getDate() + " " + MONTHS[d.getMonth()] + " " + d.getFullYear() + ", " +
      ((h % 12) || 12) + ":" + (m < 10 ? "0" : "") + m + (h < 12 ? "am" : "pm");
  }

  function dvBtn(text, cls, on, title) {
    var b = el("button", cls, text);
    b.type = "button";
    if (title) b.title = title;
    if (on) b.addEventListener("click", on);
    return b;
  }

  function dvTools(onEdit, onDrop, extra) {
    var tools = el("span", "dv-tools");
    if (extra) tools.appendChild(extra);
    if (onEdit) tools.appendChild(dvBtn("edit", "dv-edit", onEdit, "edit"));
    if (onDrop) tools.appendChild(dvBtn("drop", "dv-drop", onDrop, "drop"));
    return tools;
  }

  function slot(input, name) {
    input.setAttribute("data-slot", name);
    return input;
  }

  function closeForms() {
    if (!guardPass && host.formGuard && host.formGuard(function () { guarded(function () { closeForms(); }); })) return;
    ui().dlg = null;
    ui().note = "";
    ui().era = null;
    ensureDraft();
    cab.draft.field = { edit: -1, type: "input", label: "", value: "" };
    cab.draft.stamp = { edit: -1, title: "", at: Math.floor(Date.now() / 1000), grain: "day" };
    cab.draft.note = blankNote();
  }

  /* ---- meta: rows + the small dialog ---- */
  function openMeta(house, index) {
    if (!guardPass && host.formGuard && host.formGuard(function () { guarded(function () { openMeta(house, index); }); })) return;
    var sec = cab.data[house] || { fields: [] };
    var field = index >= 0 ? (sec.fields || [])[index] : null;
    cab.draft.field = field
      ? { edit: index, type: field.type || "input", label: field.label || "", value: field.value }
      : { edit: -1, type: "input", label: "", value: "" };
    ui().dlg = { kind: "meta", house: house };
    cab.focus = "dlg";
    render();
  }

  function metaBlock(box, house) {
    var sec = cab.data[house] || (cab.data[house] = { fields: [] });
    if (!sec.fields) sec.fields = [];
    if (!sec.fields.length) return false;
    var blk = el("div", "dv-block dv-meta");
    blk.appendChild(el("div", "dv-head", "meta"));
    sec.fields.forEach(function (field, index) {
      var row = el("div", "dv-row");
      row.appendChild(el("span", "dv-type", field.type || "input"));
      row.appendChild(el("span", "dv-label", field.label || ""));
      row.appendChild(dvTools(function () { openMeta(house, index); }, function () {
        sec.fields.splice(index, 1);
        say("dropped field");
        submitting = null; fileCab();
      }));
      var vcell = el("span", "dv-value");
      var vlink = (field.type || "input") === "input" ? linkNode(field.value) : null;
      if (vlink) vcell.appendChild(vlink); else vcell.textContent = fmtField(field);
      row.appendChild(vcell);
      blk.appendChild(row);
    });
    box.appendChild(blk);
    return true;
  }

  function dialog(aside) {
    var dlg = ui().dlg;
    if (!dlg) return null;
    var shade = el("div", "dv-modal dv-inline");
    shade.setAttribute("role", "group");
    var card = el("form", "dv-modal-card");
    card.setAttribute("autocomplete", "off");
    var editing, commit;
    if (dlg.kind === "meta") {
      var d = cab.draft.field;
      editing = d.edit >= 0;
      card.appendChild(el("strong", "dv-modal-title", editing ? "Edit meta data" : "Add meta data"));
      card.appendChild(el("em", "dv-modal-onto", "onto this page"));
      /* WWW_HOUSES 20261213 kept: new fields are always a line; an old non-line field keeps its own kind */
      if (!(editing && d.type && d.type !== "input")) d.type = "input";
      card.appendChild(labeled("type", el("span", "dv-type-fixed", d.type)));
      var label = slot(lineInput(d.label, function (v) { d.label = v; }), "dlg");
      label.placeholder = DV[dlg.house].hint || "label";
      label.setAttribute("list", "cabsl-" + dlg.house);
      card.appendChild(labeled("label", label));
      var val = fieldValueControl(d);
      var valInput = val.tagName === "LABEL" ? val.querySelector("input") : val;
      if (valInput) slot(valInput, "dlg-value");
      card.appendChild(labeled("value", val));
      if (valInput && d.type === "input") typeahead(valInput, card);
      commit = function () { commitField(dlg.house); };
    } else {
      var s = cab.draft.stamp;
      editing = s.edit >= 0;
      card.appendChild(el("strong", "dv-modal-title", editing ? "Edit stamp" : "Stamp a when"));
      var title = slot(lineInput(s.title, function (v) { s.title = v; }), "dlg");
      title.placeholder = "imported on, last modified, …";
      card.appendChild(labeled("title", title));
      var when = document.createElement("input");
      when.type = "datetime-local";
      when.value = unixToLocal(s.at);
      when.addEventListener("input", function () { s.at = localToUnix(when.value); });
      card.appendChild(labeled("when", slot(when, "dlg-when")));
      card.appendChild(labeled("as known", slot(pickInput(GRAINS, s.grain || "day", function (v) { s.grain = v; }), "dlg-grain")));
      commit = commitStamp;
    }
    var acts = el("div", "dv-modal-actions");
    acts.appendChild(dvBtn("Cancel", "dv-cancel", function () { closeForms(); render(); }));
    var ok = el("button", "cab-add dv-ok", "Confirm");
    ok.type = "submit";
    acts.appendChild(ok);
    card.appendChild(acts);
    card.addEventListener("submit", function (e) { e.preventDefault(); commit(); });
    card.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { e.preventDefault(); closeForms(); render(); }
    });
    shade.appendChild(card);
    shade.setAttribute("aria-label", card.querySelector(".dv-modal-title").textContent);
    return shade;
  }
  /* POSHPASS 20261228: meta and stamp forms open inline, right under the toggle that opened them. */
  function placeInlineDialog(root) {
    var form = dialog(null);
    if (!form) return;
    var dlg = ui().dlg;
    var anchor = null;
    if (dlg.kind === "stamp") anchor = root.querySelector(".dv-clock");
    else if (dlg.house === "cu") anchor = root.querySelector(".dv-loom .dv-stitch");
    else anchor = root.querySelector(".dv-meta-add");
    if (anchor && anchor.closest && anchor.closest(".dv-shuttle, .dv-tps-row, .dv-actions")) anchor = anchor.closest(".dv-shuttle, .dv-tps-row, .dv-actions");
    if (anchor && anchor.parentNode) anchor.parentNode.insertBefore(form, anchor.nextSibling);
    else {
      var body = root.querySelector(".cab-drawer-body") || root;
      body.insertBefore(form, body.firstChild);
    }
  }

  /* ---- notes: the inline slip form + pinned slips ---- */
  function openNote(house, note) {
    if (!guardPass && host.formGuard && host.formGuard(function () { guarded(function () { openNote(house, note); }); })) return;
    if (note) {
      cab.draft.note = {
        edit: note,
        title: note.title || "",
        classification: note.classification || "",
        body: note.body || "",
        on: note.on || "",
        rel: note.rel || "",
        pins: (note.pins || []).join(", "),
        threads: (note.threads || []).map(function (t) { return (t.rel || "") + " " + (t.word || ""); }).join("\n")
      };
    } else if (cab.draft.note.edit) {
      cab.draft.note = blankNote();
    }
    ui().dlg = null;
    ui().note = house;
    cab.focus = "note";
    render();
  }

  function noteToggle(box, house) {
    var open = ui().note === house;
    var slipTog = dvBtn(DV[house].slip, "dv-toggle cab-form-tog" + (open ? " is-open" : ""), function () {
      if (open) { leaveForm(function () { cab.draft.note = blankNote(); ui().note = ""; render(); }); return; }
      openNote(house, null);
    });
    slipTog.setAttribute("aria-expanded", open ? "true" : "false");
    box.appendChild(slipTog);
  }

  function noteForm(box, house) {
    if (ui().note !== house) return;
    var d = cab.draft.note;
    var ph = DV[house].ph;
    var form = el("form", "dv-pad");
    form.setAttribute("autocomplete", "off");
    form.addEventListener("submit", function (e) { e.preventDefault(); commitNote(house); });
    if (d.on) {
      var par = noteById(d.on);
      form.appendChild(el("div", "dv-pad-on", "↳ on " + (par ? par.title : d.on)));
    }
    var title = slot(lineInput(d.title, function (v) { d.title = v; }), "note");
    title.className = "dv-pad-title";
    title.placeholder = ph[0];
    form.appendChild(title);
    var mind = slot(lineInput(d.classification, function (v) { d.classification = v; }), "note-mind");
    mind.className = "dv-pad-mind";
    mind.placeholder = ph[1];
    form.appendChild(mind);
    var body = slot(areaInput(d.body, function (v) { d.body = v; }), "note-body");
    body.className = "dv-pad-body";
    body.rows = 3;
    body.placeholder = ph[2];
    form.appendChild(body);
    if (d.on && cab.data.chips) {
      var rel = slot(lineInput(d.rel || "insight", function (v) { d.rel = v; }), "note-rel");
      rel.className = "dv-pad-mind";
      rel.setAttribute("list", relList());
      rel.title = "how this note answers the one it is on";
      form.appendChild(rel);
    }
    var tools = el("div", "dv-pad-tools");
    var keep = el("button", "cab-add dv-keep", d.edit ? "save" : "keep");
    keep.type = "submit";
    tools.appendChild(keep);
    tools.appendChild(dvBtn("cancel", "dv-pad-cancel", function () { leaveForm(function () { cab.draft.note = blankNote(); ui().note = ""; render(); }); }));
    form.appendChild(tools);
    form.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { e.preventDefault(); leaveForm(function () { cab.draft.note = blankNote(); ui().note = ""; render(); }); }
      else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); commitNote(house); }
    });
    box.appendChild(form);
  }

  function slipsBlock(box, house) {
    if (!cab.data.notes) cab.data.notes = [];
    var mine = houseNotes(house);
    if (!mine.length) return false;
    var blk = el("div", "dv-block dv-slips");
    blk.appendChild(el("div", "dv-head", "pinned"));
    mine.forEach(function (note, n) {
      var slip = el("article", "dv-slip dv-slip-n" + ((n % 3) + 1) + (note.old ? " is-old" : ""));
      slip.appendChild(el("div", "dv-slip-title", note.title || ""));
      if (note.on) {
        var up = noteById(note.on);
        slip.appendChild(el("div", "dv-slip-on", "↳ " + (note.rel || "insight") + " on " + (up ? up.title : note.on)));
      }
      if (note.body) slip.appendChild(el("p", "dv-slip-body", note.body));
      var meta = el("div", "dv-slip-meta");
      var when = slipWhen(note.date);
      if (when) meta.appendChild(el("time", "dv-when", when));
      if (note.classification) meta.appendChild(el("span", "dv-mind", note.classification));
      if (note.conflict) meta.appendChild(el("span", "cab-two", "⚠ two versions"));
      if (note.old) {
        meta.appendChild(el("span", "dv-mind", "old note (read-only)"));
      } else {
        var on = null;
        if (cab.data.chips && note.id) {
          on = dvBtn("↳", "dv-edit", function () {
            leaveForm(function () {
            cab.draft.note = blankNote();
            cab.draft.note.on = note.id;
            cab.draft.note.rel = "insight";
            ui().dlg = null;
            ui().note = house;
            cab.focus = "note";
            render();
            });
          }, "note on this");
        }
        var slipTools = dvTools(function () { openNote(house, note); }, function () { dropNote(note); }, on);
        slipTools.classList.add("dv-slip-tools");
        var slipBtns = slipTools.querySelectorAll("button");
        var slipSpecs = on ? [["noteOn", "Note on this"], ["edit", "Edit note"], ["drop", "Drop note"]] : [["edit", "Edit note"], ["drop", "Drop note"]];
        slipSpecs.forEach(function (spec, i) {
          var b = slipBtns[i];
          if (!b || !window.CabLux || !window.CabLux.svg) return;
          b.classList.add("dv-slip-ic");
          b.innerHTML = window.CabLux.svg(spec[0]);
          b.setAttribute("aria-label", spec[1]);
          b.setAttribute("data-tip", spec[1]);
        });
        meta.appendChild(slipTools);
      }
      slip.appendChild(meta);
      blk.appendChild(slip);
    });
    box.appendChild(blk);
    return true;
  }

  /* ---- CU: the loom (always open) + threads and tags ---- */
  function loomForm(aside) {
    ensureDraft();
    var sec = cab.data.cu || (cab.data.cu = { thoughts: [], threads: [] });
    var d = cab.draft.loom;
    var form = el("form", "dv-loom");
    form.setAttribute("autocomplete", "off");
    form.addEventListener("submit", function (e) { e.preventDefault(); commitLoom(); });
    var mast = el("div", "dv-loom-mast");
    mast.appendChild(el("span", "dv-loom-label", "loom"));
    var n = (sec.thoughts || []).length + (sec.threads || []).length;
    mast.appendChild(el("span", "dv-count", n + (n === 1 ? " tag" : " tags")));
    form.appendChild(mast);
    var tri = el("div", "dv-tri");
    var toInput = null;
    [["from", "a tag"], ["rel", ""], ["to", ""]].forEach(function (spec, i) {
      if (i) tri.appendChild(el("span", "dv-sep", i === 1 ? "*" : ">"));
      var lab = el("label", "dv-slot");
      lab.appendChild(el("span", "", spec[0]));
      var input = slot(lineInput(d[spec[0]], function (v) { d[spec[0]] = v; }), "loom-" + spec[0]);
      input.placeholder = spec[1];
      if (i === 0) input.setAttribute("data-draft", "loom");
      if (i === 2) toInput = input;
      lab.appendChild(input);
      tri.appendChild(lab);
    });
    form.appendChild(tri);
    if (toInput) typeahead(toInput, form);
    var shuttle = el("div", "dv-shuttle");
    var tie = el("button", "cab-add dv-tie", "thread");
    tie.type = "submit";
    shuttle.appendChild(tie);
    var cuMetaOpen = !!(ui().dlg && ui().dlg.kind === "meta" && ui().dlg.house === "cu" && cab.draft.field.edit < 0);
    var cuMeta = dvBtn("Add Meta Data", "dv-stitch cab-form-tog" + (cuMetaOpen ? " is-open" : ""), function () {
      if (cuMetaOpen) { closeForms(); render(); return; }
      openMeta("cu", -1);
    }, "add a meta field");
    cuMeta.setAttribute("aria-expanded", cuMetaOpen ? "true" : "false");
    shuttle.appendChild(cuMeta);
    var cuSlipOpen = ui().note === "cu";
    var cuSlip = dvBtn("Archivist slip", "dv-stitch cab-form-tog" + (cuSlipOpen ? " is-open" : ""), function () {
      if (cuSlipOpen) { leaveForm(function () { cab.draft.note = blankNote(); ui().note = ""; render(); }); return; }
      openNote("cu", null);
    }, "pin a slip");
    cuSlip.setAttribute("aria-expanded", cuSlipOpen ? "true" : "false");
    shuttle.appendChild(cuSlip);
    form.appendChild(shuttle);
    aside.appendChild(form);
  }

  function loomBlocks(box) {
    var sec = cab.data.cu || (cab.data.cu = { thoughts: [], threads: [] });
    if (!sec.thoughts) sec.thoughts = [];
    if (!sec.threads) sec.threads = [];
    var any = false;
    if (sec.threads.length) {
      any = true;
      var tb = el("div", "dv-block dv-cork dv-threads");
      tb.appendChild(el("div", "dv-head", "threads"));
      sec.threads.forEach(function (thread, index) {
        var pin = el("div", "dv-pin dv-thread");
        var endFrom = el("span", "dv-end"), endTo = el("span", "dv-end");
        var lf = linkNode(thread.from), lt = linkNode(thread.to);
        if (lf) endFrom.appendChild(lf); else endFrom.textContent = thread.from || "";
        if (lt) endTo.appendChild(lt); else endTo.textContent = thread.to || "";
        pin.appendChild(endFrom);
        pin.appendChild(el("span", "dv-sep", "*"));
        pin.appendChild(el("span", "dv-rel", thread.rel || "is"));
        pin.appendChild(el("span", "dv-sep", ">"));
        pin.appendChild(endTo);
        pin.appendChild(dvBtn("×", "dv-unpin", function () {
          sec.threads.splice(index, 1);
          say("unpinned thread");
          submitting = null; fileCab();
        }, "unpin"));
        tb.appendChild(pin);
      });
      box.appendChild(tb);
    }
    if (sec.thoughts.length) {
      any = true;
      var gb = el("div", "dv-block dv-cork");
      gb.appendChild(el("div", "dv-head", "tags"));
      sec.thoughts.forEach(function (thought, index) {
        var pin = el("div", "dv-pin");
        pin.appendChild(el("span", "dv-name", String(thought.leaf || thought.id || "").replace(/^#+\s*/, "")));
        pin.appendChild(dvBtn("×", "dv-unpin", function () {
          sec.thoughts.splice(index, 1);
          say("unpinned tag");
          submitting = null; fileCab();
        }, "unpin"));
        gb.appendChild(pin);
      });
      box.appendChild(gb);
    }
    return any;
  }

  /* ---- TPS: the dashed sheet, red STAMP, filed stamps ---- */
  function openStamp(index) {
    if (!guardPass && host.formGuard && host.formGuard(function () { guarded(function () { openStamp(index); }); })) return;
    var sec = cab.data.tps || { stamps: [] };
    var stamp = index >= 0 ? (sec.stamps || [])[index] : null;
    cab.draft.stamp = stamp
      ? { edit: index, title: stamp.title || "", at: stamp.at, grain: stamp.grain || "day" }
      : { edit: -1, title: "", at: Math.floor(Date.now() / 1000), grain: "day" };
    ui().note = "";
    ui().dlg = { kind: "stamp", house: "tps" };
    cab.focus = "dlg";
    render();
  }

  function tpsSheet(aside) {
    var sec = cab.data.tps || (cab.data.tps = { stamps: [] });
    if (!sec.stamps) sec.stamps = [];
    var sheet = el("div", "dv-tps-sheet");
    var mast = el("div", "dv-tps-mast");
    mast.appendChild(el("strong", "dv-tps-mark", "TPS"));
    mast.appendChild(el("span", "dv-tps-label", "stamps"));
    var n = sec.stamps.length;
    mast.appendChild(el("span", "dv-count", n + (n === 1 ? " date" : " dates")));
    sheet.appendChild(mast);
    var row = el("div", "dv-tps-row");
    var stampOpen = !!(ui().dlg && ui().dlg.kind === "stamp" && cab.draft.stamp.edit < 0);
    var stampTog = dvBtn("Stamp a when", "cab-add dv-clock cab-form-tog" + (stampOpen ? " is-open" : ""), function () {
      if (stampOpen) { closeForms(); render(); return; }
      openStamp(-1);
    }, "stamp a when");
    stampTog.setAttribute("aria-expanded", stampOpen ? "true" : "false");
    row.appendChild(stampTog);
    var tpsSlipOpen = ui().note === "tps";
    var tpsSlip = dvBtn("Archivist slip", "dv-stitch cab-form-tog" + (tpsSlipOpen ? " is-open" : ""), function () {
      if (tpsSlipOpen) { leaveForm(function () { cab.draft.note = blankNote(); ui().note = ""; render(); }); return; }
      openNote("tps", null);
    }, "pin a slip");
    tpsSlip.setAttribute("aria-expanded", tpsSlipOpen ? "true" : "false");
    row.appendChild(tpsSlip);
    sheet.appendChild(row);
    var eraOpen = !!ui().era;
    var eraTog = dvBtn("pin event", "dv-era-toggle cab-form-tog" + (eraOpen ? " is-open" : ""), function () {
      if (eraOpen) { leaveForm(function () { ui().era = null; render(); }); return; }
      openEra(null);
    }, "pin an event on this page");
    eraTog.setAttribute("aria-expanded", eraOpen ? "true" : "false");
    sheet.appendChild(eraTog);
    eraForm(sheet);
    aside.appendChild(sheet);
  }

  function filedBlock(box) {
    var sec = cab.data.tps || (cab.data.tps = { stamps: [] });
    if (!sec.stamps || !sec.stamps.length) return false;
    var card = el("div", "dv-filed");
    card.appendChild(el("div", "dv-filed-head", "filed"));
    sec.stamps.forEach(function (stamp, index) {
      var row = el("div", "dv-stamp");
      row.appendChild(el("span", "dv-stamp-title", stamp.title || ""));
      row.appendChild(dvTools(function () { openStamp(index); }, function () {
        sec.stamps.splice(index, 1);
        say("dropped stamp");
        submitting = null; fileCab();
      }));
      row.appendChild(el("span", "dv-stamp-when", slipWhen(stamp.at)));
      row.appendChild(el("span", "dv-stamp-at", grainName(stamp.grain).toLowerCase() + " · " + (stamp.at || "")));
      card.appendChild(row);
    });
    box.appendChild(card);
    return true;
  }

  /* ---- TPS events (DevOps PIN EVENT): event name, event code, perspective, what happened here.
     Kept in this page's meta.yaml under tps.eras through CAB's /api/eras (TFC keeps the key on its own saves). ---- */
  function blankEra() { return { edit: "", title: "", code: "", perspective: "", body: "" }; }
  function erasPath() {
    var w = host.where ? host.where() : null;
    return w && w.kind === "rosedoc" ? w.path : "";
  }
  function loadEras() {
    var p = erasPath();
    if (!p) { cab.eras = []; return; }
    api("/api/eras?path=" + encodeURIComponent(p)).then(function (j) {
      if (erasPath() !== p) return;
      cab.eras = j.ok ? (j.eras || []) : [];
      if (j.ok && cab.data && j.meta_sig && cab.data.meta_sig !== j.meta_sig) {
        if (!cab.dirty && !cab.saving && !(host.formDirty && host.formDirty())) {
          loadCab();
          return;
        }
        /* Keep the original signature so a save reports the conflict instead of overwriting. */
      }
      if (cab.open) render(); /* CAB_DRAWERS: the TPS drawer badge counts events even while closed */
    }).catch(function () {});
  }
  function saveEras(list, msg) {
    var p = erasPath();
    if (!p) return;
    if (cab.saving || cab.dirty) {
      say("Not saved: the cabinet has other changes that aren't saved yet.", true);
      return;
    }
    var submittedEra = ui().era;
    cab.saving = true;
    say("filing…");
    api("/api/eras?path=" + encodeURIComponent(p), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ eras: list, meta_sig: cab.data ? cab.data.meta_sig || "" : "" })
    }).then(function (j) {
      cab.saving = false;
      if (erasPath() !== p) return;
      if (!j || !j.ok) {
        j = j || {};
        var message = j.error || "could not file the event";
        cab.eventError = message;
        cab.pendingEvent = { list: list, msg: msg };
        if (submittedEra && !ui().era) ui().era = submittedEra;
        render();
        say("Not saved: " + message, true, !!document.getElementById("cabEventError"));
        return;
      }
      cab.eventError = "";
      cab.pendingEvent = null;
      cab.eras = j.eras || [];
      if (cab.data) cab.data.meta_sig = j.meta_sig;
      if (cab.base) cab.base.meta_sig = j.meta_sig;
      if (ui().era === submittedEra) ui().era = null;
      say(msg);
      render();
    }).catch(function () {
      cab.saving = false;
      if (erasPath() !== p) return;
      cab.eventError = "the cabinet did not answer";
      cab.pendingEvent = { list: list, msg: msg };
      render();
      say("Not saved: the cabinet did not answer. Your text is still here.", true, !!document.getElementById("cabEventError"));
    });
  }
  function openEra(era) {
    if (!guardPass && host.formGuard && host.formGuard(function () { guarded(function () { openEra(era); }); })) return;
    ui().dlg = null;
    ui().note = "";
    ui().era = era
      ? { edit: era.id, title: era.title || "", code: era.code || "", perspective: era.perspective || "", body: era.body || "" }
      : blankEra();
    cab.focus = "era";
    render();
  }
  function commitEra() {
    var d = ui().era;
    if (!d) return;
    var title = String(d.title || "").trim();
    var body = String(d.body || "").trim();
    if (!title) title = body.split("\n")[0].trim().slice(0, 80);
    if (!title) { say("need an event", true); return; }
    var list = (cab.eras || []).map(copyItem);
    var row = { title: title, code: String(d.code || "").trim(), perspective: String(d.perspective || "").trim(), body: body };
    if (d.edit) {
      var hit = false;
      list.forEach(function (e, i) {
        if (e.id === d.edit) { row.id = e.id; row.at = e.at; list[i] = row; hit = true; }
      });
      if (!hit) { say("that event is gone; reload the cabinets", true); return; }
    } else {
      list.push(row);
    }
    saveEras(list, d.edit ? "saved event" : "pinned event");
  }
  function eraForm(box) {
    var d = ui().era;
    if (!d) return;
    var form = el("form", "dv-era-pad");
    form.setAttribute("autocomplete", "off");
    form.addEventListener("submit", function (e) { e.preventDefault(); commitEra(); });
    var t = slot(lineInput(d.title, function (v) { d.title = v; }), "era");
    t.placeholder = "event name";
    form.appendChild(t);
    var c = slot(lineInput(d.code, function (v) { d.code = v; }), "era-code");
    c.placeholder = "event code (blank: next EV-###)";
    form.appendChild(c);
    var s = slot(lineInput(d.perspective, function (v) { d.perspective = v; }), "era-sit");
    s.placeholder = "perspective (optional)";
    form.appendChild(s);
    var b = slot(areaInput(d.body, function (v) { d.body = v; }), "era-body");
    b.rows = 3;
    b.placeholder = "what happened here";
    form.appendChild(b);
    var tools = el("div", "dv-pad-tools");
    var keep = el("button", "cab-add dv-keep", d.edit ? "save" : "keep");
    keep.type = "submit";
    tools.appendChild(keep);
    tools.appendChild(dvBtn("cancel", "dv-pad-cancel", function () { leaveForm(function () { ui().era = null; render(); }); }));
    form.appendChild(tools);
    form.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { e.preventDefault(); leaveForm(function () { ui().era = null; render(); }); }
      else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); commitEra(); }
    });
    box.appendChild(form);
  }
  function erasBlock(box) {
    var list = cab.eras || [];
    if (!list.length) return false;
    var blk = el("div", "dv-block dv-eras");
    blk.appendChild(el("div", "dv-head", "worldline"));
    list.forEach(function (era, n) {
      var slip = el("article", "dv-era dv-era-n" + ((n % 3) + 1));
      slip.appendChild(el("div", "dv-era-title", era.title || ""));
      if (era.code) slip.appendChild(el("p", "dv-era-code", era.code));
      if (era.body) slip.appendChild(el("p", "dv-era-body", era.body));
      var meta = el("div", "dv-era-meta");
      if (era.perspective) meta.appendChild(el("span", "dv-era-sit", era.perspective));
      var when = slipWhen(era.at);
      if (when) meta.appendChild(el("time", "dv-era-when", when));
      meta.appendChild(dvTools(function () { openEra(era); }, function () {
        saveEras((cab.eras || []).filter(function (e) { return e.id !== era.id; }).map(copyItem), "dropped event");
      }));
      slip.appendChild(meta);
      blk.appendChild(slip);
    });
    box.appendChild(blk);
    return true;
  }

  /* ---- the catalog composer (IO / AB / DX): kicker, slip toggle + pad, meta button ---- */
  function composer(aside, house) {
    var comp = el("div", "dv-composer");
    comp.appendChild(el("div", "dv-kicker", DV[house].kicker));
    noteToggle(comp, house);
    noteForm(comp, house);
    var acts = el("div", "dv-actions");
    var metaOpen = !!(ui().dlg && ui().dlg.kind === "meta" && ui().dlg.house === house && cab.draft.field.edit < 0);
    var metaTog = dvBtn(DV[house].meta, "cab-add dv-meta-add cab-form-tog" + (metaOpen ? " is-open" : ""), function () {
      if (metaOpen) { closeForms(); render(); return; }
      openMeta(house, -1);
    }, "add a meta field");
    metaTog.setAttribute("aria-expanded", metaOpen ? "true" : "false");
    acts.appendChild(metaTog);
    comp.appendChild(acts);
    aside.appendChild(comp);
  }
  function paintHouse(box, house) {
    if (house === "cu") loomForm(box);
    else if (house === "tps") tpsSheet(box);
    else composer(box, house);
    var body = el("div", "cab-body dv-stack");
    if (house === "cu" || house === "tps") noteForm(body, house);
    var bag = el("div", "dv-bag");
    var any = false;
    if (house === "cu") {
      any = loomBlocks(bag) || any;
      any = metaBlock(bag, "cu") || any;
      any = slipsBlock(bag, house) || any;
    } else if (house === "tps") {
      any = erasBlock(bag) || any;
      any = filedBlock(bag) || any;
      any = slipsBlock(bag, house) || any;
    } else {
      any = slipsBlock(bag, house) || any;
      any = metaBlock(bag, house) || any;
    }
    if (!any) bag.appendChild(el("p", "dv-empty", DV[house].empty));
    body.appendChild(bag);
    box.appendChild(body);
  }

  function paintCab() {
    paintSug();
    loadSug(false);
    ensureDraft();
    var house = cab.house === "" ? "" : (CAB_HINT[cab.house] ? cab.house : "io");
    cab.house = house;
    var aside = el("aside", "sidecar dv-rail cab-stack");
    aside.setAttribute("data-house", house || "none");
    aside.title = "";
    paintSaveError(aside);
    if (cab.eventError) {
      var eventBox = el("div", "cab-stale cab-save-error");
      eventBox.id = "cabEventError";
      eventBox.setAttribute("role", "alert");
      eventBox.appendChild(el("strong", "", "Not saved"));
      eventBox.appendChild(el("p", "", cab.eventError));
      if (cab.pendingEvent) {
        var pendingEvent = cab.pendingEvent;
        eventBox.appendChild(dvBtn("Try again", "ghost", function () { saveEras(pendingEvent.list, pendingEvent.msg); }));
        eventBox.appendChild(dvBtn("Discard event changes", "ghost", function () {
          host.formGuard(function () { discardUnsaved(); }, true);
        }));
      }
      aside.appendChild(eventBox);
    }
    paintStaleNote(aside);
    var stack = el("div", "cab-drawers");
    stack.addEventListener("keydown", drawerKeys);
    houseRows().forEach(function (r, n) {
      var open = r[0] === house;
      var drawer = el("section", "cab-drawer" + (open ? " is-open" : ""));
      drawer.setAttribute("data-house", r[0]);
      drawer.appendChild(drawerHead(r, n, open));
      if (open) {
        var panel = el("div", "cab-drawer-body");
        panel.id = "cab-drawer-" + r[0];
        panel.setAttribute("role", "region");
        panel.setAttribute("aria-labelledby", "cab-drawer-head-" + r[0]);
        paintHouse(panel, r[0]);
        drawer.appendChild(panel);
      }
      stack.appendChild(drawer);
    });
    aside.appendChild(stack);
    if (house) placeInlineDialog(aside);
    var want = cab.tabFocus || cab.drawerFocus;
    cab.tabFocus = "";
    cab.drawerFocus = "";
    if (want) {
      setTimeout(function () { /* the panel is in the page by now */
        var tab = document.querySelector('.cab-drawer-head[data-house="' + want + '"]');
        if (tab && !(document.activeElement && document.activeElement.closest && document.activeElement.closest(".dv-pad, .dv-loom, .dv-modal"))) {
          try { tab.focus({ preventScroll: true }); } catch (e) {}
        }
      }, 0);
    }
    if (cab.focus) {
      var slotName = cab.focus;
      cab.focus = "";
      setTimeout(function () { /* the panel is in the page by now */
        var sl = document.querySelector('.dv-rail [data-slot="' + slotName + '"]');
        if (sl && sl.focus) { try { sl.focus(); } catch (e) {} }
      }, 0);
    }
    return aside;
  }
  function toggleCab() {
    if (cab.open) { cab.open = false; render(); return; }
    if (cab.data && cab.rel === state.selected) { cab.open = true; render(); return; }
    loadCab();
  }

  function cloneCab(j) {
    return JSON.parse(JSON.stringify(j || {}));
  }

  function sameVal(a, b) {
    return JSON.stringify(a) === JSON.stringify(b);
  }

  function copyItem(item) {
    return item == null ? item : JSON.parse(JSON.stringify(item));
  }

  function indexBy(arr, keyFn) {
    var map = {};
    (arr || []).forEach(function (item, i) {
      var k = keyFn(item, i);
      if (k === "") k = "__blank__" + i;
      if (map[k] === undefined) map[k] = item;
      else map[k + "#" + i] = item;
    });
    return map;
  }

  function fieldKey(f) {
    return String((f && f.type) || "input") + "\n" + String((f && f.label) || "");
  }

  function stampKey(s) {
    if (s && s.id) return String(s.id);
    return String((s && s.title) || "") + "|" + String((s && s.at) || "") + "|" + String((s && s.grain) || "");
  }

  function thoughtKey(t) {
    return String((t && (t.leaf || t.id)) || "").toLowerCase();
  }

  function threadKey(t) {
    return String((t && t.from) || "") + "*" + String((t && t.rel) || "") + ">" + String((t && t.to) || "");
  }

  function makeClash(kind, house, key, yours, theirs) {
    var label = key;
    var sample = yours || theirs || {};
    if (sample.label) label = sample.label;
    else if (sample.title) label = sample.title;
    else if (sample.leaf) label = sample.leaf;
    else if (kind === "thread") label = threadKey(sample) || key;
    return {
      id: kind + ":" + house + ":" + key,
      kind: kind,
      house: house,
      key: key,
      label: String(label || kind),
      yours: yours == null ? null : copyItem(yours),
      theirs: theirs == null ? null : copyItem(theirs),
      pick: "yours"
    };
  }

  function mergeList(baseArr, mineArr, theirsArr, keyFn, kind, house, clashes) {
    var baseM = indexBy(baseArr, keyFn);
    var mineM = indexBy(mineArr, keyFn);
    var theirsM = indexBy(theirsArr, keyFn);
    var seen = {};
    var out = [];
    function consider(k) {
      if (seen[k]) return;
      seen[k] = true;
      var b = baseM[k], m = mineM[k], t = theirsM[k];
      var hadB = b !== undefined, hadM = m !== undefined, hadT = t !== undefined;
      if (hadM && hadT && sameVal(m, t)) { out.push(copyItem(m)); return; }
      if (hadM && !hadB && !hadT) { out.push(copyItem(m)); return; }
      if (hadT && !hadB && !hadM) { out.push(copyItem(t)); return; }
      if (hadB && !hadM && hadT && sameVal(t, b)) return;
      if (hadB && hadM && !hadT && sameVal(m, b)) return;
      if (hadM && !hadT && hadB && !sameVal(m, b)) {
        clashes.push(makeClash(kind, house, k, m, null));
        out.push(copyItem(m));
        return;
      }
      if (hadT && !hadM && hadB && !sameVal(t, b)) {
        clashes.push(makeClash(kind, house, k, null, t));
        return;
      }
      if (hadM && hadT && hadB) {
        if (sameVal(m, b)) { out.push(copyItem(t)); return; }
        if (sameVal(t, b)) { out.push(copyItem(m)); return; }
        clashes.push(makeClash(kind, house, k, m, t));
        out.push(copyItem(m));
        return;
      }
      if (hadM && hadT && !hadB && !sameVal(m, t)) {
        clashes.push(makeClash(kind, house, k, m, t));
        out.push(copyItem(m));
        return;
      }
      if (hadM) out.push(copyItem(m));
      else if (hadT) out.push(copyItem(t));
    }
    (theirsArr || []).forEach(function (item, i) { consider(keyFn(item, i)); });
    (mineArr || []).forEach(function (item, i) { consider(keyFn(item, i)); });
    return out;
  }

  function noteId(n) {
    return String((n && (n.id || n.note_id)) || "");
  }

  function noteContent(n) {
    if (!n) return null;
    return {
      title: n.title || "",
      body: n.body || "",
      classification: n.classification || "",
      house: n.house || ""
    };
  }

  function mergeNotes(baseNotes, mineNotes, theirsNotes, clashes) {
    var baseM = indexBy(baseNotes, noteId);
    var mineM = indexBy(mineNotes, noteId);
    var out = [];
    var seen = {};
    function keepMine(t, m) {
      var kept = copyItem(m);
      if (t && t.rev != null) kept.rev = t.rev;
      if (t) {
        ["id", "hash", "created", "type"].forEach(function (k) {
          if ((kept[k] == null || kept[k] === "") && t[k] != null) kept[k] = t[k];
        });
      }
      out.push(kept);
    }
    (theirsNotes || []).forEach(function (t) {
      var k = noteId(t);
      if (!k || t.old || String(k).indexOf("old-") === 0) { out.push(copyItem(t)); return; }
      seen[k] = true;
      var b = baseM[k], m = mineM[k];
      if (m === undefined) {
        if (b !== undefined && !sameVal(noteContent(t), noteContent(b))) {
          clashes.push(makeClash("note", t.house || "", k, null, t));
        }
        return;
      }
      if (sameVal(noteContent(m), noteContent(t))) { keepMine(t, m); return; }
      if (b !== undefined && sameVal(noteContent(m), noteContent(b))) { out.push(copyItem(t)); return; }
      if (b !== undefined && sameVal(noteContent(t), noteContent(b))) { keepMine(t, m); return; }
      clashes.push(makeClash("note", (m && m.house) || t.house || "", k, m, t));
      keepMine(t, m);
    });
    (mineNotes || []).forEach(function (m) {
      var k = noteId(m);
      if (m.old || (k && String(k).indexOf("old-") === 0)) return;
      if (k && seen[k]) return;
      out.push(copyItem(m));
    });
    return out;
  }

  function applyClashValue(clash, val) {
    if (!cab.data) return;
    if (clash.kind === "field") {
      var house = clash.house === "cu" ? "cu" : clash.house;
      var sec = cab.data[house] || (cab.data[house] = { fields: [] });
      if (!sec.fields) sec.fields = [];
      var idx = -1;
      sec.fields.forEach(function (f, i) { if (fieldKey(f) === clash.key) idx = i; });
      if (val == null) { if (idx >= 0) sec.fields.splice(idx, 1); }
      else if (idx >= 0) sec.fields[idx] = copyItem(val);
      else sec.fields.push(copyItem(val));
      return;
    }
    if (clash.kind === "stamp") {
      var tps = cab.data.tps || (cab.data.tps = { stamps: [] });
      if (!tps.stamps) tps.stamps = [];
      var si = -1;
      tps.stamps.forEach(function (s, i) { if (stampKey(s) === clash.key) si = i; });
      if (val == null) { if (si >= 0) tps.stamps.splice(si, 1); }
      else if (si >= 0) tps.stamps[si] = copyItem(val);
      else tps.stamps.push(copyItem(val));
      return;
    }
    if (clash.kind === "thought") {
      var cu = cab.data.cu || (cab.data.cu = { thoughts: [], threads: [] });
      if (!cu.thoughts) cu.thoughts = [];
      var ti = -1;
      cu.thoughts.forEach(function (t, i) { if (thoughtKey(t) === clash.key) ti = i; });
      if (val == null) { if (ti >= 0) cu.thoughts.splice(ti, 1); }
      else if (ti >= 0) cu.thoughts[ti] = copyItem(val);
      else cu.thoughts.push(copyItem(val));
      return;
    }
    if (clash.kind === "thread") {
      var cu2 = cab.data.cu || (cab.data.cu = { thoughts: [], threads: [] });
      if (!cu2.threads) cu2.threads = [];
      var thi = -1;
      cu2.threads.forEach(function (t, i) { if (threadKey(t) === clash.key) thi = i; });
      if (val == null) { if (thi >= 0) cu2.threads.splice(thi, 1); }
      else if (thi >= 0) cu2.threads[thi] = copyItem(val);
      else cu2.threads.push(copyItem(val));
      return;
    }
    if (clash.kind === "note") {
      if (!cab.data.notes) cab.data.notes = [];
      var ni = -1;
      cab.data.notes.forEach(function (n, i) { if (noteId(n) === clash.key) ni = i; });
      if (val == null) { if (ni >= 0) cab.data.notes.splice(ni, 1); }
      else if (ni >= 0) {
        var kept = copyItem(val);
        if (cab.data.notes[ni].rev != null) kept.rev = cab.data.notes[ni].rev;
        cab.data.notes[ni] = kept;
      } else cab.data.notes.push(copyItem(val));
    }
  }

  function pickClash(id, side) {
    if (!cab.clashes) return;
    cab.clashes.forEach(function (c) {
      if (c.id !== id) return;
      c.pick = side;
      applyClashValue(c, side === "theirs" ? c.theirs : c.yours);
    });
    cab.dirty = true;
    render();
  }

  function cabinetsQuery(cid, rel) {
    return "/api/tfc/cabinets" + "?c=" + encodeURIComponent(cid) + "&p=" + encodeURIComponent(rel);
  }

  function reloadAndReapply() {
    if (!cab.rel) return Promise.resolve();
    loadEras();
    var pending = cloneCab(cab.data);
    var base = cab.base ? cloneCab(cab.base) : cloneCab(pending);
    var cid = state.cid;
    var rel = cab.rel;
    return api(cabinetsQuery(cid, rel)).then(function (j) {
      if (state.cid !== cid || cab.rel !== rel) return;
      if (!j.ok) { say(j.error || "could not reload the cabinets", true); return; }
      var clashes = [];
      var merged = cloneCab(j);
      ["io", "ab", "dx"].forEach(function (h) {
        merged[h] = merged[h] || { fields: [] };
        pending[h] = pending[h] || { fields: [] };
        base[h] = base[h] || { fields: [] };
        merged[h].fields = mergeList(base[h].fields, pending[h].fields, merged[h].fields, fieldKey, "field", h, clashes);
      });
      merged.cu = merged.cu || { thoughts: [], threads: [], fields: [] };
      pending.cu = pending.cu || { thoughts: [], threads: [], fields: [] };
      base.cu = base.cu || { thoughts: [], threads: [], fields: [] };
      merged.cu.fields = mergeList(base.cu.fields || [], pending.cu.fields || [], merged.cu.fields || [], fieldKey, "field", "cu", clashes);
      merged.cu.thoughts = mergeList(base.cu.thoughts || [], pending.cu.thoughts || [], merged.cu.thoughts || [], thoughtKey, "thought", "cu", clashes);
      merged.cu.threads = mergeList(base.cu.threads || [], pending.cu.threads || [], merged.cu.threads || [], threadKey, "thread", "cu", clashes);
      merged.tps = merged.tps || { stamps: [] };
      pending.tps = pending.tps || { stamps: [] };
      base.tps = base.tps || { stamps: [] };
      merged.tps.stamps = mergeList(base.tps.stamps || [], pending.tps.stamps || [], merged.tps.stamps || [], stampKey, "stamp", "tps", clashes);
      merged.notes = mergeNotes(base.notes || [], pending.notes || [], j.notes || [], clashes);
      cab.data = merged;
      cab.base = cloneCab(j);
      cab.stale = false;
      cab.staleMsg = "";
      cab.clashes = clashes;
      cab.dirty = true;
      say(clashes.length ? "reapplied your edits; some fields conflict" : "reapplied your edits");
      render();
    }).catch(function () { say("the cabinet did not answer", true); });
  }

  function restoreStash(stash) {
    if (!stash || !stash.payload || !cab.data) return;
    var pending = cloneCab(stash.payload);
    cab.data.io = pending.io || cab.data.io;
    cab.data.ab = pending.ab || cab.data.ab;
    cab.data.dx = pending.dx || cab.data.dx;
    cab.data.tps = pending.tps || cab.data.tps;
    if (pending.cu) cab.data.cu = pending.cu;
    if (pending.notes) cab.data.notes = pending.notes;
    if (cab.base) {
      cab.data.meta_sig = cab.base.meta_sig;
      cab.data.cu_sig = cab.base.cu_sig;
      cab.data.notes_sig = cab.base.notes_sig;
    }
    cab.dirty = true;
    say("restored a recoverable copy; review and file it");
    render();
  }

  function paintSaveError(aside) {
    if (!cab.saveError) return;
    if (!cab.dirty && !(host.formDirty && host.formDirty())) return;
    var box = el("div", "cab-stale cab-save-error");
    box.id = "cabSaveError";
    box.setAttribute("role", "alert");
    box.appendChild(el("strong", "", "Not saved"));
    box.appendChild(el("p", "", cab.saveError));
    box.appendChild(el("p", "", "Your changes are still here. You can copy them, try again, or discard them."));
    if (cab.dirty && !cab.stale) {
      box.appendChild(dvBtn("Try again", "ghost", function () {
        if (cabSave) return;
        activeSubmission = null;
        saveCab();
      }));
    }
    box.appendChild(dvBtn("Discard changes", "ghost", function () {
      host.formGuard(function () { discardUnsaved(); }, true);
    }));
    aside.appendChild(box);
  }

  function paintStaleNote(aside) {
    var hasStash = cab.data && cab.data.stashes && cab.data.stashes.length;
    var hasClash = cab.clashes && cab.clashes.length;
    if (!cab.stale && !hasClash && !hasStash) return;
    var note = el("div", "cab-stale");
    if (cab.stale) {
      note.appendChild(el("p", "", cab.staleMsg || "changed since you opened it"));
      var btn = el("button", "ghost", "Reload");
      btn.type = "button";
      btn.addEventListener("click", function () { reloadAndReapply(); });
      note.appendChild(btn);
    }
    if (hasClash) {
      cab.clashes.forEach(function (c) {
        var row = el("div", "cab-clash");
        row.appendChild(el("p", "", (c.label || c.kind) + " — pick yours or theirs"));
        var y = el("button", c.pick === "yours" ? "go" : "ghost", "Yours");
        var t = el("button", c.pick === "theirs" ? "go" : "ghost", "Theirs");
        y.type = "button";
        t.type = "button";
        y.addEventListener("click", function () { pickClash(c.id, "yours"); });
        t.addEventListener("click", function () { pickClash(c.id, "theirs"); });
        row.appendChild(y);
        row.appendChild(t);
        note.appendChild(row);
      });
    }
    if (hasStash) {
      var sh = el("div", "cab-shadows");
      sh.appendChild(el("h3", "", "recoverable copies"));
      cab.data.stashes.forEach(function (s) {
        var row = el("div", "cab-print");
        var when = (typeof fmtWhen === "function" && s.saved_at) ? fmtWhen(s.saved_at) : "";
        row.appendChild(el("div", "cab-meta", (s.error || "turned away") + (when ? " · " + when : "")));
        var rb = el("button", "ghost", "Restore this copy");
        rb.type = "button";
        rb.addEventListener("click", function () { restoreStash(s); });
        row.appendChild(rb);
        sh.appendChild(row);
      });
      note.appendChild(sh);
    }
    aside.appendChild(note);
  }

  function loadCab() {
    var cid = state.cid;
    var rel = state.selected;
    if (!rel) return;
    cab.open = true;
    cab.rel = rel;
    say("");
    api("/api/tfc/cabinets?c=" + encodeURIComponent(cid) + "&p=" + encodeURIComponent(rel)).then(function (j) {
      if (state.cid !== cid || state.selected !== rel) return;
      if (cab.dirty || cab.saving || (cab.data && host.formDirty && host.formDirty())) return;
      if (!j.ok) { say(j.error || "could not read the cabinets", true); cab.open = false; render(); return; }
      cab.saveError = "";
      cab.restoredRefusal = false;
      cab.data = j;
      cab.base = cloneCab(j);
      cab.dirty = false;
      cab.stale = false;
      cab.staleMsg = "";
      cab.clashes = [];
      render();
      loadEras();
    }).catch(function () { say("the cabinet did not answer", true); });
  }

  var cabSave = null;
  var cabSaveAgain = false;

  /* Send only the houses she changed. Untouched parts of the card stay as datBOX or another app wrote them. */
  function savePayload() {
    var data = cab.data, base = cab.base;
    if (!base) return cloneCab(data);
    var out = { meta_sig: data.meta_sig, cu_sig: data.cu_sig };
    function copy(v) { return JSON.parse(JSON.stringify(v)); }
    ["io", "ab", "dx", "tps"].forEach(function (h) {
      if (data[h] !== undefined && !sameVal(data[h], base[h])) out[h] = copy(data[h]);
    });
    var cu = data.cu || {}, oldCu = base.cu || {}, changedCu = {};
    ["fields", "thoughts", "threads"].forEach(function (k) {
      if (cu[k] !== undefined && !sameVal(cu[k], oldCu[k])) changedCu[k] = copy(cu[k]);
    });
    if (Object.keys(changedCu).length) out.cu = changedCu;
    if (data.notes !== undefined && !sameVal(data.notes, base.notes)) {
      out.notes = copy(data.notes);
      if (data.notes_sig !== undefined) out.notes_sig = data.notes_sig;
    }
    return out;
  }

  function failedSave(message, j) {
    cab.dirty = true;
    cab.saveError = message || "could not save the cabinets";
    if (j && j.stale) {
      cab.stale = true;
      cab.staleMsg = cab.saveError;
    }
  }

  function announceRefusal() {
    if (!cab.saveError) return;
    say("Not saved: " + cab.saveError, true, !!document.getElementById("cabSaveError"));
  }

  function restoreSubmission(sub) {
    if (!sub || sub.rel !== cab.rel || sub.cid !== state.cid) return;
    if (sub.version !== cab.editVersion || sub.house !== cab.house) return;
    if (host.formDirty && host.formDirty()) return; /* she has started typing something else */
    cab.data = sub.data;
    cab.draft = sub.draft;
    cab.ui = sub.ui;
    cab.dirty = sub.dirty; /* the restored form itself now holds the unsaved text */
    cab.restoredRefusal = true;
    cab.focus = sub.kind === "note" ? "note" : sub.kind === "loom" ? "loom" : "dlg-value";
  }

  function saveCab() {
    if (!cab.data || !cab.rel) return Promise.resolve(false);
    if (cabSave) {
      cabSaveAgain = true;
      return cabSave;
    }
    var cid = state.cid;
    var first = activeSubmission;
    activeSubmission = null;
    function run() {
      cabSaveAgain = false;
      var rel = cab.rel;
      var version = cab.editVersion || 0;
      var payload = JSON.stringify(savePayload());
      cab.saving = true;
      return Promise.resolve().then(function () {
        return api("/api/tfc/cabinets?c=" + encodeURIComponent(cid) + "&p=" + encodeURIComponent(rel), {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: payload
        });
      }).then(function (j) {
        j = j || { ok: false, error: "bad reply" };
        if (state.cid !== cid || cab.rel !== rel) {
          cabSave = null;
          cab.saving = false;
          return false;
        }
        if (!j.ok) {
          cabSave = null;
          cabSaveAgain = false;
          cab.saving = false;
          failedSave(j.error, j);
          restoreSubmission(first);
          render();
          announceRefusal();
          return false;
        }
        var newer = cabSaveAgain || (cab.editVersion || 0) !== version;
        if (newer && cab.data && cab.rel) {
          ["meta_sig", "cu_sig", "notes_sig"].forEach(function (k) {
            if (j[k] !== undefined) cab.data[k] = j[k];
          });
          cab.base = cloneCab(j);
          first = null;
          return run();
        }
        cabSave = null;
        cab.saving = false;
        cab.data = j;
        cab.base = cloneCab(j);
        cab.dirty = false;
        cab.stale = false;
        cab.staleMsg = "";
        cab.saveError = "";
        cab.restoredRefusal = false;
        cab.clashes = [];
        if (state.cid === cid && state.selected === rel && cab.open) render();
        say("filed");
        return true;
      }).catch(function () {
        cabSave = null;
        cabSaveAgain = false;
        cab.saving = false;
        if (state.cid === cid && cab.rel === rel) {
          failedSave("the cabinet did not answer. Your text is still here.", null);
          restoreSubmission(first);
          render();
          announceRefusal();
        }
        return false;
      });
    }
    cab.saving = true;
    cabSave = run();
    return cabSave;
  }

  function discardUnsaved() {
    if (cabSave) return;
    if (cab.base) cab.data = cloneCab(cab.base);
    cab.dirty = false;
    cab.stale = false;
    cab.staleMsg = "";
    cab.saveError = "";
    cab.restoredRefusal = false;
    cab.clashes = [];
    cab.eventError = "";
    cab.pendingEvent = null;
    submitting = null;
    activeSubmission = null;
    cab.focus = "";
    cab.draft = null;
    cab.ui = null;
    say("");
    render();
    if (cab.data) loadCab();
  }

  /* ---- end REUSED ---- */
  function resetForms() {
    if (!cab.data) return;
    guarded(closeForms);
    blankDrafts();
    cab.ui = null;
    cab.focus = "";
    cab.pendingEvent = null;
    cab.eventError = "";
    if (cab.dirty && cab.base) {
      cab.data = cloneCab(cab.base);
      cab.dirty = false;
      cab.stale = false;
      cab.staleMsg = "";
      cab.clashes = [];
    }
    if (!cab.dirty) { cab.saveError = ""; cab.restoredRefusal = false; }
    submitting = null;
    activeSubmission = null;
  }

  function clearSubmissions() {
    submitting = null;
    activeSubmission = null;
  }
  function saveShortcut() {
    if (!cab.data || cab.saving) return;
    ensureDraft();
    var u = ui();
    if (u.dlg) {
      if (u.dlg.kind === "meta") commitField(u.dlg.house); else commitStamp();
      return;
    }
    if (u.note) { commitNote(u.note); return; }
    if (u.era) {
      var e = u.era;
      if (cab.pendingEvent && !cab.pendingEvent.retryOnly) { /* use the form's current text */ }
      commitEra(); return;
    }
    var loom = cab.draft.loom;
    if (cab.house === "cu" && loom && [loom.from, loom.rel, loom.to].some(function (v) { return String(v || "").trim(); })) {
      commitLoom(); return;
    }
    if (cab.dirty) { activeSubmission = null; saveCab(); }
  }
  return { paintCab: paintCab, loadCab: loadCab, saveCab: saveCab, blankDrafts: blankDrafts,
           resetForms: resetForms, saveShortcut: saveShortcut, discardUnsaved: discardUnsaved,
           clearSubmissions: clearSubmissions };
};
