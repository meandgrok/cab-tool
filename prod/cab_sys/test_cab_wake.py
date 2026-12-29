"""SIDECAB_WAKE 20261112 regression: the side dock's cc.cab must wake THE FILE CABINET
when nothing answers on its port, instead of saying "THE FILE CABINET did not answer".

Runs on scratch only: a fake tfc server.py in a temp folder on a free port.
    python test_cab_wake.py
"""

from __future__ import annotations

import json
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server as cab  # noqa: E402

FAKE_TFC = r'''
import json, os, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _j(self, doc):
        raw = json.dumps(doc).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        if self.path.startswith("/api/quit"):
            self._j({"ok": True}); threading.Thread(target=srv.shutdown).start(); return
        if self.path.startswith("/api/connectors"):
            from pathlib import Path
            base = str(Path(__file__).resolve().parent)
            return self._j({"ok": True, "connectors": [{"id": i, "path": base} for i in ("scratch", "s")]})
        if self.path.startswith("/api/health"):
            return self._j({"ok": True, "sku": "cc.tfc", "service": "file-cabinet"})
        return self._j({"ok": True, "fake": True, "path": self.path,
                        "host": os.environ.get("TFC_HOST"), "lan": os.environ.get("TFC_LAN_FILE", "")})
    def do_PUT(self):
        n = int(self.headers.get("Content-Length") or 0)
        self._j({"ok": True, "fake": True, "got": json.loads(self.rfile.read(n) or b"{}")})
srv = ThreadingHTTPServer((os.environ["TFC_HOST"], int(os.environ["TFC_PORT"])), H)
srv.serve_forever()
'''


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def call(port: int, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


class CabWakesTfc(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="cab_wake_scratch_"))
        self.card = self.tmp / "x.rosedoc"
        self.card.mkdir()
        (self.card / "rosedoc.yaml").write_text("rosedoc: 1\ntitle: Scratch\n", encoding="utf-8")
        (self.card / "file.md").write_text("# Scratch\n", encoding="utf-8")
        (self.tmp / "server.py").write_text(FAKE_TFC, encoding="utf-8")
        self.tfc_port = free_port()
        self.saved = (cab.TFC_URL, cab.TFC_DIR, cab.TFC_AUTOSTART, dict(cab._WOKE))
        cab.TFC_URL = f"http://127.0.0.1:{self.tfc_port}"
        cab.TFC_DIR = self.tmp
        cab.TFC_AUTOSTART = True
        cab._WOKE.update(at=0.0, spawns=0)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), cab.Handler)
        self.cab_port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        if cab._tfc_up():
            try:
                urllib.request.urlopen(cab.TFC_URL + "/api/quit", timeout=5).read()
            except (urllib.error.URLError, OSError):
                pass
            for _ in range(40):
                if not cab._tfc_up(0.3):
                    break
                time.sleep(0.1)
        cab.TFC_URL, cab.TFC_DIR, cab.TFC_AUTOSTART, woke = self.saved
        cab._WOKE.clear()
        cab._WOKE.update(woke)
        for _ in range(30):  # the fake tfc may still hold its folder for a moment after quitting
            shutil.rmtree(self.tmp, ignore_errors=True)
            if not self.tmp.exists():
                break
            time.sleep(0.2)

    def test_cabinet_read_wakes_a_stopped_tfc(self) -> None:
        self.assertFalse(cab._tfc_up())
        code, doc = call(self.cab_port, "/api/tfc/cabinets?c=scratch&p=x.rosedoc")
        self.assertEqual(code, 200, doc)
        self.assertEqual(doc.get("title"), "Scratch")
        self.assertEqual(cab._WOKE["spawns"], 1)
        with urllib.request.urlopen(cab.TFC_URL + "/api/check", timeout=5) as r:
            fake = json.loads(r.read())
        self.assertEqual(fake.get("host"), "127.0.0.1")   # woken tfc stays local
        self.assertEqual(fake.get("lan"), "")             # never with a LAN file

    def test_cabinet_write_is_retried_after_wake(self) -> None:
        code, doc = call(self.cab_port, "/api/tfc/cabinets?c=scratch&p=x.rosedoc", "PUT",
                         {"io": {"fields": [{"type": "input", "label": "Status", "value": "saved here"}]}})
        self.assertEqual(code, 200, doc)
        self.assertIn("saved here", (self.card / "meta.yaml").read_text(encoding="utf-8"))
        self.assertEqual(cab._WOKE["spawns"], 1)

    def test_parallel_requests_spawn_once(self) -> None:
        out: list[int] = []
        ts = [threading.Thread(target=lambda: out.append(call(self.cab_port, "/api/tfc/cabinets?c=s&p=x.rosedoc")[0]))
              for _ in range(5)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(out, [200] * 5)
        self.assertEqual(cab._WOKE["spawns"], 1)

    def test_no_wake_when_turned_off(self) -> None:
        cab.TFC_AUTOSTART = False
        code, doc = call(self.cab_port, "/api/tfc/cabinets?c=s&p=x")
        self.assertEqual(code, 502)
        self.assertEqual(doc.get("error"), "THE FILE CABINET did not answer")
        self.assertEqual(cab._WOKE["spawns"], 0)

    def test_never_starts_a_remote_tfc(self) -> None:
        cab.TFC_URL = "http://192.0.2.1:43179"
        self.assertIsNone(cab._tfc_addr())
        self.assertFalse(cab.wake_tfc())
        self.assertEqual(cab._WOKE["spawns"], 0)

    def test_running_tfc_is_used_without_spawning(self) -> None:
        self.assertTrue(cab.wake_tfc())
        cab._WOKE["spawns"] = 0
        code, _ = call(self.cab_port, "/api/tfc/health")
        self.assertEqual(code, 200)
        self.assertEqual(cab._WOKE["spawns"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)