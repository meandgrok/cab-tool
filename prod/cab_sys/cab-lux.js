/* sideCAB · cc.cab · Rosewood OS luxury chrome (CAB_LUX 20261227).
   Custom Mira DSC tooltips (every native title is adopted into data-tip), top-center toasts through the
   Rosewood toast/log bridge when hosted, 27px SVG-icon menus (cartridge menu, overflow, right-click),
   the keyboard-shortcut sheet, and the canvas action strip (Pin when hosted, overflow). */
(function () {
  "use strict";
  var doc = document;

  /* ---------- icons: the shared Rosewood kit geometry (24 grid, stroke 2, round caps), currentColor ---------- */
  var IC = {
    edit: '<path d="M16.2 4.3a2.05 2.05 0 0 1 2.9 2.9L8.4 17.9l-3.9 1 1-3.9Z"/><path d="m14.6 5.9 3.5 3.5"/>',
    save: '<path d="m4.75 12.5 4.75 4.75L19.25 7"/>',
    copy: '<rect x="8.5" y="3.5" width="12" height="12" rx="2"/><path d="M15.5 20.5h-10a2 2 0 0 1-2-2v-10"/><path d="m13.8 6.8-2.6 5.4"/>',
    copyText: '<rect x="8.5" y="3.5" width="12" height="12" rx="2"/><path d="M15.5 20.5h-10a2 2 0 0 1-2-2v-10"/>',
    cabinet: '<rect x="4.5" y="3.5" width="15" height="17" rx="2"/><path d="M4.5 12h15"/><path d="M10 7.75h4M10 16.25h4"/>',
    more: '<circle cx="5.5" cy="12" r="1.6" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.6" fill="currentColor" stroke="none"/><circle cx="18.5" cy="12" r="1.6" fill="currentColor" stroke="none"/>',
    drop: '<path d="M4.5 7h15"/><path d="M9.5 7V4.75h5V7"/><path d="M6.5 7l1 12.25h9L17.5 7"/><path d="M10.25 10.5v5.5M13.75 10.5v5.5"/>',
    pin: '<path d="M9 4h6l-1 5.5 3 3v1.5H7v-1.5l3-3Z"/><path d="M12 14v6"/>',
    unpin: '<path d="M9 4h6l-1 5.5 3 3v1.5H7v-1.5l3-3Z"/><path d="M12 14v6"/><path d="m4 4 16 16"/>',
    noteOn: '<path d="M5 5v8a3 3 0 0 0 3 3h10"/><path d="m14.5 12.5 3.5 3.5-3.5 3.5"/>',
    peek: '<path d="M2.75 12S6 5.75 12 5.75 21.25 12 21.25 12 18 18.25 12 18.25 2.75 12 2.75 12Z"/><circle cx="12" cy="12" r="2.75"/>',
    open: '<path d="M13.5 4.5h6v6"/><path d="M19.5 4.5 11 13"/><path d="M17 14v4.5a1.5 1.5 0 0 1-1.5 1.5h-10A1.5 1.5 0 0 1 4 18.5v-10A1.5 1.5 0 0 1 5.5 7H10"/>',
    dress: '<path d="M12 3.5a2 2 0 0 1 2 2c0 1-.8 1.6-2 2.3L4.6 12.4a1.5 1.5 0 0 0 .8 2.8h13.2a1.5 1.5 0 0 0 .8-2.8L14 9.8"/>',
    restart: '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.75 4.5v4.25H15.5"/>',
    keys: '<rect x="3" y="6.5" width="18" height="11" rx="2"/><path d="M7 10h.01M10.5 10h.01M14 10h.01M17 10h.01M8 14h8"/>',
    path: '<path d="M4 7.5A1.5 1.5 0 0 1 5.5 6h4l2 2h7A1.5 1.5 0 0 1 20 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5Z"/>',
    follow: '<path d="M5 12h13"/><path d="m13 6.5 5.5 5.5-5.5 5.5"/>',
    paste: '<rect x="5.5" y="4.5" width="13" height="16" rx="2"/><path d="M9 4.5V3.5h6v1"/><path d="M9 11h6M9 15h4"/>',
    cut: '<circle cx="6.5" cy="17.5" r="2.5"/><circle cx="17.5" cy="17.5" r="2.5"/><path d="M8.2 15.6 18 4.5M15.8 15.6 6 4.5"/>',
    spell: '<path d="m4 17 4.5-10L13 17"/><path d="M5.6 13.5h5.8"/><path d="m15 13.5 2 2 4-4.5"/>',
    house: '<path d="M4 10.5 12 4l8 6.5"/><path d="M6 9.5V20h12V9.5"/>',
    stamp: '<circle cx="12" cy="12" r="8"/><path d="M12 7.5V12l3 2"/>',
    event: '<rect x="4" y="5.5" width="16" height="14.5" rx="2"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4"/><path d="M12 13v4M10 15h4"/>',
    helper: '<path d="M12 3.5v3M12 17.5v3M3.5 12h3M17.5 12h3"/><path d="m6 6 2 2M16 16l2 2M18 6l-2 2M8 16l-2 2"/><circle cx="12" cy="12" r="3"/>',
    next: '<path d="m9.5 6.5 5.5 5.5-5.5 5.5"/>',
    info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5"/><path d="M12 8h.01"/>',
    success: '<circle cx="12" cy="12" r="8.5"/><path d="m8.5 12.2 2.4 2.4 4.6-4.9"/>',
    warn: '<path d="M12 4 3.5 19h17L12 4Z"/><path d="M12 10v4"/><path d="M12 16.5h.01"/>',
    error: '<circle cx="12" cy="12" r="8.5"/><path d="m9.5 9.5 5 5M14.5 9.5l-5 5"/>',
    close: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>'
  };
  function svg(name, cls) {
    return '<svg class="rw-ic ' + (cls || "") + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + (IC[name] || IC.info) + "</svg>";
  }
  function layer(node) {
    if (typeof node.showPopover !== "function") return;
    if (!node.hasAttribute("popover")) node.setAttribute("popover", "manual");
    try { if (node.matches(":popover-open")) node.hidePopover(); node.showPopover(); } catch (e) { /* stays fixed */ }
  }

  /* ---------- tooltips ---------- */
  var TIP = { el: null, at: null, timer: 0 };
  function adopt(n) {
    if (!n || n.nodeType !== 1 || !n.hasAttribute("title")) return;
    var v = n.getAttribute("title");
    n.removeAttribute("title");
    if (v && !n.hasAttribute("data-tip")) n.setAttribute("data-tip", v);
  }
  function sweep(root) {
    if (!root || root.nodeType !== 1) return;
    adopt(root);
    root.querySelectorAll("[title]").forEach(adopt);
  }
  function hideTip() {
    clearTimeout(TIP.timer); TIP.at = null;
    if (TIP.el) TIP.el.hidden = true;
  }
  function showTip(n) {
    var text = n.getAttribute("data-tip");
    if (!text || !n.isConnected || menuIsOpen()) { hideTip(); return; }
    var tip = TIP.el;
    TIP.at = n;
    tip.textContent = "";
    var lab = doc.createElement("span"); lab.textContent = text; tip.appendChild(lab);
    var keys = n.getAttribute("data-tip-keys");
    if (keys) { var k = doc.createElement("kbd"); k.className = "rw-kbd"; k.textContent = keys; tip.appendChild(k); }
    tip.hidden = false;
    layer(tip);
    var r = n.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
    var top = r.bottom + 7;
    if (top + h > innerHeight - 6) top = r.top - 7 - h;
    var left = Math.max(6, Math.min(innerWidth - w - 6, r.left + r.width / 2 - w / 2));
    tip.style.left = Math.round(left) + "px";
    tip.style.top = Math.round(Math.max(6, top)) + "px";
  }
  function tipTarget(t) {
    var n = t && t.closest ? t.closest("[data-tip]") : null;
    if (!n) return null;
    return n.getAttribute("data-tip") ? n : null;
  }
  function wireTips() {
    var tip = doc.createElement("div");
    tip.className = "rw-tip"; tip.id = "rwTip"; tip.setAttribute("role", "tooltip"); tip.hidden = true;
    doc.body.appendChild(tip);
    TIP.el = tip;
    sweep(doc.body);
    new MutationObserver(function (list) {
      list.forEach(function (m) {
        if (m.type === "attributes") adopt(m.target);
        else m.addedNodes.forEach(sweep);
      });
      if (TIP.at && !TIP.at.isConnected) hideTip();
    }).observe(doc.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["title"] });
    doc.addEventListener("pointerover", function (e) {
      if (e.pointerType === "touch") return;
      var n = tipTarget(e.target);
      if (n === TIP.at) return;
      hideTip();
      if (!n) return;
      TIP.at = n;
      TIP.timer = setTimeout(function () { if (TIP.at === n) showTip(n); }, 420);
    }, true);
    doc.addEventListener("pointerout", function (e) {
      if (TIP.at && !(e.relatedTarget && TIP.at.contains(e.relatedTarget))) hideTip();
    }, true);
    doc.addEventListener("focusin", function (e) {
      var n = tipTarget(e.target);
      if (n && n.matches(":focus-visible") && !/^(INPUT|TEXTAREA|SELECT)$/.test(n.tagName)) { hideTip(); showTip(n); }
    }, true);
    ["focusout", "pointerdown", "keydown", "contextmenu"].forEach(function (t) { doc.addEventListener(t, hideTip, true); });
    window.addEventListener("blur", hideTip);
    window.addEventListener("wheel", hideTip, { passive: true, capture: true });
  }

  /* ---------- toasts (top-center) + session log ---------- */
  var TOASTS = [];
  function plain(msg) {
    var s = String(msg == null ? "" : msg).replace(/\s+/g, " ").trim();
    if (!s) return "";
    s = s.charAt(0).toUpperCase() + s.slice(1);
    if (!/[.!?…]$/.test(s)) s += ".";
    return s.slice(0, 280);
  }
  function hosted() { return !!(window.RosewoodToast && typeof window.RosewoodToast.show === "function" && (window.RosewoodToast.hosted || doc.documentElement.getAttribute("data-rosewood-hosted") === "true")); }
  function toast(message, kind) {
    var msg = plain(message);
    if (!msg) return;
    kind = /^(info|success|warn|error|busy)$/.test(kind || "") ? kind : "info";
    try { if (window.RosewoodLog && typeof window.RosewoodLog.add === "function") window.RosewoodLog.add(msg); } catch (e) {}
    if (hosted()) {
      try { window.RosewoodToast.show(msg, { kind: kind, source: "sideCAB" }); return; } catch (e) {}
    }
    var stack = doc.getElementById("rwToasts");
    if (!stack) {
      stack = doc.createElement("div"); stack.className = "rw-toasts"; stack.id = "rwToasts";
      stack.setAttribute("role", "status"); stack.setAttribute("aria-live", "polite");
      doc.body.appendChild(stack);
    }
    var same = TOASTS.filter(function (t) { return t.msg === msg; })[0];
    if (same) { same.arm(); return; }
    var node = doc.createElement("div"); node.className = "rw-toast"; node.setAttribute("data-kind", kind);
    node.innerHTML = '<span class="rw-toast-ic">' + svg(kind === "busy" ? "info" : kind) + '</span><div class="rw-toast-body"><span class="rw-toast-msg"></span></div><button type="button" class="rw-toast-x" aria-label="Dismiss">' + svg("close") + "</button>";
    node.querySelector(".rw-toast-msg").textContent = msg;
    var t = { node: node, msg: msg, timer: 0 };
    t.drop = function () {
      var i = TOASTS.indexOf(t); if (i < 0) return;
      TOASTS.splice(i, 1); clearTimeout(t.timer);
      node.classList.add("is-leaving"); setTimeout(function () { node.remove(); }, 220);
    };
    t.arm = function () { clearTimeout(t.timer); t.timer = setTimeout(t.drop, kind === "error" || kind === "warn" ? 5200 : 3600); };
    node.querySelector(".rw-toast-x").onclick = t.drop;
    node.onmouseenter = function () { clearTimeout(t.timer); };
    node.onmouseleave = t.arm;
    stack.appendChild(node);
    TOASTS.push(t);
    while (TOASTS.length > 3) TOASTS[0].drop();
    layer(stack); t.arm();
  }

  function clearToasts() {
    TOASTS.slice().forEach(function (t) { clearTimeout(t.timer); t.node.remove(); });
    TOASTS.length = 0;
    var stack = doc.getElementById("rwToasts");
    if (stack) stack.textContent = "";
  }

  /* ---------- menus ---------- */
  var MENU = { el: null, opener: null, sub: null };
  function menuIsOpen() { return !!(MENU.el && !MENU.el.hidden); }
  function menuEl() {
    if (MENU.el) return MENU.el;
    var m = doc.createElement("div");
    m.className = "rw-menu"; m.id = "rwMenu"; m.hidden = true;
    m.setAttribute("data-dsc-role", "menu"); m.setAttribute("role", "menu");
    doc.body.appendChild(m);
    MENU.el = m;
    return m;
  }
  function closeMenu(refocus) {
    if (!menuIsOpen()) return;
    MENU.el.hidden = true; MENU.el.textContent = "";
    closeSub();
    var op = MENU.opener; MENU.opener = null;
    if (op && op.isConnected) {
      if (op.hasAttribute("aria-expanded")) op.setAttribute("aria-expanded", "false");
      if (refocus && op.focus) { try { op.focus({ preventScroll: true }); } catch (e) {} }
    }
  }
  function closeSub() {
    if (MENU.sub) { MENU.sub.remove(); MENU.sub = null; }
    if (MENU.el) MENU.el.querySelectorAll('[aria-haspopup="menu"]').forEach(function (b) { b.setAttribute("aria-expanded", "false"); });
  }
  function fillMenu(m, items) {
    m.textContent = "";
    var lastSep = true;
    items.forEach(function (it) {
      if (!it || it.hidden) return;
      if (it.sep) { if (!lastSep) { var s = doc.createElement("div"); s.className = "rw-menu-sep"; s.setAttribute("role", "separator"); m.appendChild(s); lastSep = true; } return; }
      lastSep = false;
      var b = doc.createElement("button");
      b.type = "button"; b.className = "rw-menu-item" + (it.danger ? " is-danger" : "") + (it.checked ? " is-checked" : "");
      b.setAttribute("role", it.checkable ? "menuitemradio" : "menuitem");
      if (it.checkable) b.setAttribute("aria-checked", it.checked ? "true" : "false");
      b.innerHTML = '<span class="rw-menu-ic">' + (it.checkable ? (it.checked ? svg("save") : "") : svg(it.icon || "info")) + '</span><span class="rw-menu-lab"></span>' +
        (it.sub ? '<span class="rw-menu-key rw-menu-next">' + svg("next") + "</span>" : it.keys ? '<span class="rw-menu-key"></span>' : "");
      b.querySelector(".rw-menu-lab").textContent = it.label;
      if (it.keys && !it.sub) b.querySelector(".rw-menu-key").textContent = it.keys;
      if (it.swatch) { var sw = doc.createElement("span"); sw.className = "rw-swatch"; sw.style.background = it.swatch; b.querySelector(".rw-menu-ic").appendChild(sw); }
      if (it.sub) {
        b.setAttribute("aria-haspopup", "menu"); b.setAttribute("aria-expanded", "false");
        var open = function () { openSub(b, it.sub); };
        b.addEventListener("click", function (e) { e.stopPropagation(); if (b.getAttribute("aria-expanded") === "true") closeSub(); else open(); });
        b.addEventListener("pointerenter", open);
        b.addEventListener("keydown", function (e) { if (e.key === "ArrowRight") { e.preventDefault(); open(); var f = MENU.sub && MENU.sub.querySelector("button"); if (f) f.focus(); } });
      } else {
        b.addEventListener("pointerenter", closeSub);
        b.addEventListener("click", function (e) { e.stopPropagation(); closeMenu(false); try { it.run && it.run(); } catch (err) {} });
      }
      m.appendChild(b);
    });
    while (m.lastElementChild && m.lastElementChild.classList.contains("rw-menu-sep")) m.lastElementChild.remove();
  }
  function place(m, x, y) {
    m.hidden = false;
    layer(m);
    var w = m.offsetWidth, h = m.offsetHeight;
    m.style.left = Math.round(Math.max(6, Math.min(x, innerWidth - w - 6))) + "px";
    m.style.top = Math.round(Math.max(6, Math.min(y, innerHeight - h - 6))) + "px";
  }
  function openSub(anchor, items) {
    closeSub();
    var s = doc.createElement("div");
    s.className = "rw-menu rw-submenu"; s.setAttribute("data-dsc-role", "menu"); s.setAttribute("role", "menu");
    doc.body.appendChild(s);
    fillMenu(s, typeof items === "function" ? items() : items);
    var r = anchor.getBoundingClientRect();
    s.hidden = false; layer(s);
    var left = r.right + 4;
    if (left + s.offsetWidth > innerWidth - 6) left = r.left - s.offsetWidth - 4;
    s.style.left = Math.round(Math.max(6, left)) + "px";
    s.style.top = Math.round(Math.max(6, Math.min(r.top - 5, innerHeight - s.offsetHeight - 6))) + "px";
    anchor.setAttribute("aria-expanded", "true");
    MENU.sub = s;
  }
  /* anchor: element (toggle) or {x, y} */
  function openMenu(items, anchor, label) {
    var m = menuEl();
    if (menuIsOpen() && anchor && anchor.nodeType === 1 && MENU.opener === anchor) { closeMenu(true); return; }
    closeMenu(false);
    fillMenu(m, items);
    if (!m.children.length) return;
    m.setAttribute("aria-label", label || "Menu");
    if (anchor && anchor.nodeType === 1) {
      var r = anchor.getBoundingClientRect();
      MENU.opener = anchor;
      anchor.setAttribute("aria-expanded", "true");
      m.hidden = false; layer(m);
      var left = anchor.classList.contains("rw-cart-btn") ? r.left : r.right - m.offsetWidth;
      place(m, left, r.bottom + 6);
    } else {
      MENU.opener = doc.activeElement;
      place(m, anchor.x, anchor.y);
    }
    var f = m.querySelector("button");
    if (f && !(anchor && anchor.x != null)) { try { f.focus({ preventScroll: true }); } catch (e) {} }
  }
  doc.addEventListener("pointerdown", function (e) {
    if (!menuIsOpen()) return;
    if (MENU.el.contains(e.target) || (MENU.sub && MENU.sub.contains(e.target))) return;
    if (MENU.opener && MENU.opener.contains && MENU.opener.contains(e.target) && e.button === 0) return; /* the opener toggles itself */
    closeMenu(false);
  }, true);
  doc.addEventListener("keydown", function (e) {
    if (!menuIsOpen()) return;
    var box = MENU.sub || MENU.el;
    var rows = [].slice.call(box.querySelectorAll("button"));
    var i = rows.indexOf(doc.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); if (MENU.sub) { var a = MENU.el.querySelector('[aria-expanded="true"]'); closeSub(); if (a) a.focus(); } else closeMenu(true); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); var n = e.key === "ArrowDown" ? (i + 1) % rows.length : (i - 1 + rows.length) % rows.length; if (rows[n]) rows[n].focus(); }
    else if (e.key === "Home") { e.preventDefault(); rows[0] && rows[0].focus(); }
    else if (e.key === "End") { e.preventDefault(); rows[rows.length - 1] && rows[rows.length - 1].focus(); }
    else if (e.key === "ArrowLeft" && MENU.sub) { e.preventDefault(); var p = MENU.el.querySelector('[aria-expanded="true"]'); closeSub(); if (p) p.focus(); }
    else if (e.key === "Tab") closeMenu(false);
  }, true);

  /* ---------- clipboard ---------- */
  function copyText(text, done) {
    var ok = function () { toast(done, "success"); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(ok, function () { fallbackCopy(text); ok(); });
    } else { fallbackCopy(text); ok(); }
  }
  function fallbackCopy(text) {
    var ta = doc.createElement("textarea"); ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
    doc.body.appendChild(ta); ta.select(); try { doc.execCommand("copy"); } catch (e) {} ta.remove();
  }

  /* ---------- shortcut sheet ---------- */
  var KEYS = [
    ["Cabinet drawers", [["Open IO · Librarian", "Alt+1"], ["CU · Gamemaker", "Alt+2"], ["AB · Detective", "Alt+3"], ["DX · Developer", "Alt+4"], ["TPS · Stamps", "Alt+5"], ["Previous or next drawer header", "↑ ↓"], ["First or last drawer header", "Home End"], ["Open or close the focused drawer", "Enter"]]],
    ["Filing", [["Keep a slip, pin an event, or send to the helper", "Ctrl+Enter"], ["Confirm meta data or a stamp", "Enter"], ["Pin or unpin this file (stop following)", "Ctrl+P"], ["Open by path…", "Ctrl+O"]]],
    ["Everywhere", [["Close the open menu, peek, dialog, or form", "Esc"], ["Keyboard shortcuts", "? or Ctrl+/"]]]
  ];
  var sheet = null;
  function shortcutsOpen() { return !!(sheet && sheet.open); }
  function closeShortcuts() { if (shortcutsOpen()) sheet.close(); }
  function showShortcuts() {
    if (shortcutsOpen()) { closeShortcuts(); return; }
    if (!sheet) {
      sheet = doc.createElement("dialog");
      sheet.className = "rw-dialog rw-keys"; sheet.id = "rwKeys";
      sheet.setAttribute("aria-label", "Keyboard shortcuts");
      doc.body.appendChild(sheet);
      sheet.addEventListener("click", function (e) {
        if (e.target !== sheet) return;
        var r = sheet.getBoundingClientRect();
        if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) sheet.close();
      });
    }
    sheet.textContent = "";
    var h = doc.createElement("h3"); h.className = "rw-dialog-title"; h.textContent = "Keyboard shortcuts"; sheet.appendChild(h);
    KEYS.forEach(function (g) {
      var t = doc.createElement("div"); t.className = "rw-keys-group"; t.textContent = g[0]; sheet.appendChild(t);
      g[1].forEach(function (row) {
        var d = doc.createElement("div"); d.className = "rw-keys-row";
        var a = doc.createElement("span"); a.textContent = row[0];
        var k = doc.createElement("kbd"); k.className = "rw-kbd"; k.textContent = row[1];
        d.appendChild(a); d.appendChild(k); sheet.appendChild(d);
      });
    });
    var foot = doc.createElement("div"); foot.className = "rw-dialog-row";
    var ok = doc.createElement("button"); ok.type = "button"; ok.className = "rw-btn-primary"; ok.textContent = "Done";
    ok.addEventListener("click", closeShortcuts);
    foot.appendChild(ok); sheet.appendChild(foot);
    sheet.showModal();
    ok.focus();
  }

  /* ---------- cartridge menu (standalone top bar) ---------- */
  function skinItems() {
    var d = window.__dsc;
    var choice = d && d.choice ? d.choice() : "system";
    var list = [{ label: "Follow Rosewood OS", checkable: true, checked: choice === "system" || choice === "native", run: function () { if (d && d.pick) d.pick("system"); } }];
    var shelf = d && d.list ? d.list() : [];
    var seen = {};
    shelf.forEach(function (s) { seen[s.code] = true; });
    [["cc.dex", "Orbital Obsidian", "#DFB460"], ["cc.dxl", "Solar Alabaster", "#7C6238"]].forEach(function (b) {
      if (!seen[b[0]]) shelf = shelf.concat([{ code: b[0], name: b[1], preview: b[2] }]);
    });
    shelf.forEach(function (s) {
      var name = s.code === "cc.dex" ? "Orbital Obsidian" : s.code === "cc.dxl" ? "Solar Alabaster" : String(s.label || s.name || s.code).replace(/_/g, " ");
      var sw = (s.preview && (s.preview.accent || s.preview.bg)) || (typeof s.preview === "string" ? s.preview : "") || "var(--cab-house-cu)";
      list.push({ label: name, checkable: true, checked: choice === s.code, swatch: sw, run: function () { if (d && d.pick) d.pick(s.code); } });
    });
    return list;
  }
  function cartMenu(btn) {
    openMenu([
      { label: "Dress-up…", icon: "dress", sub: skinItems },
      { sep: true },
      { label: "Restart sideCAB", icon: "restart", run: function () { location.reload(); } }
    ], btn, "sideCAB menu");
  }

  /* ---------- overflow (rare utilities) ---------- */
  function overflowMenu(btn) {
    var api = window.CabLuxHost || {};
    var w = api.where ? api.where() : null;
    openMenu([
      { label: "Open by path…", icon: "path", keys: "Ctrl+O", run: function () { api.openWhere && api.openWhere(); } },
      { label: "Copy path", icon: "copy", hidden: !w, run: function () { copyText(w.path, "Path copied"); } },
      { sep: true },
      { label: "Keyboard shortcuts", icon: "keys", keys: "?", run: showShortcuts }
    ], btn, "More actions");
  }

  /* ---------- right-click menus ---------- */
  function clickIt(n) { if (n) n.click(); }
  function textOf(n) { return n ? String(n.textContent || "").replace(/\s+/g, " ").trim() : ""; }
  function isField(t) { return !!(t && t.closest && t.closest('input, textarea, [contenteditable="true"], [contenteditable=""]')); }
  function fieldMenu(f, e) {
    /* Keep the browser's own spelling suggestions: when a misspelled word is under the pointer, leave the native menu. */
    return null;
  }
  function rowItems(t) {
    var items = [];
    var row = t.closest(".dv-row");
    if (row) {
      var ed = row.querySelector(".dv-edit"), dr = row.querySelector(".dv-drop");
      var link = row.querySelector(".dv-xl");
      if (link) items.push({ label: "Peek at this card", icon: "peek", run: function () { link.click(); } });
      items.push({ label: "Edit meta data", icon: "edit", hidden: !ed, run: function () { clickIt(ed); } });
      items.push({ label: "Copy value", icon: "copyText", run: function () { copyText(textOf(row.querySelector(".dv-value")), "Value copied"); } });
      items.push({ sep: true });
      items.push({ label: "Drop field", icon: "drop", danger: true, hidden: !dr, run: function () { clickIt(dr); } });
      return items;
    }
    var slip = t.closest(".dv-slip");
    if (slip) {
      var tools = slip.querySelectorAll(".dv-slip-meta .dv-edit");
      var on = tools.length > 1 ? tools[0] : null, edit = tools.length ? tools[tools.length - 1] : null;
      var drop = slip.querySelector(".dv-drop");
      if (on) items.push({ label: "Note on this", icon: "noteOn", run: function () { on.click(); } });
      if (edit) items.push({ label: "Edit slip", icon: "edit", run: function () { edit.click(); } });
      items.push({ label: "Copy slip", icon: "copyText", run: function () { copyText([textOf(slip.querySelector(".dv-slip-title")), textOf(slip.querySelector(".dv-slip-body"))].filter(Boolean).join("\n"), "Slip copied"); } });
      if (drop) { items.push({ sep: true }); items.push({ label: "Drop slip", icon: "drop", danger: true, run: function () { drop.click(); } }); }
      return items;
    }
    var stamp = t.closest(".dv-stamp");
    if (stamp) {
      var se = stamp.querySelector(".dv-edit"), sd = stamp.querySelector(".dv-drop");
      items.push({ label: "Edit stamp", icon: "edit", hidden: !se, run: function () { clickIt(se); } });
      items.push({ label: "Copy stamp", icon: "copyText", run: function () { copyText(textOf(stamp.querySelector(".dv-stamp-title")) + " · " + textOf(stamp.querySelector(".dv-stamp-when")), "Stamp copied"); } });
      if (sd) { items.push({ sep: true }); items.push({ label: "Drop stamp", icon: "drop", danger: true, run: function () { sd.click(); } }); }
      return items;
    }
    var era = t.closest(".dv-era");
    if (era) {
      var ee = era.querySelector(".dv-edit"), ed2 = era.querySelector(".dv-drop");
      items.push({ label: "Edit event", icon: "edit", hidden: !ee, run: function () { clickIt(ee); } });
      items.push({ label: "Copy event", icon: "copyText", run: function () { copyText([textOf(era.querySelector(".dv-era-title")), textOf(era.querySelector(".dv-era-body"))].filter(Boolean).join("\n"), "Event copied"); } });
      if (ed2) { items.push({ sep: true }); items.push({ label: "Drop event", icon: "drop", danger: true, run: function () { ed2.click(); } }); }
      return items;
    }
    var pin = t.closest(".dv-pin");
    if (pin) {
      var un = pin.querySelector(".dv-unpin");
      var lk = t.closest(".dv-xl");
      if (lk) items.push({ label: "Peek at this card", icon: "peek", run: function () { lk.click(); } });
      var thread = pin.classList.contains("dv-thread");
      items.push({ label: thread ? "Copy thread" : "Copy tag", icon: "copyText", run: function () { copyText(textOf(pin).replace(/×$/, "").trim(), thread ? "Thread copied" : "Tag copied"); } });
      if (un) { items.push({ sep: true }); items.push({ label: thread ? "Unpin thread" : "Unpin tag", icon: "unpin", danger: true, run: function () { un.click(); } }); }
      return items;
    }
    var tab = t.closest(".cab-tab");
    if (tab) {
      doc.querySelectorAll(".cab-tab").forEach(function (b, n) {
        items.push({ label: textOf(b.querySelector(".cab-tab-code")) + " · " + textOf(b.querySelector(".cab-tab-name")), icon: "house", keys: "Alt+" + (n + 1), checkable: false, run: function () { b.click(); } });
      });
      return items;
    }
    return null;
  }
  function canvasItems() {
    var api = window.CabLuxHost || {};
    var w = api.where ? api.where() : null;
    var items = [];
    var houses = doc.querySelectorAll(".cab-tab");
    if (houses.length) {
      var sub = [];
      houses.forEach(function (b, n) {
        sub.push({ label: textOf(b.querySelector(".cab-tab-code")) + " · " + textOf(b.querySelector(".cab-tab-name")), icon: "house", keys: "Alt+" + (n + 1), run: function () { b.click(); } });
      });
      items.push({ label: "Cabinet house", icon: "house", sub: sub });
    }
    var pin = doc.getElementById("pin");
    if (pin && pin.offsetParent !== null) {
      var on = pin.getAttribute("aria-pressed") === "true";
      items.push({ label: on ? "Unpin (follow the active file)" : "Pin (stop following)", icon: on ? "unpin" : "pin", keys: "Ctrl+P", run: function () { pin.click(); } });
    } else if (pin && api.pinVisible && api.pinVisible()) {
      var on2 = pin.getAttribute("aria-pressed") === "true";
      items.push({ label: on2 ? "Unpin (follow the active file)" : "Pin (stop following)", icon: on2 ? "unpin" : "pin", keys: "Ctrl+P", run: function () { pin.click(); } });
    }
    items.push({ label: "Open by path…", icon: "path", keys: "Ctrl+O", run: function () { api.openWhere && api.openWhere(); } });
    if (w) items.push({ label: "Copy path", icon: "copy", run: function () { copyText(w.path, "Path copied"); } });
    items.push({ sep: true });
    items.push({ label: "Keyboard shortcuts", icon: "keys", keys: "?", run: showShortcuts });
    return items;
  }
  doc.addEventListener("contextmenu", function (e) {
    var t = e.target;
    if (!t || !t.closest) return;
    if (isField(t)) { closeMenu(false); return; } /* native text menu keeps spelling suggestions */
    if (t.closest(".rw-menu, .rw-dialog")) return;
    e.preventDefault();
    var items = rowItems(t) || canvasItems();
    closeMenu(false);
    openMenu(items, { x: e.clientX, y: e.clientY }, "Actions");
  });

  /* ---------- canvas action strip: overflow always; Pin when the host hid the standalone header ---------- */
  function headerShown() {
    var h = doc.querySelector("header.rw-win-bar");
    return !!(h && h.offsetParent !== null && getComputedStyle(h).display !== "none");
  }
  function docked() { return doc.documentElement.hasAttribute("data-cab-dock"); }
  function pinVisible() { return !docked(); }
  function strip() {
    var app = doc.getElementById("app");
    if (!app) return;
    var header = doc.querySelector("header.rw-win-bar");
    var shown = headerShown();
    var drawers = app.querySelector(".cab-drawers");
    var host = shown && header ? header : (drawers || app);
    var old = doc.getElementById("cabActs");
    if (old && old.parentNode === host) { placeActs(old, host, shown); syncPin(old); return; }
    if (old) old.remove();
    var acts = doc.createElement("div");
    acts.className = "cab-acts"; acts.id = "cabActs";
    var pin = doc.createElement("button");
    pin.type = "button"; pin.className = "rw-action-btn cab-pin2"; pin.id = "pinCanvas";
    pin.innerHTML = svg("pin");
    pin.addEventListener("click", function () { var p = doc.getElementById("pin"); if (p) p.click(); syncPin(acts); });
    acts.appendChild(pin);
    var more = doc.createElement("button");
    more.type = "button"; more.className = "rw-action-btn rw-overflow-btn"; more.id = "moreBtn";
    more.setAttribute("aria-haspopup", "menu"); more.setAttribute("aria-expanded", "false");
    more.setAttribute("aria-label", "More actions"); more.setAttribute("data-tip", "More actions");
    more.innerHTML = svg("more");
    more.addEventListener("click", function () { overflowMenu(more); });
    acts.appendChild(more);
    placeActs(acts, host, shown);
    syncPin(acts);
  }
  function placeActs(acts, host, shown) {
    if (shown) {
      var pin = host.querySelector("#pin");
      var controls = host.querySelector("[data-deck-window-controls]");
      var before = controls || (pin ? pin.nextSibling : null);
      if (acts.parentNode !== host || (pin && acts.previousElementSibling !== pin)) {
        if (before) host.insertBefore(acts, before); else host.appendChild(acts);
      }
      acts.classList.remove("is-float");
    } else {
      if (acts.parentNode !== host) host.appendChild(acts);
      acts.classList.add("is-float");
    }
  }
  function syncPin(acts) {
    var pin = acts.querySelector("#pinCanvas");
    var src = doc.getElementById("pin");
    if (!pin || !src) return;
    var show = !headerShown() && !docked();
    pin.hidden = !show;
    var on = src.getAttribute("aria-pressed") === "true";
    pin.setAttribute("aria-pressed", on ? "true" : "false");
    pin.classList.toggle("is-on", on);
    var want = on ? "unpin" : "pin";
    if (pin.getAttribute("data-ic") !== want) { pin.innerHTML = svg(want); pin.setAttribute("data-ic", want); }
    pin.setAttribute("aria-label", on ? "Unpin cabinet" : "Pin cabinet to this file");
    pin.setAttribute("data-tip", on ? "Unpin cabinet" : "Pin cabinet to this file");
    pin.setAttribute("data-tip-keys", "Ctrl+P");
  }
  function watchStrip() {
    var app = doc.getElementById("app");
    if (!app) return;
    var queued = false;
    new MutationObserver(function () {
      if (queued) return;
      queued = true;
      setTimeout(function () { queued = false; strip(); }, 0);
    }).observe(app, { childList: true, subtree: true });
    new MutationObserver(function () { var a = doc.getElementById("cabActs"); if (a) syncPin(a); }).observe(doc.getElementById("pin"), { attributes: true });
    var resync = function () { strip(); };
    new MutationObserver(resync).observe(doc.documentElement, { attributes: true, attributeFilter: ["data-rosewood-hosted", "data-cab-dock"] });
    var head = doc.querySelector("header.rw-win-bar");
    if (head) new MutationObserver(resync).observe(head, { attributes: true, attributeFilter: ["style", "class", "hidden"] });
    window.addEventListener("resize", resync);
    strip();
  }

  /* ---------- boot ---------- */
  function boot() {
    doc.body.classList.add("lux");
    wireTips();
    var cart = doc.getElementById("cartBtn");
    if (cart) {
      cart.innerHTML = '<svg viewBox="0 0 32 32" aria-hidden="true" focusable="false"><path d="M7 6.5h18a2.5 2.5 0 0 1 2.5 2.5v15.5a2 2 0 0 1-2 2h-19a2 2 0 0 1-2-2V9A2.5 2.5 0 0 1 7 6.5Z" fill="currentColor" opacity=".18"/><path d="M7 6.5h18a2.5 2.5 0 0 1 2.5 2.5v15.5a2 2 0 0 1-2 2h-19a2 2 0 0 1-2-2V9A2.5 2.5 0 0 1 7 6.5Z" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M9 6.5v20M23 6.5v20" stroke="currentColor" stroke-width="1.6"/><rect x="12" y="11" width="8" height="6" rx="1" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>';
      cart.addEventListener("click", function () { cartMenu(cart); });
    }
    watchStrip();
    doc.addEventListener("keydown", function (e) {
      var typing = isField(e.target);
      if ((e.key === "?" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) || ((e.ctrlKey || e.metaKey) && e.key === "/")) {
        e.preventDefault(); showShortcuts(); return;
      }
      if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === "p" || e.key === "P")) {
        var p = doc.getElementById("pin");
        if (p && pinVisible()) { e.preventDefault(); p.click(); }
        return;
      }
      if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === "o" || e.key === "O")) {
        e.preventDefault();
        var api = window.CabLuxHost || {};
        api.openWhere && api.openWhere();
        return;
      }
      if (e.key === "Escape") {
        if (shortcutsOpen()) { closeShortcuts(); return; }
        var wm = doc.getElementById("whereMenu");
        if (wm && wm.open) { wm.close(); return; }
      }
    });
  }
  window.CabLux = { toast: toast, clearToasts: clearToasts, svg: svg, showShortcuts: showShortcuts, pinVisible: pinVisible, closeMenu: closeMenu };
  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", boot); else boot();
})();
