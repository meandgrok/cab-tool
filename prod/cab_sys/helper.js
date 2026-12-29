/* CAB · cc.cab · word helper strip (WORDHELPER 20261112, WORDHELPER2 20261112)
 * A tuckable strip under the cabinet. You talk loosely; CAB's rule-based parser
 * turns it into threads (word * relation > word), meaning fields, and notes for a
 * cabinet. A free local model (Ollama, loopback only) is only asked about bits the
 * parser couldn't place, and those stay "unsure" until you pick thread / note / field.
 * Nothing is saved until you press Apply, and Apply uses the normal cabinet save
 * (saveCab -> PUT /api/tfc/cabinets), so the stale (409) guard still holds.
 * Training log (cab-helper): each Apply/Discard adds one JSONL line (ids only).
 *
 * ASKCLAUDE 20261128 / ASKGROK 20261128: a provider toggle, Claude | Grok | Ollama. In Claude or
 * Grok mode the strip is a plain multi-turn chat about the open page (POST /api/helper/chat).
 *
 * FILING 20261128: Claude or Grok can propose filings (propose_filing tool). They show as a card of
 * ticked rows under its reply; rows that already exist or would change something can't be ticked.
 * Apply posts only the ticked rows to /api/helper/file (backup + hash check + add-only tfc save).
 */
window.CabHelper = function (host) {
  "use strict";
  var cab = host.cab, el = host.el, api = host.api;
  var root = document.getElementById("helper");
  var KEY = "cab.helper.open", KEY_MODEL = "cab.helper.model", KEY_LOG = "cab.helper.log";
  var KEY_PROV = "cab.helper.provider", KEY_CMODEL = "cab.helper.claude.model", KEY_ACK = "cab.helper.claude.ack", KEY_ACK_GROK = "cab.helper.grok.ack";
  var hs = {
    open: localStorage.getItem(KEY) === "1",
    pick: localStorage.getItem(KEY_MODEL) || "",
    log: localStorage.getItem(KEY_LOG) !== "0",
    text: "", busy: false, started: 0, status: null,
    reply: "", ask: "", err: "", warn: "", skipped: [],
    plan: null, rel: "", picks: [], secs: 0, done: "",
    sent: "", clauses: [], modelUsed: "", houses: [],
    prov: localStorage.getItem(KEY_PROV) || "",
    cpick: localStorage.getItem(KEY_CMODEL) || "",
    ack: localStorage.getItem(KEY_ACK) === "1",
    ackGrok: localStorage.getItem(KEY_ACK_GROK) === "1"
  };
  /* ASKCLAUDE: one chat per open page; it starts over when you move to another page */
  var ch = { rel: "", gen: 0, msgs: [], text: "", busy: false, started: 0, err: "", usd: 0, sent: false,
    prop: null, filing: false, filed: "" };
  var timer = null;
  var HOUSE = { io: "IO", cu: "CU", ab: "AB", dx: "DX", tps: "TPS" };
  var EXAMPLE = "glim sounds like glimmer, it can mean a quick look, it's connected to lantern. Write a note to look up lantern myths on the AB cabinet.";

  function visible() {
    var w = host.where();
    return !!(w && w.kind === "rosedoc" && cab.data && cab.open);
  }

  function checkStatus() {
    api("/api/helper/status").then(function (j) {
      hs.status = j;
      if (!hs.pick || !(j.models || {})[hs.pick]) hs.pick = j.default || "fast";
      paint();
    }).catch(function () { hs.status = { ok: false, up: false, message: "CAB did not answer" }; paint(); });
  }

  function provider() {
    if (hs.prov === "claude" || hs.prov === "grok" || hs.prov === "ollama") return hs.prov;
    return (hs.status && hs.status.claude && hs.status.claude.has_key) ? "claude" : "ollama";
  }

  function isChat() { return provider() === "claude" || provider() === "grok"; }

  function chatInfo() {
    if (provider() === "grok") {
      var g = (hs.status && hs.status.grok) || null;
      return { id: "grok", name: "Grok", who: "Grok", info: g, company: "xAI",
        labels: (g && g.labels) || { balanced: "Grok 4.7", quick: "Grok 4.3" },
        picks: (g && g.picks) || { balanced: "grok-4.7", quick: "grok-4.3" },
        ack: hs.ackGrok, ackKey: KEY_ACK_GROK,
        note: "Grok reads this page and its cabinet. The text goes to xAI each time you send a message. Grok can propose filings; nothing is written until you tick rows and press Apply." };
    }
    var c = (hs.status && hs.status.claude) || null;
    return { id: "claude", name: "Claude", who: "Claude", info: c, company: "Anthropic",
      labels: (c && c.labels) || { balanced: "Sonnet 5.5", quick: "Haiku 5.5" },
      picks: (c && c.picks) || { balanced: "", quick: "" },
      ack: hs.ack, ackKey: KEY_ACK,
      note: "Claude reads this page and its cabinet. The text goes to Anthropic each time you send a message. Claude can propose filings; nothing is written until you tick rows and press Apply." };
  }

  var ICONS = {
    chat: "M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z",
    local: "M4 4h8v8H4z M6.5 1.5v2.5 M9.5 1.5v2.5 M6.5 12v2.5 M9.5 12v2.5 M1.5 6.5H4 M1.5 9.5H4 M12 6.5h2.5 M12 9.5h2.5",
    send: "M14 2L2 6.5l5 2.5 2.5 5z M14 2L7 9",
    plus: "M8 3v10 M3 8h10",
    check: "M3 8.5l3.2 3L13 4.5",
    close: "M4 4l8 8 M12 4l-8 8",
    spark: "M8 1.5l1.1 4.1 4.4.2-3.4 2.7 1.1 4.1L8 10.3 4.8 12.6l1.1-4.1-3.4-2.7 4.4-.2z"
  };
  function icon(name) {
    var NS = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 16 16"); svg.setAttribute("width", "14"); svg.setAttribute("height", "14");
    svg.setAttribute("aria-hidden", "true"); svg.setAttribute("fill", "none"); svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.5"); svg.setAttribute("stroke-linecap", "round"); svg.setAttribute("stroke-linejoin", "round");
    var path = document.createElementNS(NS, "path");
    path.setAttribute("d", ICONS[name]);
    svg.appendChild(path);
    return svg;
  }
  function iconBtn(name, label, text, on) {
    var b = el("button", "wh-ib");
    b.type = "button"; b.title = label; b.setAttribute("aria-label", label);
    b.appendChild(icon(name));
    if (text) b.appendChild(el("span", "", text));
    b.addEventListener("click", on);
    return b;
  }
  function money(v) { return v == null ? "" : "$" + (v > 0 && v < 0.1 ? v.toFixed(3) : v.toFixed(2)); }

  function statusLine() {
    var s = hs.status;
    if (!s) return ["checking…", ""];
    if (provider() === "claude" || provider() === "grok") {
      var c = (provider() === "grok" ? s.grok : s.claude) || {};
      var nm = provider() === "grok" ? "Grok" : "Claude";
      if (!c.has_key) return [nm + ": needs a key", "need"];
      var m = (c.labels || {})[hs.cpick || c.default] || nm;
      return [m + (ch.usd ? " · " + money(ch.usd) + " this chat" : "") + (c.month_usd != null ? " · " + money(c.month_usd) + " this month" : ""), "ok"];
    }
    if (!s.up) return ["Ollama is off · rules still work", "bad"];
    if (s.have && !s.have[hs.pick]) return [(s.models || {})[hs.pick] + " not downloaded", "bad"];
    return ["local · free", "ok"];
  }

  function houseList() {
    var h = hs.houses.length ? hs.houses : ((cab.data && cab.data.houses) || []);
    if (!h.length) h = [{ id: "io", name: "IO", place: "Librarian" }, { id: "cu", name: "CU", place: "Gamemaker" },
      { id: "ab", name: "AB", place: "Detective" }, { id: "dx", name: "DX", place: "Developer" }, { id: "tps", name: "TPS", place: "Stamps" }];
    return h;
  }

  function opText(o) {
    var h = "[" + (HOUSE[o.house] || String(o.house || "?").toUpperCase()) + "] ";
    if (o.op === "word") return ["+ word", h + o.word];
    if (o.op === "thread") return ["+ thread", h + o.from + " * " + o.rel + " > " + o.to];
    if (o.op === "field") return ["+ field", h + o.label + ": " + o.value];
    if (o.op === "fill") return ["fill", h + o.label + ": " + o.value];
    if (o.op === "append") return ["+ line", h + o.label + ": " + o.value];
    if (o.op === "replace") return ["change", h + o.label + ": " + o.old + "  →  " + o.value];
    if (o.op === "note") return ["+ note", (o.house ? h : "") + o.title + (o.body ? " — " + o.body : "")];
    return [o.op, ""];
  }

  var helperGen = 0;
  function send() {
    var msg = hs.text.trim();
    if (!msg || hs.busy || !visible()) return;
    var w = host.where();
    hs.busy = true; hs.started = Date.now(); hs.err = ""; hs.warn = ""; hs.reply = ""; hs.ask = ""; hs.plan = null;
    hs.skipped = []; hs.done = "";
    hs.rel = cab.rel; hs.sent = msg;
    var gen = helperGen;
    timer = setInterval(paint, 1000);
    paint();
    api("/api/helper", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: msg, path: w.path, name: w.name, house: cab.house || "io", cabinet: cab.data, model: hs.pick })
    }).then(function (j) {
      if (gen !== helperGen) return;
      hs.busy = false; clearInterval(timer);
      if (!j.ok) { hs.err = j.error || "the helper did not answer"; paint(); return; }
      hs.secs = j.secs || 0; hs.modelUsed = j.model || "";
      hs.reply = j.reply || ""; hs.ask = j.ask || ""; hs.warn = j.warn || ""; hs.skipped = j.skipped || [];
      hs.clauses = j.clauses || []; hs.houses = j.houses || [];
      hs.plan = (j.ops || []).length ? j.ops.map(function (o) {
        var c = JSON.parse(JSON.stringify(o));
        if (c.op === "unsure") {
          var g = c.guess || {};
          c.pick = "";
          c.draft = {
            from: g.from || c.subject || "", rel: g.rel || "", to: g.to || "",
            title: g.title || c.text, house: "",
            label: g.label || ((c.subject || "") + " · notes"), value: g.value || c.text
          };
        }
        return c;
      }) : null;
      hs.picks = (j.ops || []).map(function (o) { return o.op !== "unsure"; });
      if (j.down) checkStatus();
      paint();
    }).catch(function () {
      if (gen !== helperGen) return;
      hs.busy = false; clearInterval(timer);
      hs.err = "CAB did not answer"; paint();
    });
  }

  function findField(sec, label) {
    var k = String(label || "").trim().toLowerCase();
    for (var i = 0; i < (sec.fields || []).length; i++) {
      if (String(sec.fields[i].label || "").trim().toLowerCase() === k) return sec.fields[i];
    }
    return null;
  }

  /* An unsure row becomes a real edit only once she picked its type and filled its slots. */
  function settle(o) {
    if (o.op === "note" && !o.house) return null;  /* she picks the cabinet; never guessed */
    if (o.op !== "unsure") return o;
    var d = o.draft || {};
    var t = function (v) { return String(v || "").replace(/\s+/g, " ").trim(); };
    if (o.pick === "thread") {
      if (!t(d.from) || !t(d.to)) return null;
      return { op: "thread", house: "cu", from: t(d.from).slice(0, 80), rel: (t(d.rel) || "is").slice(0, 80), to: t(d.to).slice(0, 80), was: "unsure" };
    }
    if (o.pick === "note") {
      if (!t(d.title) || !d.house) return null;
      return { op: "note", house: d.house, title: t(d.title).slice(0, 200), body: o.text || "", classification: "note", was: "unsure" };
    }
    if (o.pick === "field") {
      if (!t(d.label) || !String(d.value || "").trim()) return null;
      var fh = (cab.house && cab.house !== "tps") ? cab.house : "cu";
      return { op: "field", house: fh, label: t(d.label).slice(0, 200), value: String(d.value).trim(), type: String(d.value).length > 80 ? "textbox" : "input", was: "unsure" };
    }
    return null;
  }

  function applyOne(o, now) {
    var d = cab.data;
    if (o.op === "word" || o.op === "thread") {
      var cu = d.cu || (d.cu = { thoughts: [], threads: [] });
      if (!cu.thoughts) cu.thoughts = [];
      if (!cu.threads) cu.threads = [];
      if (o.op === "word") {
        var have = cu.thoughts.some(function (t) { return String(t.leaf || t.id || "").toLowerCase() === o.word.toLowerCase(); });
        if (have) return false;
        cu.thoughts.push({ id: o.word, at: now, leaf: o.word });
        return true;
      }
      var dup = cu.threads.some(function (t) { return t.from === o.from && t.rel === o.rel && t.to === o.to; });
      if (dup) return false;
      cu.threads.push({ id: "", at: now, from: o.from, rel: o.rel, to: o.to });
      return true;
    }
    if (o.op === "field" || o.op === "fill" || o.op === "append" || o.op === "replace") {
      var sec = d[o.house] || (d[o.house] = { fields: [] });
      if (!sec.fields) sec.fields = [];
      var f = findField(sec, o.label);
      if (!f) { sec.fields.push({ type: o.type || "input", label: o.label, value: o.value }); return true; }
      var cur = f.value == null ? "" : String(f.value);
      if (!cur.trim()) { f.value = o.value; return true; }
      if (o.op === "append") {
        if (f.type === "input") f.type = "textbox";
        f.value = cur.replace(/\s+$/, "") + "\n" + o.value;
        return true;
      }
      if (o.op === "replace" && cur === String(o.old)) { f.value = o.value; return true; }
      return false; /* never overwrite text that is already there (or changed since the preview) */
    }
    if (o.op === "note") {
      if (!o.house) return false;
      if (!d.notes) d.notes = [];
      var item = { note_id: "", house: o.house, title: o.title, classification: o.classification || "note", date: now, body: o.body || "" };
      if (d.chips) { item.on = ""; item.rel = ""; item.pins = []; item.threads = []; }
      d.notes.push(item);
      return true;
    }
    return false;
  }

  function logIt(edits, applied) {
    if (!hs.log || !hs.sent) return;
    var w = host.where() || {};
    api("/api/helper/log", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: hs.sent, clauses: hs.clauses, edits: edits, applied: applied,
        model: hs.modelUsed || "rules only", c: w.c || "", p: w.p || "", house: cab.house || "" })
    }).catch(function () {});
  }

  function apply() {
    if (!hs.plan) return;
    if (!cab.data || cab.rel !== hs.rel) { hs.err = "you moved to another page, so this proposal was dropped"; hs.plan = null; paint(); return; }
    if (cab.stale) { hs.err = "the cabinet changed on disk; press Reload above first, then Apply"; paint(); return; }
    var now = Math.floor(Date.now() / 1000), done = [], kept = 0, open = 0;
    hs.plan.forEach(function (o, i) {
      if (!hs.picks[i]) return;
      var real = settle(o);
      if (!real) { open += 1; return; }
      if (applyOne(real, now)) done.push(real); else kept += 1;
    });
    if (open) { hs.err = open + (open === 1 ? " ticked row needs" : " ticked rows need") + " a type, a cabinet, or its slots filled"; paint(); return; }
    hs.plan = null; hs.reply = ""; hs.ask = ""; hs.skipped = []; hs.warn = "";
    if (!done.length) { hs.done = "nothing new to add"; paint(); return; }
    var n = done.length;
    cab.dirty = true;
    host.render();
    hs.done = "filing " + n + (n === 1 ? " addition…" : " additions…");
    paint();
    host.save().then(function (ok) {
      hs.done = ok ? ("filed " + n + (n === 1 ? " addition" : " additions") + (kept ? " · " + kept + " skipped (already there or changed)" : ""))
        : "not filed — see the cabinet message above";
      if (ok) { logIt(done, true); hs.text = ""; }
      paint();
    });
  }

  function discard() {
    logIt([], false);
    hs.plan = null; hs.reply = ""; hs.ask = ""; hs.skipped = []; hs.warn = ""; hs.done = "discarded"; paint();
  }

  function input(val, ph, on) {
    var i = document.createElement("input");
    i.type = "text"; i.value = val || ""; i.placeholder = ph; i.spellcheck = true;
    i.addEventListener("input", function () { on(i.value); });
    return i;
  }

  function cabinetPick(cur, on) {
    var sel = document.createElement("select");
    var none = document.createElement("option"); none.value = ""; none.textContent = "pick a cabinet…"; sel.appendChild(none);
    houseList().forEach(function (h) {
      var opt = document.createElement("option"); opt.value = h.id; opt.textContent = h.name + " · " + h.place; sel.appendChild(opt);
    });
    sel.value = cur || "";
    sel.addEventListener("change", function () { on(sel.value); });
    return sel;
  }

  function unsureRow(o, i) {
    var box = el("div", "wh-op wh-unsure");
    var top = el("label", "wh-unsure-top");
    var cb = document.createElement("input");
    cb.type = "checkbox"; cb.checked = !!hs.picks[i];
    cb.addEventListener("change", function () { hs.picks[i] = cb.checked; });
    top.appendChild(cb);
    top.appendChild(el("span", "wh-kind", "unsure"));
    top.appendChild(el("span", "wh-what", "“" + o.text + "”"));
    box.appendChild(top);
    var tg = el("div", "wh-toggle");
    tg.appendChild(el("span", "wh-hint", "pick:"));
    ["thread", "note", "field"].forEach(function (k) {
      var b = el("button", "ghost" + (o.pick === k ? " is-on" : "") + (o.guess && o.guess.type === k ? " is-hint" : ""), k);
      b.type = "button";
      b.setAttribute("aria-pressed", o.pick === k ? "true" : "false");
      b.addEventListener("click", function () { o.pick = o.pick === k ? "" : k; hs.picks[i] = !!o.pick; paint(); });
      tg.appendChild(b);
    });
    if (o.guess) tg.appendChild(el("span", "wh-hint", "model suggests " + o.guess.type));
    box.appendChild(tg);
    var d = o.draft;
    if (o.pick === "thread") {
      var r = el("div", "wh-slots");
      r.appendChild(input(d.from, "word", function (v) { d.from = v; }));
      r.appendChild(el("span", "sep", "*"));
      r.appendChild(input(d.rel, "relation", function (v) { d.rel = v; }));
      r.appendChild(el("span", "sep", ">"));
      r.appendChild(input(d.to, "other word", function (v) { d.to = v; }));
      box.appendChild(r);
    } else if (o.pick === "note") {
      var rn = el("div", "wh-slots");
      rn.appendChild(input(d.title, "note title", function (v) { d.title = v; }));
      rn.appendChild(cabinetPick(d.house, function (v) { d.house = v; }));
      box.appendChild(rn);
    } else if (o.pick === "field") {
      var rf = el("div", "wh-slots");
      rf.appendChild(input(d.label, "label", function (v) { d.label = v; }));
      rf.appendChild(input(d.value, "value", function (v) { d.value = v; }));
      box.appendChild(rf);
    }
    return box;
  }

  /* ---------- ASKCLAUDE: chat about the open page ---------- */

  function chatReset() {
    ch.gen += 1; ch.rel = cab.rel; ch.msgs = []; ch.text = ""; ch.busy = false; ch.err = ""; ch.usd = 0;
    ch.prop = null; ch.filing = false; ch.filed = "";
    if (timer) { clearInterval(timer); timer = null; }
  }

  function chatTick() {
    var n = root && root.querySelector(".wh-tick");
    if (n) n.textContent = "reading the page… " + Math.round((Date.now() - ch.started) / 1000) + "s";
  }

  function sendChat() {
    var msg = ch.text.trim();
    if (!msg || ch.busy || !visible()) return;
    if (!hs.ack) { ch.err = "press OK on the note above first"; paint(); return; }
    var w = host.where(), gen = ch.gen, info = chatInfo(), picks = info.info || {};
    ch.msgs.push({ role: "user", content: msg });
    ch.text = ""; ch.busy = true; ch.started = Date.now(); ch.err = ""; ch.filed = "";
    timer = setInterval(chatTick, 1000);
    paint();
    api("/api/helper/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages: ch.msgs, path: w.path, name: w.name, p: w.p || "", cabinet: cab.data,
        model: hs.cpick || picks["default"] || "balanced", provider: info.id })
    }).then(function (j) {
      if (gen !== ch.gen) return;
      ch.busy = false; clearInterval(timer); timer = null;
      if (!j.ok) {
        ch.msgs.pop(); ch.text = msg;
        ch.err = j.error || (info.name + " did not answer");
        if (j.claude && hs.status) hs.status.claude = j.claude;
        if (j.grok && hs.status) hs.status.grok = j.grok;
        paint(); return;
      }
      var said = j.reply || "";
      if (j.proposal) {
        ch.prop = { sig: j.proposal.sig || "", summary: j.proposal.summary || "", rejected: j.proposal.rejected || [],
          ops: (j.proposal.ops || []).map(function (o) { return Object.assign({ pick: o.status === "new" }, o); }) };
        /* The model sees its own proposal on the next turn as plain text (its tool call isn't replayed) */
        said += "\n\n[I proposed " + ch.prop.ops.length + " filing" + (ch.prop.ops.length === 1 ? "" : "s") + ": " +
          ch.prop.ops.map(function (o) { return opText(o)[1]; }).join("; ") + "]";
      }
      ch.msgs.push({ role: "assistant", content: said, shown: j.reply || "", meta: (j.secs || 0) + "s" + (j.usd != null ? " · " + money(j.usd) : "") });
      if (j.usd) ch.usd += j.usd;
      if (j.month_usd != null && hs.status) {
        if (info.id === "grok" && hs.status.grok) hs.status.grok.month_usd = j.month_usd;
        if (info.id === "claude" && hs.status.claude) hs.status.claude.month_usd = j.month_usd;
      }
      paint();
    }).catch(function () {
      if (gen !== ch.gen) return;
      ch.busy = false; clearInterval(timer); timer = null;
      ch.msgs.pop(); ch.text = msg; ch.err = "CAB did not answer";
      paint();
    });
  }

  var STATUS = { "new": "new", fill: "fills an empty field", already: "already filed", blocked: "would change what's there" };

  function proposalCard() {
    var pr = ch.prop;
    var card = el("section", "wh-prop");
    card.setAttribute("aria-label", "proposed filing");
    var head = el("div", "wh-prop-head");
    var ready = pr.ops.filter(function (o) { return o.status === "new" || o.status === "fill"; }).length;
    head.appendChild(el("span", "wh-h", "proposed filing"));
    head.appendChild(el("span", "wh-prop-count", ready + " to add" + (pr.ops.length - ready ? " · " + (pr.ops.length - ready) + " can't" : "")));
    card.appendChild(head);
    if (pr.summary) card.appendChild(el("p", "wh-prop-sum", pr.summary));
    var list = el("div", "wh-prop-list");
    pr.ops.forEach(function (o) {
      var ok = o.status === "new" || o.status === "fill";
      var row = el("label", "wh-prow" + (ok ? "" : " is-off") + (o.status === "fill" ? " is-fill" : ""));
      row.setAttribute("data-house", o.house || "");
      var cb = document.createElement("input");
      cb.type = "checkbox"; cb.checked = ok && !!o.pick; cb.disabled = !ok || ch.filing;
      cb.addEventListener("change", function () { o.pick = cb.checked; paint(); });
      row.appendChild(cb);
      var main = el("span", "wh-prow-main");
      var t = opText(o);
      var top = el("span", "wh-prow-top");
      top.appendChild(el("span", "wh-kind", t[0]));
      top.appendChild(el("span", "wh-what", t[1]));
      main.appendChild(top);
      var sub = STATUS[o.status] || o.status;
      if (o.status === "blocked" && o.old) sub += " (now: " + String(o.old).slice(0, 80) + ")";
      main.appendChild(el("span", "wh-prow-why", (o.why ? o.why + " · " : "") + sub));
      row.appendChild(main);
      list.appendChild(row);
    });
    card.appendChild(list);
    if (pr.rejected.length) {
      var rj = el("div", "wh-prop-rej");
      rj.appendChild(el("span", "wh-h", "couldn't use"));
      pr.rejected.forEach(function (r) { rj.appendChild(el("p", "wh-hint", String(r.item).slice(0, 80) + " — " + r.why)); });
      card.appendChild(rj);
    }
    var acts = el("div", "wh-row wh-acts");
    var n = pr.ops.filter(function (o) { return o.pick && (o.status === "new" || o.status === "fill"); }).length;
    acts.appendChild(el("span", "wh-hint", ch.filing ? "filing… (backup first)" : "a backup is zipped before anything is written"));
    var ds = iconBtn("close", "Discard this proposal", "Discard", function () { ch.prop = null; paint(); });
    ds.disabled = ch.filing;
    acts.appendChild(ds);
    var ap = iconBtn("check", "File the ticked rows", "Apply " + n, applyProposal);
    ap.classList.add("wh-send");
    ap.disabled = !n || ch.filing;
    acts.appendChild(ap);
    card.appendChild(acts);
    return card;
  }

  function applyProposal() {
    var pr = ch.prop;
    if (!pr || ch.filing || !visible()) return;
    if (cab.dirty) { ch.err = "the cabinet has unsaved edits; save or undo them first, then Apply"; paint(); return; }
    var picked = pr.ops.filter(function (o) { return o.pick && (o.status === "new" || o.status === "fill"); });
    if (!picked.length) return;
    var w = host.where(), gen = ch.gen;
    ch.filing = true; ch.err = ""; paint();
    api("/api/helper/file", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: w.path, sig: pr.sig, ops: picked })
    }).then(function (j) {
      if (gen !== ch.gen) return;
      ch.filing = false;
      if (!j.ok) { ch.err = j.error || "nothing was filed"; paint(); return; }
      var bak = String(j.backup || "").split(/[\\/]/).pop();
      ch.filed = "filed " + j.filed + (j.filed === 1 ? " item" : " items") + (j.skipped && j.skipped.length ? " · " + j.skipped.length + " skipped" : "") +
        (bak ? " · backup " + bak : "");
      ch.prop = null;
      if (j.cabinet && j.cabinet.ok) {
        cab.data = j.cabinet; cab.base = JSON.parse(JSON.stringify(j.cabinet)); cab.dirty = false; cab.stale = false;
      }
      host.render();
    }).catch(function () {
      if (gen !== ch.gen) return;
      ch.filing = false; ch.err = "CAB did not answer; nothing may have been filed, reload the cabinet to check"; paint();
    });
  }

  function paintChat(box) {
    var info = chatInfo(), c = info.info;
    if (!info.ack) {
      var note = el("div", "wh-note");
      note.appendChild(el("p", "", info.note));
      var ok = el("button", "go", "OK");
      ok.type = "button";
      ok.addEventListener("click", function () {
        if (info.id === "grok") { hs.ackGrok = true; localStorage.setItem(KEY_ACK_GROK, "1"); }
        else { hs.ack = true; localStorage.setItem(KEY_ACK, "1"); }
        paint();
      });
      note.appendChild(ok);
      box.appendChild(note);
    }
    if (c && !c.has_key) {
      var need = el("div", "wh-need");
      need.appendChild(el("p", "", info.name + " needs a key. Save it in " + (c.key_file || "the key file") + " (or set " + (info.id === "grok" ? "XAI" + "_API_KEY" : "ANTHROPIC" + "_API_KEY") + ") and send again."));
      box.appendChild(need);
    }
    var opts = el("div", "wh-row wh-opts");
    var ms = document.createElement("select");
    ms.className = "wh-model"; ms.setAttribute("aria-label", info.name + " model");
    var picks = info.picks, labels = info.labels;
    [["balanced", "Balanced"], ["quick", "Quick"]].forEach(function (p) {
      if (!(p[0] in picks)) return;
      var o = document.createElement("option");
      o.value = p[0]; o.textContent = p[1] + " · " + (labels[p[0]] || "");
      ms.appendChild(o);
    });
    ms.value = hs.cpick || (c && c["default"]) || "balanced";
    ms.addEventListener("change", function () { hs.cpick = ms.value; localStorage.setItem(KEY_CMODEL, ms.value); paint(); });
    opts.appendChild(ms);
    var nw = iconBtn("plus", "Start a new chat about this page", "New chat", function () { chatReset(); paint(); });
    nw.classList.add("wh-new");
    nw.disabled = !ch.msgs.length && !ch.busy;
    opts.appendChild(nw);
    box.appendChild(opts);

    var log = el("div", "wh-log");
    log.setAttribute("role", "log"); log.setAttribute("aria-live", "polite");
    if (!ch.msgs.length && !ch.busy) {
      log.appendChild(el("p", "wh-hint wh-empty", "Say what you see in this document, or ask what " + info.name + " sees. It has read the page and every cabinet. Ask it to file, and it proposes; nothing is written until you Apply."));
    }
    ch.msgs.forEach(function (m) {
      var row = el("div", "wh-msg " + (m.role === "user" ? "wh-me" : "wh-ai"));
      row.appendChild(el("span", "wh-who", m.role === "user" ? "you" : info.who + (m.meta ? " · " + m.meta : "")));
      row.appendChild(el("div", "wh-text", m.shown != null ? m.shown : m.content));
      log.appendChild(row);
    });
    if (ch.busy) {
      var wait = el("div", "wh-msg wh-ai wh-wait");
      wait.appendChild(el("span", "wh-who", info.who));
      wait.appendChild(el("div", "wh-text wh-tick", "reading the page… " + Math.round((Date.now() - ch.started) / 1000) + "s"));
      log.appendChild(wait);
    }
    box.appendChild(log);
    if (ch.prop) box.appendChild(proposalCard());
    if (ch.filed) box.appendChild(el("p", "wh-filed", ch.filed));

    var ta = document.createElement("textarea");
    ta.rows = 2; ta.value = ch.text;
    ta.placeholder = "talk it through, e.g. “on this document I see these facts…”";
    ta.setAttribute("aria-label", "Message to " + info.name);
    ta.addEventListener("input", function () { ch.text = ta.value; });
    ta.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); sendChat(); }
    });
    box.appendChild(ta);
    var row = el("div", "wh-row");
    var hint = (c && !c.has_key) ? ("Save your key in " + (c.key_file || "the key file") + ", then send") : "Ctrl+Enter sends · proposals wait for Apply";
    row.appendChild(el("span", "wh-hint", hint));
    var go = iconBtn("send", "Send to " + info.name, "Send", sendChat);
    go.classList.add("wh-send");
    go.disabled = ch.busy || !!(c && !c.has_key);
    row.appendChild(go);
    box.appendChild(row);
    if (ch.err) box.appendChild(el("p", "wh-err", ch.err));
    return { ta: ta, log: log };
  }

  function paint() {
    if (!root) return;
    var show = visible();
    root.hidden = !show;
    if (!show) return;
    if (ch.rel !== cab.rel) chatReset();
    root.classList.toggle("is-chat", hs.open && isChat());
    var area = root.querySelector("textarea");
    var hadFocus = area && document.activeElement === area;
    var sel = hadFocus ? [area.selectionStart, area.selectionEnd] : null;
    if (root.contains(document.activeElement) && document.activeElement.tagName === "INPUT" && document.activeElement.type === "text") return;
    root.textContent = "";
    var bar = el("div", "wh-bar");
    var tog = el("button", "wh-tog ghost");
    var chev = el("span", "wh-chev", hs.open ? "▾" : "▸"); chev.setAttribute("aria-hidden", "true");
    var ic = el("span", "wh-ic"); ic.setAttribute("aria-hidden", "true");
    ic.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5v3M12 17.5v3M3.5 12h3M17.5 12h3"/><path d="m6 6 2 2M16 16l2 2M18 6l-2 2M8 16l-2 2"/><circle cx="12" cy="12" r="3"/></svg>';
    tog.appendChild(chev); tog.appendChild(ic); tog.appendChild(el("span", "wh-name", "Word helper"));
    tog.type = "button";
    tog.setAttribute("aria-expanded", hs.open ? "true" : "false");
    tog.addEventListener("click", function () {
      hs.open = !hs.open; localStorage.setItem(KEY, hs.open ? "1" : "0");
      if (hs.open && !hs.status) checkStatus();
      paint();
    });
    bar.appendChild(tog);
    var st = statusLine();
    bar.appendChild(el("span", "wh-stat " + st[1], hs.open ? st[0] : ""));
    root.appendChild(bar);
    if (!hs.open) return;
    if (!hs.status) checkStatus();

    var box = el("div", "wh-box");
    var seg = el("div", "wh-seg");
    seg.setAttribute("role", "group"); seg.setAttribute("aria-label", "Helper provider");
    var cur = provider();
    [["claude", "chat", "Claude", "Talk it through with Claude (your Anthropic credits)"],
     ["grok", "spark", "Grok", "Talk it through with Grok (your xAI credits)"],
     ["ollama", "local", "Ollama", "Local rules + Ollama: free, files add-only proposals"]].forEach(function (p) {
      var b = iconBtn(p[1], p[3], p[2], function () {
        if (hs.prov !== p[0] && (hs.prov === "claude" || hs.prov === "grok" || p[0] === "claude" || p[0] === "grok")) chatReset();
        hs.prov = p[0]; localStorage.setItem(KEY_PROV, p[0]);
        if (p[0] === "claude" || p[0] === "grok") checkStatus(); else paint();
      });
      b.classList.add("wh-segb");
      b.setAttribute("aria-pressed", cur === p[0] ? "true" : "false");
      seg.appendChild(b);
    });
    box.appendChild(seg);
    if (isChat()) {
      var cl = paintChat(box);
      root.appendChild(box);
      cl.log.scrollTop = cl.log.scrollHeight;
      if (hadFocus) { cl.ta.focus(); try { cl.ta.setSelectionRange(sel[0], sel[1]); } catch (e) {} }
      return;
    }
    var opts = el("div", "wh-row wh-opts");
    var ms = document.createElement("select");
    ms.className = "wh-model";
    ms.setAttribute("aria-label", "Model");
    var models = (hs.status && hs.status.models) || { accurate: "qwen2.5:7b", fast: "qwen2.5:3b" };
    [["accurate", "Accurate"], ["fast", "Fast"]].forEach(function (p) {
      if (!models[p[0]]) return;
      var o = document.createElement("option");
      var size = (String(models[p[0]]).match(/:(\d+(?:\.\d+)?b)/i) || [, ""])[1].toUpperCase();
      o.value = p[0]; o.textContent = p[1] + (size ? " " + size : "");
      ms.appendChild(o);
    });
    ms.value = hs.pick || "accurate";
    ms.addEventListener("change", function () { hs.pick = ms.value; localStorage.setItem(KEY_MODEL, ms.value); paint(); });
    opts.appendChild(ms);
    var lg = el("label", "wh-logtog");
    var lc = document.createElement("input");
    lc.type = "checkbox"; lc.checked = hs.log;
    lc.addEventListener("change", function () { hs.log = lc.checked; localStorage.setItem(KEY_LOG, lc.checked ? "1" : "0"); paint(); });
    lg.appendChild(lc);
    lg.appendChild(document.createTextNode(" training log: " + (hs.log ? "on" : "off")));
    lg.title = "Each Apply adds one line to CAB\\store\\training\\cab-helper.jsonl (your message, what was applied, page id only)";
    opts.appendChild(lg);
    box.appendChild(opts);

    var ta = document.createElement("textarea");
    ta.rows = 3;
    ta.value = hs.text;
    ta.placeholder = "say it loose, e.g. “" + EXAMPLE + "”";
    ta.setAttribute("aria-label", "Tell the word helper");
    ta.addEventListener("input", function () { hs.text = ta.value; });
    ta.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); }
    });
    box.appendChild(ta);
    var row = el("div", "wh-row");
    row.appendChild(el("span", "wh-hint", hs.busy ? ("thinking… " + Math.round((Date.now() - hs.started) / 1000) + "s") : "Ctrl+Enter sends · nothing saves until Apply"));
    var go = el("button", "wh-send", hs.busy ? "…" : "Send");
    go.type = "button";
    go.disabled = hs.busy;
    go.addEventListener("click", send);
    row.appendChild(go);
    box.appendChild(row);

    if (hs.err) box.appendChild(el("p", "wh-err", hs.err));
    if (hs.warn) box.appendChild(el("p", "wh-err", hs.warn));
    if (hs.reply) box.appendChild(el("p", "wh-reply", hs.reply));
    if (hs.ask) box.appendChild(el("p", "wh-ask", "? " + hs.ask));
    if (hs.plan) {
      var list = el("div", "wh-plan");
      list.appendChild(el("div", "wh-h", "proposed for this page" + (hs.modelUsed ? " · " + hs.modelUsed + " " + hs.secs + "s" : " · rules")));
      hs.plan.forEach(function (o, i) {
        if (o.op === "unsure") { list.appendChild(unsureRow(o, i)); return; }
        var lab = el("label", "wh-op wh-" + o.op);
        lab.setAttribute("data-house", o.house || "");
        var cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = !!hs.picks[i];
        cb.addEventListener("change", function () { hs.picks[i] = cb.checked; });
        lab.appendChild(cb);
        var t = opText(o);
        lab.appendChild(el("span", "wh-kind", t[0]));
        lab.appendChild(el("span", "wh-what", t[1]));
        if (o.op === "note" && !o.house) {
          lab.appendChild(cabinetPick("", function (v) { o.house = v; paint(); }));
        }
        list.appendChild(lab);
      });
      var acts = el("div", "wh-row wh-acts");
      var ap = el("button", "go", "Apply");
      ap.type = "button";
      ap.addEventListener("click", apply);
      var ds = el("button", "ghost", "Discard");
      ds.type = "button";
      ds.addEventListener("click", discard);
      acts.appendChild(ds);
      acts.appendChild(ap);
      list.appendChild(acts);
      box.appendChild(list);
    } else if (!hs.busy && !hs.done && (hs.reply || hs.ask) && !hs.err) {
      box.appendChild(el("p", "wh-hint", "nothing to add from that"));
    }
    if (hs.skipped.length) box.appendChild(el("p", "wh-hint", hs.skipped.join(" · ")));
    if (hs.done) box.appendChild(el("p", "wh-hint", hs.done));
    root.appendChild(box);
    if (hadFocus) { ta.focus(); try { ta.setSelectionRange(sel[0], sel[1]); } catch (e) {} }
  }

  /* Collapsing the helper keeps what she typed, so it still counts as unsaved. */
  function hasUnsaved() {
    return !!(String(hs.text || "").trim() || (hs.plan && hs.plan.length) ||
              String(ch.text || "").trim() || ch.prop);
  }
  function clearDrafts() {
    helperGen += 1;
    hs.text = ""; hs.plan = null; hs.reply = ""; hs.ask = ""; hs.err = ""; hs.warn = "";
    hs.skipped = []; hs.done = ""; hs.picks = []; hs.busy = false;
    ch.text = ""; ch.prop = null;
    if (timer) { clearInterval(timer); timer = null; }
    ch.gen += 1;
    ch.busy = false;
    chatReset();
  }
  return { paint: paint, hasUnsaved: hasUnsaved, clearDrafts: clearDrafts };
};
