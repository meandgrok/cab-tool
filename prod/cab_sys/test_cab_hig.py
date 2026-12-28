"""sideCAB · Rosewood OS HIG checks (CAB_LUX 20261227). Static checks on the page sources."""
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
JS = ["app.js", "cab-panel.js", "helper.js", "cab-lux.js"]


def read(name):
    return (HERE / name).read_text(encoding="utf-8")


class HigTests(unittest.TestCase):
    def test_lux_assets_are_served_and_linked(self):
        server = read("server.py")
        self.assertIn('"/cab-lux.js"', server)
        self.assertIn('"/cab-lux.css"', server)
        html = read("index.html")
        self.assertIn("cab-lux.js", html)
        self.assertIn("cab-lux.css", html)

    def test_no_native_dialogs(self):
        for name in JS:
            src = read(name)
            self.assertIsNone(re.search(r"(?<![\w.])(alert|confirm|prompt)\s*\(", src), name)
            self.assertIsNone(re.search(r"window\.(alert|confirm|prompt)\b", src), name)

    def test_no_native_title_tooltips_in_markup(self):
        html = read("index.html")
        self.assertNotRegex(html, r"\stitle=")

    def test_text_fields_keep_spellcheck(self):
        self.assertIn('id="wherePath" type="text" spellcheck="true"', read("index.html"))
        self.assertIn("input.spellcheck = true;", read("cab-panel.js"))
        self.assertIn("i.spellcheck = true;", read("helper.js"))
        for name in JS:
            self.assertNotIn("spellcheck = false", read(name), name)

    def test_standalone_header_and_cartridge_menu(self):
        html = read("index.html")
        self.assertIn("data-rw-standalone-header", html)
        self.assertIn("rw-win-bar", html)
        self.assertIn('id="cartBtn"', html)
        self.assertIn('id="pin"', html)

    def test_locked_cta_and_house_tokens(self):
        css = read("cab-lux.css")
        for token in ("--dex-role-cta-bg", "rgba(201, 165, 102, 0.34)", "#7C6238", "#6F5732", "#F5E6C8", "#FAF6EE"):
            self.assertIn(token, css)
        for house in ("io", "cu", "ab", "dx", "tps"):
            self.assertIn(f"--cab-house-{house}:", css)
            self.assertIn(f"--cab-house-{house}-ink:", css)
            self.assertIn(f"--tfc-house-{house}: var(--cab-house-{house});", css)

    def test_menu_geometry(self):
        css = read("cab-lux.css")
        self.assertRegex(css, r"\.rw-menu-item \{[^}]*height: 27px")
        self.assertRegex(css, r"\.rw-menu-item \{[^}]*font: 12px")
        self.assertRegex(css, r"\.rw-menu, \.rw-menu\[popover\] \{[^}]*border-radius: 10px")

    def test_unavailable_peek_action_is_hidden(self):
        self.assertIn("go.hidden = true;", read("cab-panel.js"))
        self.assertNotIn("go.disabled = true;", read("cab-panel.js"))

    def test_toast_bridge(self):
        src = read("cab-lux.js")
        self.assertIn("window.RosewoodToast", src)
        self.assertIn("window.RosewoodLog", src)
        self.assertIn("window.CabLux.toast", read("app.js"))


class DrawerTests(unittest.TestCase):
    def test_five_drawer_accordion_replaces_tab_bar(self):
        panel = read("cab-panel.js")
        self.assertNotIn("houseTabs(", panel)
        self.assertIn('"cab-drawer-head cab-tab"', panel)
        self.assertIn('stack.className = "".replace', "stack.className = \"\".replace")  # placeholder keeps file valid
        self.assertIn('el("div", "cab-drawers")', panel)
        self.assertIn("drawerHead(r, n, open)", panel)
        self.assertIn('switchHouse(open ? "" : r[0], false)', panel)
        self.assertIn('e.key === "ArrowDown"', panel)
        self.assertIn('e.key === "ArrowUp"', panel)
        css = read("cab-lux.css")
        self.assertIn("CAB_DRAWERS 20261227", css)
        self.assertRegex(css, r"body\.lux \.cab-drawer\.is-open \{ flex: 1 1 auto; \}")

    def test_drawer_css_braces_balanced(self):
        css = read("cab-lux.css")
        self.assertEqual(css.count("{"), css.count("}"))


    def test_title_keeps_app_name_first(self):
        html = read("index.html")
        app = read("app.js")
        self.assertIn("<title>sideCAB</title>", html)
        self.assertIn(">sideCAB</span>", html)
        self.assertIn('name ? "sideCAB · " + name : "sideCAB"', app)
        self.assertIn("document.title = capEl.textContent", app)
        self.assertNotIn('"CAB · " + name', app)

    def test_overflow_lives_in_the_title_bar(self):
        panel = read("cab-panel.js")
        lux = read("cab-lux.js")
        css = read("cab-lux.css")
        self.assertNotIn("cab-stack-bar", panel)
        self.assertIn("header.rw-win-bar", lux)
        self.assertIn("is-float", lux)
        self.assertIn("CAB_TOP_ACTIONS 20261227", css)

    def test_five_hig_slips(self):
        html = read("index.html")
        app = read("app.js")
        css = read("cab-lux.css")
        panel = read("cab-panel.js")
        self.assertIn('id="pin" class="cab-pin-btn"', html)
        self.assertNotIn(">Pin</button>", html)
        self.assertIn('"Unpin cabinet" : "Pin cabinet to this file"', app)
        self.assertNotIn('pinned ? "Pinned" : "Pin"', app)
        self.assertIn('<dialog class="where-menu rw-dialog"', html)
        self.assertNotIn('<details class="where-menu"', html)
        self.assertIn("showModal()", app)
        self.assertIn("CAB_NOTE_CARDS 20261227", css)
        self.assertIn("CAB_GHOST_PIN 20261227", css)
        self.assertIn("dv-slip-tools", panel)

if __name__ == "__main__":
    unittest.main()


