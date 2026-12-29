"""SIDECAB_LOCAL 20261228: sideCAB opens a local roseDOC even when no File Cabinet connector covers it
(the Rosewood8 Surface layout: roms/cc.cab, decks under .mypi/decks, no mypi.yaml / connectors.yaml,
fileCAB not running), and still passes connector-backed files through to fileCAB.

Scratch only: a temp Surface tree, sideCAB and a fake fileCAB on free ports.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIDECAB_ROM = HERE.parents[1]

FAKE_TFC = r'''
import json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _j(self, doc):
        raw = json.dumps(doc).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        if self.path.startswith("/api/health"):
            return self._j({"ok": True, "sku": "cc.tfc"})
        return self._j({"ok": True, "fake": True, "path": self.path})
srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ["TFC_PORT"])), H)
srv.serve_forever()
'''


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def make_rosedoc(folder: Path, title: str) -> Path:
    folder.mkdir(parents=True)
    (folder / "rosedoc.yaml").write_text(f"rosedoc: 1\ntitle: {title}\n", encoding="utf-8")
    (folder / "file.md").write_text(f"# {title}\n", encoding="utf-8")
    (folder / "meta.yaml").write_text(
        "io:\n  fields:\n    - type: input\n      label: kind\n      value: ven\nab:\n  fields: []\n"
        "dx:\n  fields: []\ntps:\n  stamps: []\n", encoding="utf-8")
    (folder / "cu-tags.yaml").write_text("next: 1\nthoughts: []\n", encoding="utf-8")
    (folder / "cabinet.notes").write_text("", encoding="utf-8")
    return folder


def get(port: int, route: str, **q: str) -> tuple[int, dict]:
    url = f"http://127.0.0.1:{port}{route}" + ("?" + urllib.parse.urlencode(q) if q else "")
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def put(port: int, path: str, body: dict, **q: str) -> tuple[int, dict]:
    url = f"http://127.0.0.1:{port}{path}?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="PUT",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


class SurfaceLayout(unittest.TestCase):
    """surface-official/roms/cc.cab + roms/cc.tfc, no connectors anywhere, fileCAB stopped."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="cab_surface_"))
        cls.surface = cls.tmp / "surface-official"
        roms = cls.surface / "roms"
        roms.mkdir(parents=True)
        shutil.copytree(SIDECAB_ROM / "prod", roms / "cc.cab" / "prod")
        (roms / "cc.tfc" / "prod" / "tfc_sys").mkdir(parents=True)
        (roms / "cc.tfc" / "prod" / "tfc_sys" / "server.py").write_text(FAKE_TFC, encoding="utf-8")
        cls.card = make_rosedoc(cls.surface / ".mypi" / "decks" / "run-01" / "terms" / "ven.rosedoc", "ven")
        cls.doc = make_rosedoc(cls.surface / "my-files" / "doc.rosedoc", "doc")
        (cls.surface / "my-files" / "loose.md").write_text("# Loose\n", encoding="utf-8")
        cls.cab_port, cls.tfc_port = free_port(), free_port()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CAB_", "MYPI_", "TFC_"))}
        env.update(CAB_PORT=str(cls.cab_port), CAB_TFC_URL=f"http://127.0.0.1:{cls.tfc_port}",
                   CAB_BAK_DIR=str(cls.tmp / "bak"))
        cls.proc = subprocess.Popen([sys.executable, "prod/cab_sys/server.py"], cwd=str(roms / "cc.cab"), env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try:
                if get(cls.cab_port, "/api/health")[0] == 200:
                    break
            except OSError:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        cls.proc.wait(10)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_no_connectors_files_exist(self) -> None:
        for rel in ("mypi.yaml", ".mypi/connectors.yaml", "app-data/connectors.yaml", "roms/cc.cab/store/connectors.yaml"):
            self.assertFalse((self.surface / rel).exists(), rel)

    def test_where_deck_card_is_local(self) -> None:
        code, doc = get(self.cab_port, "/api/where", path=str(self.card))
        self.assertEqual(code, 200, doc)
        self.assertEqual((doc["kind"], doc["c"], doc.get("local")), ("rosedoc", "local", True))
        self.assertEqual(doc["p"], str(self.card.resolve()))

    def test_where_file_inside_package_and_my_files_doc(self) -> None:
        for p in (self.card / "file.md", self.doc):
            code, doc = get(self.cab_port, "/api/where", path=str(p))
            self.assertEqual(code, 200, doc)
            self.assertEqual(doc["kind"], "rosedoc")

    def test_where_file_url_and_backslashes(self) -> None:
        code, doc = get(self.cab_port, "/api/where", path="file://" + str(self.doc))
        self.assertEqual(code, 200, doc)
        code, doc = get(self.cab_port, "/api/where", path=str(self.card).replace("/", "\\"))
        self.assertEqual(code, 200, doc)

    def test_where_missing_or_plain_folder_still_rejected(self) -> None:
        self.assertEqual(get(self.cab_port, "/api/where", path=str(self.surface / "my-files" / "nope.rosedoc"))[0], 400)
        self.assertEqual(get(self.cab_port, "/api/where", path=str(self.surface / "my-files"))[0], 400)
        self.assertEqual(get(self.cab_port, "/api/where", path="")[0], 400)

    def test_local_cabinets_read_and_save_without_filecab(self) -> None:
        code, cab = get(self.cab_port, "/api/tfc/cabinets", c="local", p=str(self.card))
        self.assertEqual(code, 200, cab)
        self.assertEqual(cab["io"]["fields"][0]["value"], "ven")
        cab["io"]["fields"][0]["value"] = "saved locally"
        cab["notes"] = [{"house": "ab", "title": "Lead", "body": "note body"}]
        code, saved = put(self.cab_port, "/api/tfc/cabinets", cab, c="local", p=str(self.card))
        self.assertEqual(code, 200, saved)
        self.assertIn("saved locally", (self.card / "meta.yaml").read_text(encoding="utf-8"))
        self.assertIn("note body", (self.card / "cabinet.notes").read_text(encoding="utf-8"))
        code, again = get(self.cab_port, "/api/tfc/cabinets", c="local", p=str(self.card / "file.md"))
        self.assertEqual(again["notes"][0]["title"], "Lead")

    def test_local_stale_save_is_refused(self) -> None:
        code, cab = get(self.cab_port, "/api/tfc/cabinets", c="local", p=str(self.doc))
        cab["meta_sig"] = "0000000000000000"
        code, res = put(self.cab_port, "/api/tfc/cabinets", cab, c="local", p=str(self.doc))
        self.assertEqual(code, 409, res)
        self.assertTrue(res.get("stale"))

    def test_local_handle_rejects_non_rosedoc_and_traversal(self) -> None:
        for p in (str(self.surface / "my-files"), str(self.surface / "my-files" / "loose.md"),
                  str(self.card) + "/../../../../../../etc", "relative.rosedoc", ""):
            code, res = get(self.cab_port, "/api/tfc/cabinets", c="local", p=p)
            self.assertEqual(code, 400, (p, res))

    def test_local_notes_routes(self) -> None:
        code, res = get(self.cab_port, "/api/tfc/notes", c="local", p=str(self.doc))
        self.assertEqual(code, 200, res)
        self.assertTrue(res["ok"])

    def test_local_single_note_routes_match_note_id(self) -> None:
        doc = make_rosedoc(self.surface / "my-files" / "single-note.rosedoc", "single note")
        code, cab = get(self.cab_port, "/api/tfc/cabinets", c="local", p=str(doc))
        self.assertEqual(code, 200, cab)
        cab["notes"] = [{"house": "ab", "title": "Clue", "body": "first body"},
                        {"house": "io", "title": "Other", "body": "other body"}]
        code, saved = put(self.cab_port, "/api/tfc/cabinets", cab, c="local", p=str(doc))
        self.assertEqual(code, 200, saved)
        code, listed = get(self.cab_port, "/api/tfc/notes", c="local", p=str(doc))
        self.assertEqual(code, 200, listed)
        ids = {n["title"]: n.get("note_id") or n.get("id") for n in listed["notes"]}
        clue = ids["Clue"]
        self.assertTrue(clue, listed)

        code, one = get(self.cab_port, "/api/tfc/note", c="local", p=str(doc), id=clue)
        self.assertEqual(code, 200, one)
        self.assertEqual(one["note"]["title"], "Clue")
        self.assertEqual(get(self.cab_port, "/api/tfc/note", c="local", p=str(doc), id="n-missing")[0], 404)

        code, upd = put(self.cab_port, "/api/tfc/note", {"id": clue, "body": "edited body"}, c="local", p=str(doc))
        self.assertEqual(code, 200, upd)
        code, one = get(self.cab_port, "/api/tfc/note", c="local", p=str(doc), id=clue)
        self.assertEqual(one["note"]["body"], "edited body")
        self.assertEqual(len(upd["notes"]), 2)

        code, gone = put(self.cab_port, "/api/tfc/note", {"id": clue, "delete": True}, c="local", p=str(doc))
        self.assertEqual(code, 200, gone)
        self.assertEqual([n["title"] for n in gone["notes"]], ["Other"])
        self.assertEqual(get(self.cab_port, "/api/tfc/note", c="local", p=str(doc), id=clue)[0], 404)
        self.assertEqual(put(self.cab_port, "/api/tfc/note", {"id": clue, "delete": True}, c="local", p=str(doc))[0], 404)

    def test_local_loose_md_and_convert(self) -> None:
        loose = self.surface / "my-files" / "loose.md"
        code, doc = get(self.cab_port, "/api/where", path=str(loose))
        self.assertEqual((code, doc["kind"], doc["c"]), (200, "md", "local"))
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.cab_port}/api/tfc/convert?" + urllib.parse.urlencode({"c": "local", "p": str(loose)}),
            data=b"{}", method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:
            res = json.loads(r.read())
        self.assertTrue(res["ok"], res)
        self.assertTrue((self.surface / "my-files" / "loose.rosedoc" / "rosedoc.yaml").is_file())
        self.assertFalse(loose.exists())

    def test_eras_on_local_package(self) -> None:
        code, res = get(self.cab_port, "/api/eras", path=str(self.doc))
        self.assertEqual(code, 200, res)


class FindTfcDir(unittest.TestCase):
    def setUp(self) -> None:
        sys.path.insert(0, str(HERE))
        import server as cab
        self.cab = cab
        self.tmp = Path(tempfile.mkdtemp(prefix="cab_find_"))
        self.saved = cab.ROM

    def tearDown(self) -> None:
        self.cab.ROM = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _mk(self, name: str) -> Path:
        d = self.tmp / "roms" / name / "prod" / "tfc_sys"
        d.mkdir(parents=True)
        (d / "server.py").write_text("", encoding="utf-8")
        return d

    def _find(self) -> Path:
        old = os.environ.pop("CAB_TFC_DIR", None)
        try:
            return self.cab._find_tfc_dir()
        finally:
            if old is not None:
                os.environ["CAB_TFC_DIR"] = old

    def test_finds_sibling_cc_tfc(self) -> None:
        self.cab.ROM = self.tmp / "roms" / "cc.cab"
        want = self._mk("cc.tfc")
        self.assertEqual(self._find(), want)

    def test_finds_sibling_filecab(self) -> None:
        self.cab.ROM = self.tmp / "roms" / "cc.cab"
        want = self._mk("fileCAB")
        self.assertEqual(self._find(), want)

    def test_still_finds_collection_layout(self) -> None:
        self.cab.ROM = self.tmp / "roms" / "cc.cab"
        want = self._mk("FILE-CABINET")
        self.assertEqual(self._find(), want)


class ConnectorPassThrough(unittest.TestCase):
    """A file under a registered connector is checked by fileCAB (waking the sibling cc.tfc), then saved safely."""

    def test_sibling_filecab_connectors_and_passthrough(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="cab_conn_"))
        try:
            surface = tmp / "surface-official"
            roms = surface / "roms"
            shutil.copytree(SIDECAB_ROM / "prod", roms / "cc.cab" / "prod")
            lib = surface / "library"
            doc = make_rosedoc(lib / "kept.rosedoc", "kept")
            loose_doc = make_rosedoc(surface / "my-files" / "outside.rosedoc", "outside")
            (roms / "cc.tfc" / "store").mkdir(parents=True)
            (roms / "cc.tfc" / "store" / "connectors.yaml").write_text(
                f"schema: cc.tfc.connectors.v1\nconnectors:\n- id: lib1\n  name: Library\n  path: {json.dumps(str(lib))}\n",
                encoding="utf-8")
            tfc = roms / "cc.tfc" / "prod" / "tfc_sys"
            tfc.mkdir(parents=True)
            (tfc / "server.py").write_text(FAKE_TFC, encoding="utf-8")
            cab_port, tfc_port = free_port(), free_port()
            env = {k: v for k, v in os.environ.items() if not k.startswith(("CAB_", "MYPI_", "TFC_"))}
            env.update(CAB_PORT=str(cab_port), CAB_TFC_URL=f"http://127.0.0.1:{tfc_port}", CAB_BAK_DIR=str(tmp / "bak"))
            proc = subprocess.Popen([sys.executable, "prod/cab_sys/server.py"], cwd=str(roms / "cc.cab"), env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                for _ in range(60):
                    try:
                        if get(cab_port, "/api/health")[0] == 200:
                            break
                    except OSError:
                        time.sleep(0.1)
                code, w = get(cab_port, "/api/where", path=str(doc))
                self.assertEqual(code, 200, w)
                self.assertEqual((w["c"], w["p"]), ("lib1", "kept.rosedoc"))
                self.assertFalse(w.get("local"))
                code, got = get(cab_port, "/api/tfc/cabinets", c="lib1", p="kept.rosedoc")
                self.assertEqual(code, 200, got)
                self.assertEqual(got.get("title"), "kept", got)
                with urllib.request.urlopen(f"http://127.0.0.1:{tfc_port}/api/health", timeout=2) as r:
                    self.assertTrue(json.loads(r.read()).get("ok"))  # woke the sibling fileCAB
                code, w2 = get(cab_port, "/api/where", path=str(loose_doc))
                self.assertEqual((code, w2["c"]), (200, "local"), w2)
            finally:
                proc.terminate()
                proc.wait(10)
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{tfc_port}/api/health", timeout=2).read()
                    subprocess.run(["pkill", "-f", str(tfc / "server.py")], check=False)
                except OSError:
                    pass
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
