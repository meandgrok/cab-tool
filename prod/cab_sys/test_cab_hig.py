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


if __name__ == "__main__":
    unittest.main()
