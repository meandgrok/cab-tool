"""Browser tests: discarding unsaved sideCAB edits really discards them."""
from __future__ import annotations

import json
import os
import sys
import unittest
import urllib.parse
from pathlib import Path

import test_cab_safe_save as base

# Test runners may use a temporary HOME; Playwright and its browsers can still be
# installed for the actual user.
try:
    import pwd
    USER_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
except (ImportError, KeyError, AttributeError):
    USER_HOME = Path.home()
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(USER_HOME / ".cache/ms-playwright"))
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    user_site = USER_HOME / ".local/lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
    if user_site.is_dir() and str(user_site) not in sys.path:
        sys.path.append(str(user_site))
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sync_playwright = None

HOST = """<!doctype html><html><body style="margin:0">
<button id="hostClose">Close window</button>
<div id="hostAsk" hidden><span>Close CAB without saving?</span>
<button id="stay">Stay</button><button id="discardClose">Close without saving</button></div>
<script>
var src = SRC;
window.dirtyReports = [];
window.openCab = function () {
  var f = document.createElement('iframe'); f.id = 'cab'; f.src = src;
  f.style.cssText = 'width:100%;height:850px;border:0'; document.body.appendChild(f);
};
window.queryDirty = function () {
  return new Promise(function (resolve) {
    var id = String(Math.random()), f = document.getElementById('cab');
    function got(e) {
      if (e.source === f.contentWindow && e.data && e.data.t === 'dirty-state' && e.data.query_id === id) {
        window.removeEventListener('message', got); resolve(e.data.dirty);
      }
    }
    window.addEventListener('message', got);
    f.contentWindow.postMessage({desk:'cc.srf', t:'query-dirty', query_id:id}, '*');
  });
};
window.addEventListener('message', function (e) {
  if (e.data && e.data.t === 'dirty') window.dirtyReports.push(e.data.dirty);
});
document.getElementById('hostClose').onclick = async function () {
  if (await queryDirty()) document.getElementById('hostAsk').hidden = false;
  else document.getElementById('cab').remove();
};
document.getElementById('stay').onclick = function () { document.getElementById('hostAsk').hidden = true; };
document.getElementById('discardClose').onclick = function () {
  document.getElementById('hostAsk').hidden = true; document.getElementById('cab').remove();
};
openCab();
</script></body></html>"""

TEXT = "unsaved typed text"


@unittest.skipIf(sync_playwright is None, "playwright is not installed")
class DiscardBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sc = base.Scratch()
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception:
            cls.pw.stop()
            cls.sc.close()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.sc.close()

    def setUp(self):
        self.card = self.sc.card(False, "card")
        self.other = self.sc.card(False, "other")
        (self.other / "rosedoc.yaml").write_text(
            'rosedoc: 1\ncrate: crate.00000000000000A2\ntitle: "Other card"\nkind: note\n', encoding="utf-8")
        self.ctx = self.browser.new_context(viewport={"width": 480, "height": 900})
        self.origin = f"http://127.0.0.1:{self.sc.port}"
        self.ctx.route(lambda url: not url.startswith(self.origin), lambda route: route.abort())
        self.page = self.ctx.new_page()
        self.page.set_default_timeout(5000)
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.f = self.page

    def tearDown(self):
        self.ctx.close()
        self.assertEqual(self.errors, [])

    def cardpath(self, card=None):
        return str((card or self.card) / "file.md")

    def url(self, card=None):
        return self.origin + "/?" + urllib.parse.urlencode({"path": self.cardpath(card)})

    def open(self, popup=False):
        if popup:
            html = HOST.replace("SRC", json.dumps(self.url()))
            self.page.route(self.origin + "/test-host", lambda r: r.fulfill(
                status=200, content_type="text/html", body=html))
            self.page.goto(self.origin + "/test-host")
            self.f = self.page.frame_locator("#cab")
        else:
            self.page.goto(self.url())
        self.f.locator("#cab-drawer-head-io").wait_for()
        if self.f.locator("#cab-drawer-head-io").get_attribute("aria-expanded") != "true":
            self.f.locator("#cab-drawer-head-io").click()
        self.before = base.snapshot(self.card)

    def field(self, name="dlg-value"):
        return self.f.locator(f'#app [data-slot="{name}"]')

    def edit_status(self, text=TEXT):
        self.f.locator(".dv-meta .dv-row").first.locator(".dv-edit").click()
        self.field().click()
        self.field().fill(text)
        self.assert_dirty(True)

    def dirty(self):
        return self.f.locator("html").evaluate(
            """() => ({flag: document.documentElement.dataset.dirty === 'true',
                       win: !!window.__rosewoodDirty})""")

    def assert_dirty(self, expected):
        # Dirty markers are also updated by short timers after input events.
        self.page.wait_for_timeout(60)
        self.assertEqual(self.dirty(), {"flag": expected, "win": expected})

    def unload_blocked(self):
        return self.f.locator("html").evaluate("""() => {
          const e = new Event('beforeunload', {cancelable: true});
          window.dispatchEvent(e);
          return e.defaultPrevented;
        }""")

    def choose(self, discard):
        dialog = self.f.locator("#cabUnsaved")
        dialog.wait_for(state="visible")
        self.assertEqual(self.f.locator("#cabUnsaved").count(), 1)
        dialog.get_by_role("button", name="Discard changes" if discard else "Keep editing", exact=True).click()
        dialog.wait_for(state="detached")
        self.page.wait_for_timeout(100)

    def cancel(self):
        self.f.locator(".dv-modal .dv-cancel").click()

    def away(self):
        self.f.locator("#cab-drawer-head-ab").click()

    def switch(self):
        self.f.locator("html").evaluate("""(el, path) => {
          document.getElementById('wherePath').value = path;
          document.getElementById('whereForm').requestSubmit();
        }""", self.cardpath(self.other))

    def refuse(self):
        meta = self.card / "meta.yaml"
        with meta.open("ab") as f:
            f.write(b"duplicate: one\r\nduplicate: two\r\n")
        # Reload so the refusal is the unsafe file itself, not a stale signature.
        self.page.reload()
        self.f.locator("#cab-drawer-head-io").wait_for()
        if self.f.locator("#cab-drawer-head-io").get_attribute("aria-expanded") != "true":
            self.f.locator("#cab-drawer-head-io").click()
        self.before = base.snapshot(self.card)
        self.edit_status()
        self.f.locator(".dv-modal .dv-ok").click()
        self.f.locator("#cabSaveError").wait_for()

    def unchanged_disk(self):
        clean = lambda d: {k: v for k, v in d.items() if not k.endswith(".cabinet.lock")}
        self.assertEqual(clean(base.snapshot(self.card)), clean(self.before))

    def assert_discarded(self):
        self.page.wait_for_timeout(150)
        self.assertEqual(self.f.locator("#app .dv-modal, #app .dv-pad, #app .dv-era-pad").count(), 0)
        values = self.f.locator("#app input, #app textarea").evaluate_all("(els) => els.map(e => e.value)")
        self.assertFalse(any(TEXT in v for v in values), values)
        self.assertNotIn(TEXT, self.f.locator("#app").inner_text())
        self.assertEqual(self.f.locator("#cabSaveError, #cabEventError").count(), 0)
        self.assert_dirty(False)
        self.assertFalse(self.unload_blocked())
        self.unchanged_disk()

    def assert_saved_status(self):
        head = self.f.locator("#cab-drawer-head-io")
        if head.get_attribute("aria-expanded") != "true":
            head.click()
        self.assertEqual(self.f.locator(".dv-meta .dv-row").first.locator(".dv-value").inner_text().strip(), "draft")

    def roundtrip(self, trigger):
        trigger()
        self.choose(False)
        self.assertEqual(self.field().input_value(), TEXT)
        self.assert_dirty(True)
        self.assertTrue(self.unload_blocked())
        trigger()
        self.choose(True)
        self.assert_discarded()

    def test_cancel(self):
        self.open()
        self.edit_status()
        self.roundtrip(self.cancel)
        self.assert_saved_status()
        self.f.locator(".dv-meta .dv-row").first.locator(".dv-edit").click()
        self.assertEqual(self.field().input_value(), "draft")

    def test_click_away(self):
        self.open()
        self.edit_status()
        self.roundtrip(self.away)
        self.assertEqual(self.f.locator("#cab-drawer-head-ab").get_attribute("aria-expanded"), "true")
        self.assert_saved_status()

    def test_switch_cards(self):
        self.open()
        self.edit_status()
        self.switch()
        self.choose(False)
        self.assertEqual(self.field().input_value(), TEXT)
        self.assert_dirty(True)
        self.switch()
        self.choose(True)
        self.page.wait_for_function("document.title.includes('Other card')")
        self.assert_discarded()
        self.f.locator("html").evaluate("""(el, path) => {
          document.getElementById('wherePath').value = path;
          document.getElementById('whereForm').requestSubmit();
        }""", self.cardpath())
        self.page.wait_for_function("document.title.includes('Scratch card')")
        self.assert_saved_status()
        self.assert_discarded()

    def test_refused_save_discard_and_single_message(self):
        self.open()
        self.refuse()
        box = self.f.locator("#cabSaveError")
        self.assertIn("sideCAB can't safely change", box.inner_text())
        self.assertEqual(self.page.locator("#rwToasts .rw-toast").count(), 0)
        self.assertTrue(box.evaluate("""el => {
          const h = el.querySelector('strong'), r = h.getBoundingClientRect();
          return h.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2));
        }"""))
        self.roundtrip(lambda: self.f.locator("#cabSaveError").get_by_role(
            "button", name="Discard changes", exact=True).click())
        self.assert_saved_status()

    def test_cancel_after_refused_removal(self):
        self.open()
        meta = self.card / "meta.yaml"
        with meta.open("ab") as f:
            f.write(b"duplicate: one\r\nduplicate: two\r\n")
        self.page.reload()
        self.f.locator(".dv-meta .dv-row").first.wait_for()
        self.before = base.snapshot(self.card)
        self.f.locator(".dv-meta .dv-row").nth(1).locator(".dv-drop").click()
        self.f.locator("#cabSaveError").wait_for()
        self.f.locator(".dv-meta .dv-row").first.locator(".dv-edit").click()
        self.field().fill(TEXT)
        self.cancel()
        self.choose(True)
        self.assert_discarded()
        self.assert_saved_status()
        self.assertEqual(self.f.locator(".dv-meta .dv-row").count(), 2)

    def test_popped_out_window_close(self):
        self.open(popup=True)
        self.edit_status()
        self.page.locator("#hostClose").click()
        self.page.locator("#stay").click()
        self.assertEqual(self.field().input_value(), TEXT)
        self.assert_dirty(True)
        self.assertTrue(self.page.evaluate("queryDirty()"))
        self.page.locator("#hostClose").click()
        self.page.locator("#discardClose").click()
        self.assertEqual(self.page.locator("#cab").count(), 0)
        self.unchanged_disk()
        self.page.evaluate("openCab()")
        self.f = self.page.frame_locator("#cab")
        self.f.locator("#cab-drawer-head-io").wait_for()
        self.assert_discarded()
        self.assert_saved_status()
        self.assertFalse(self.page.evaluate("queryDirty()"))

    def test_two_open_forms(self):
        for route in ("cancel", "click away", "switch"):
            with self.subTest(route=route):
                self.open()
                self.f.locator("#cab-drawer-head-cu").click()
                # Open the note first, then type into both forms.
                self.f.locator("#cab-drawer-cu").get_by_role("button", name="Archivist slip").click()
                self.field("note").fill(TEXT + " note")
                self.field("loom-from").fill(TEXT + " loom")
                self.assert_dirty(True)

                def trigger():
                    if route == "cancel":
                        self.f.locator(".dv-pad-cancel").click()
                    elif route == "click away":
                        self.away()
                    else:
                        self.switch()

                trigger()
                self.choose(False)
                self.assertEqual(self.field("note").input_value(), TEXT + " note")
                self.assertEqual(self.field("loom-from").input_value(), TEXT + " loom")
                self.assert_dirty(True)
                trigger()
                self.choose(True)
                if route == "switch":
                    self.page.wait_for_function("document.title.includes('Other card')")
                    self.f.locator("#cab-drawer-head-cu").wait_for()
                self.assert_discarded()
                cu = self.f.locator("#cab-drawer-head-cu")
                if cu.get_attribute("aria-expanded") != "true":
                    cu.click()
                self.assertEqual(self.field("loom-from").input_value(), "")

    def test_other_form_types(self):
        self.open()
        cases = [
            ("io", lambda: self.f.locator("#cab-drawer-io .dv-composer .dv-toggle").click(), "note", ".dv-pad-cancel"),
            ("tps", lambda: self.f.locator(".dv-clock").click(), "dlg", ".dv-modal .dv-cancel"),
            ("tps", lambda: self.f.locator(".dv-era .dv-edit").first.click(), "era", ".dv-pad-cancel"),
        ]
        for house, start, name, cancel in cases:
            with self.subTest(house=house, field=name):
                head = self.f.locator(f"#cab-drawer-head-{house}")
                if head.get_attribute("aria-expanded") != "true":
                    head.click()
                start()
                self.field(name).fill(TEXT)
                self.assert_dirty(True)
                self.roundtrip_field(name, cancel)

    def roundtrip_field(self, name, cancel):
        self.f.locator(cancel).click()
        self.choose(False)
        self.assertEqual(self.field(name).input_value(), TEXT)
        self.assert_dirty(True)
        self.f.locator(cancel).click()
        self.choose(True)
        self.assert_discarded()

    def test_collapsed_helper_keeps_warning(self):
        self.ctx.add_init_script("localStorage.setItem('cab.helper.provider','ollama');")
        self.open()
        toggle = self.f.locator("#helper .wh-tog")
        toggle.click()
        ta = self.f.locator('#helper textarea')
        ta.fill("helper draft")
        self.assert_dirty(True)
        toggle.click()
        self.assert_dirty(True)
        self.switch()
        self.choose(False)
        toggle.click()
        self.assertEqual(self.f.locator("#helper textarea").input_value(), "helper draft")
        self.switch()
        self.choose(True)
        self.page.wait_for_function("document.title.includes('Other card')")
        self.f.locator("#cab-drawer-head-io").wait_for()
        self.assertEqual(self.f.locator("#helper textarea").input_value(), "")
        self.assert_discarded()

    def test_beforeunload_after_real_click_and_typing(self):
        self.open()
        self.assertFalse(self.unload_blocked())
        self.f.locator(".dv-meta .dv-row").first.locator(".dv-edit").click()
        self.field().click()
        self.page.keyboard.press("End")
        self.page.keyboard.type(" changed")
        self.assert_dirty(True)
        self.assertTrue(self.unload_blocked())

        dialogs = []
        def dismiss(d):
            dialogs.append(d.type)
            d.dismiss()
        self.page.on("dialog", dismiss)
        # Navigating away exercises the browser's own beforeunload prompt.
        try:
            self.page.goto("about:blank", timeout=2000)
        except Exception:
            pass
        self.page.wait_for_timeout(200)
        self.assertEqual(dialogs, ["beforeunload"])
        self.assertTrue(self.page.url.startswith(self.origin))
        self.assertEqual(self.field().input_value(), "draft changed")

        self.page.remove_listener("dialog", dismiss)
        self.cancel()
        self.choose(True)
        self.assertFalse(self.unload_blocked())
        self.page.goto("about:blank")


if __name__ == "__main__":
    unittest.main(verbosity=2)
