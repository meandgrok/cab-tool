"""Safe card saving through sideCAB's HTTP routes, on throwaway cards only."""
from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROM = Path(os.environ.get("SIDECAB_TEST_ROM") or HERE.parents[1])

META = """# comment to keep
io:
  fields:
  - type: input
    label: Status
    value: draft  # inline comment
  - type: textbox
    label: Summary
    value: |
      plain first
      plain second
ab:
  fields:
  - type: input
    label: Other
    value: other
    custom: extra field
tps:
  stamps:
  - id: s1
    title: Created
    at: 1700000000
    grain: day
    custom: extra stamp
  eras:
  - id: e1
    code: EV-001
    title: First event
    body: event body
    at: 1700000000
    custom: extra event
  - unrecognized event
custom_top:
  nested: [one, two]
# end comment
"""
CU = """# cu comment
next: 2
tags: ['#moon']
thoughts:
- id: stars
  leaf: stars
  at: 1700000000
  custom: extra pin
- unrecognized pin
threads: []
"""
NOTES = """---
# note comment
note_id: n-io.1111
house: io
title: First note
date: 1700000000
custom: extra note
---
First body.
=====
---
note_id: n-xx.2222
house: unknown-house
title: Hidden note
---
Keep me.
"""
MARKERS = {
    "meta.yaml": ["# comment to keep", "# inline comment", "plain first", "plain second", "extra field",
                  "title: Created", "extra stamp", "First event", "extra event", "unrecognized event",
                  "custom_top", "# end comment"],
    "cu-tags.yaml": ["# cu comment", "#moon", "extra pin", "unrecognized pin"],
    "cabinet.notes": ["# note comment", "extra note", "Hidden note", "First body."],
}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(port, proc):
    for _ in range(100):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1):
                return
        except OSError:
            if proc.poll() is not None:
                raise RuntimeError("scratch server stopped")
            time.sleep(.05)
    raise RuntimeError("scratch server did not start")


class Scratch:
    """A temp Surface with an older shared library, sideCAB and optionally a real fileCAB."""
    def __init__(self, rom=ROM, filecab=None, shared=None):
        self.tmp = Path(tempfile.mkdtemp(prefix="sidecab-safe-")).resolve()
        self.procs = []
        self.rom_src = Path(rom)
        surface = self.tmp / "surface"
        roms = surface / "roms"
        roms.mkdir(parents=True)
        self.rom = roms / "cc.cab"
        shutil.copytree(self.rom_src / "prod", self.rom / "prod", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(self.rom_src / "rom.manifest", self.rom / "rom.manifest")
        self.deck = surface / "deck"
        self.loose = surface / "local"
        self.home = self.tmp / "home"
        for d in (self.deck, self.loose, self.home):
            d.mkdir()
        self.mypi = surface / ".mypi"
        libs = self.mypi / "libs" / "cabs"
        shutil.copytree(shared or (self.rom / "prod/cab_sys/vendor/cabs"), libs,
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.connectors = self.mypi / "connectors.yaml"
        self.connectors.write_text(json.dumps({"schema": "cc.tfc.connectors.v1", "connectors": [
            {"id": "lib1", "name": "Scratch", "path": str(self.deck)}]}), encoding="utf-8")
        (surface / "mypi.yaml").write_text("root: .mypi\nconnectors: .mypi/connectors.yaml\n", encoding="utf-8")
        self.port, self.tfc_port = free_port(), free_port()
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("CAB_", "MYPI_", "TFC_", "DBX_", "ROSEWOOD_"))
                    and not any(x in k for x in ("TOKEN", "API_KEY", "PASSPHRASE"))}
        self.env.update(HOME=str(self.home), CAB_PORT=str(self.port),
                        CAB_TFC_URL=f"http://127.0.0.1:{self.tfc_port}",
                        CAB_DBX_URL="http://127.0.0.1:1", CAB_TFC_AUTOSTART="0",
                        CAB_BAK_DIR=str(self.tmp / "bak"), CAB_BACKUP_DIR=str(self.tmp / "bak"),
                        CAB_SUGGEST_FILE=str(self.tmp / "suggest.yaml"),
                        PYTHONDONTWRITEBYTECODE="1")
        self.filecab = bool(filecab)
        self.log = open(self.tmp / "servers.log", "ab")
        try:
            if filecab:
                dst = roms / "cc.tfc"
                shutil.copytree(Path(filecab) / "prod", dst / "prod", ignore=shutil.ignore_patterns("__pycache__"))
                env = dict(self.env, TFC_PORT=str(self.tfc_port), TFC_HOST="127.0.0.1")
                p = subprocess.Popen([sys.executable, "prod/tfc_sys/server.py"], cwd=dst, env=env,
                                     stdout=self.log, stderr=self.log)
                self.procs.append(p)
                wait(self.tfc_port, p)
            else:
                self.env["CAB_TFC_DIR"] = str(self.tmp / "no-filecab")
            p = subprocess.Popen([sys.executable, "prod/cab_sys/server.py"], cwd=self.rom, env=self.env,
                                 stdout=self.log, stderr=self.log)
            self.procs.append(p)
            wait(self.port, p)
        except BaseException:
            self.close()
            raise

    def close(self):
        for p in reversed(self.procs):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(5)
        self.procs = []
        if hasattr(self, "log") and not self.log.closed:
            self.log.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def card(self, connected=False, name="card", bom=True, crlf=True):
        card = (self.deck if connected else self.loose) / (name + ".rosedoc")
        if card.exists():
            shutil.rmtree(card)
        for f in list((self.mypi / "blotters").glob("**/*")) if (self.mypi / "blotters").exists() else []:
            if f.is_file():
                f.unlink()
        card.mkdir()
        (card / "rosedoc.yaml").write_text(
            'rosedoc: 1\ncrate: crate.00000000000000A1\ntitle: "Scratch card"\nkind: note\n', encoding="utf-8")
        (card / "file.md").write_text("# Scratch card\n", encoding="utf-8")
        for n, text in (("meta.yaml", META), ("cu-tags.yaml", CU), ("cabinet.notes", NOTES)):
            data = (text.replace("\n", "\r\n") if crlf else text).encode("utf-8")
            (card / n).write_bytes((b"\xef\xbb\xbf" if bom else b"") + data)
        return card

    def handle(self, card):
        if card.parent == self.deck:
            return {"c": "lib1", "p": card.name}
        return {"c": "local", "p": str(card)}

    def req(self, method, route, body=None, **q):
        url = f"http://127.0.0.1:{self.port}{route}" + ("?" + urllib.parse.urlencode(q) if q else "")
        data = None if body is None else json.dumps(body).encode("utf-8")
        r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=30) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def get(self, card, route="cabinets", **q):
        return self.req("GET", "/api/tfc/" + route, None, **{**self.handle(card), **q})

    def put(self, card, body, route="cabinets", method="PUT"):
        return self.req(method, "/api/tfc/" + route, body, **self.handle(card))

    def propose(self, card, item):
        sys.path.insert(0, str(HERE))
        import helper
        try:
            return self.req("POST", "/api/helper/file",
                            {"path": str(card), "sig": helper.doc_sig(card), "ops": [item]})
        finally:
            sys.path.remove(str(HERE))


def snapshot(card):
    return {p.relative_to(card).as_posix(): p.read_bytes()
            for p in sorted(Path(card).rglob("*")) if p.is_file()}


def action(sc, card, name):
    """Perform one user or API action. Returns (status, response)."""
    code, v = sc.get(card)
    if code != 200:
        return code, v
    if name == "open":
        return code, v
    if name == "edit field":
        v["io"]["fields"][0]["value"] = "changed"
    elif name == "add field":
        v["dx"]["fields"].append({"type": "input", "label": "Added", "value": "new"})
    elif name == "add CU field":
        v["cu"]["fields"].append({"type": "input", "label": "Added CU", "value": "new"})
    elif name == "remove field":
        v["ab"]["fields"] = []
    elif name == "add stamp":
        v["tps"]["stamps"].append({"title": "New stamp", "at": 1700000100, "grain": "day"})
    elif name == "edit stamp":
        v["tps"]["stamps"][0]["at"] = 1700000200
    elif name == "remove stamp":
        v["tps"]["stamps"] = []
    elif name == "add tag":
        v["cu"]["thoughts"].append({"id": "rose", "leaf": "rose", "at": 1700000100})
    elif name == "remove tag":
        v["cu"]["thoughts"] = []
    elif name == "add thread":
        v["cu"]["threads"].append({"id": "", "at": 1700000100, "from": "a", "rel": "is", "to": "b"})
    elif name == "add note":
        v["notes"].append({"house": "io", "title": "New note", "body": "line one\nline two"})
    elif name == "edit note":
        v["notes"][0]["body"] = "Edited body."
    elif name == "remove note":
        v["notes"] = v["notes"][1:]
    elif name == "note route add":
        return sc.put(card, {"house": "io", "title": "Routed note", "body": "routed"}, "note", "POST")
    elif name in ("note route edit", "note route delete"):
        n = v["notes"][0]
        if v.get("chips"):
            code, doc = sc.put(card, {"house": "io", "title": "Routed note", "body": "routed"}, "note", "POST")
            if code != 200:
                return code, doc
            v = sc.get(card)[1]
            n = next(x for x in v["notes"] if x.get("title") == "Routed note")
        if name == "note route delete":
            return sc.put(card, {"id": n.get("note_id") or n.get("id"), "delete": True,
                                 "base_rev": n.get("rev")}, "note", "POST")
        return sc.put(card, {"id": n.get("note_id") or n.get("id"), "body": "Routed edit.",
                             "base_rev": n.get("rev")}, "note", "POST")
    elif name in ("add event", "edit event", "remove event"):
        code, e = sc.req("GET", "/api/eras", path=str(card))
        if code != 200:
            return code, e
        rows = e["eras"]
        if name == "add event":
            rows.append({"title": "New event", "body": "new\nevent", "code": "", "perspective": ""})
        elif name == "edit event":
            rows[0]["title"] = "Changed event"
        else:
            rows = []
        return sc.req("PUT", "/api/eras", {"eras": rows, "meta_sig": e["meta_sig"]}, path=str(card))
    elif name == "helper file":
        return sc.propose(card, {"op": "word", "house": "cu", "word": "moonrise"})
    else:
        raise ValueError(name)
    return sc.put(card, v)


ACTIONS = ["open", "edit field", "add field", "add CU field", "remove field", "add stamp", "edit stamp",
           "remove stamp", "add tag", "remove tag", "add thread", "add note", "edit note", "remove note",
           "note route add", "note route edit", "note route delete", "add event", "edit event",
           "remove event", "helper file"]


def losses(card, name):
    lost = []
    for f, markers in MARKERS.items():
        data = (card / f).read_bytes()
        text = data.decode("utf-8-sig", errors="replace")
        for m in markers:
            if name in ("remove field",) and m == "extra field":
                continue
            if name == "remove stamp" and m in ("title: Created", "extra stamp"):
                continue
            if name == "remove tag" and m == "extra pin":
                continue
            if name == "remove event" and m in ("First event", "extra event"):
                continue
            if name == "edit event" and m == "First event":
                continue
            if name in ("edit note", "note route edit") and m == "First body.":
                continue
            # The comment inside a deliberately deleted note goes with that note.
            if name in ("remove note", "note route delete") and m in ("extra note", "First body.", "# note comment"):
                continue
            if m not in text:
                lost.append(f + ": " + m)
        if not data.startswith(b"\xef\xbb\xbf"):
            lost.append(f + ": BOM")
        if b"\n" in data.replace(b"\r\n", b""):
            lost.append(f + ": CRLF")
    return lost


def find_filecab():
    candidates = [os.environ.get("SIDECAB_TEST_FILECAB", ""),
                  str(HERE.parents[1].parent / "file-cabinet-tool")]
    for c in candidates:
        if c and (Path(c) / "prod/tfc_sys/server.py").is_file():
            return Path(c)
    return None


class SafeLocal(unittest.TestCase):
    connected = False

    @classmethod
    def setUpClass(cls):
        fc = find_filecab() if cls.connected else None
        if cls.connected and fc is None:
            raise unittest.SkipTest("set SIDECAB_TEST_FILECAB to a file-cabinet-tool checkout")
        cls.sc = Scratch(filecab=fc)

    @classmethod
    def tearDownClass(cls):
        cls.sc.close()

    def test_every_action_preserves_card(self):
        for name in ACTIONS:
            with self.subTest(action=name):
                card = self.sc.card(self.connected)
                before = snapshot(card)
                if self.connected and name in ("edit note", "remove note"):
                    code, doc = action(self.sc, card, name)
                    self.assertEqual(code, 400, doc)
                    self.assertFalse(doc.get("ok"), doc)
                    self.assertIn("read-only", doc.get("error", ""))
                    clean = lambda d: {k: v for k, v in d.items() if k != ".cabinet.lock"}
                    self.assertEqual(clean(snapshot(card)), clean(before))
                    continue
                if self.connected and name == "note route delete":
                    code, doc = action(self.sc, card, "note route add")
                    self.assertEqual(code, 200, doc)
                    added = list((card / "notes").glob("*.chip"))
                    self.assertEqual(len(added), 1, "the chip note to delete was not added")
                    _, v = self.sc.get(card)
                    n = next(x for x in v["notes"] if x.get("title") == "Routed note")
                    code, doc = self.sc.put(card, {"id": n.get("note_id") or n.get("id"), "delete": True,
                                                  "base_rev": n.get("rev")}, "note", "POST")
                    self.assertEqual(code, 200, doc)
                    self.assertFalse(added[0].exists(), "the delete left the added chip note in place")
                    self.assertFalse(any(x.get("title") == "Routed note" for x in doc.get("notes") or []))
                else:
                    code, doc = action(self.sc, card, name)
                self.assertEqual(code, 200, doc)
                self.assertTrue(doc.get("ok"), doc)
                if self.connected and name in ("edit note", "remove note", "note route edit", "note route delete"):
                    # Connected cards show legacy cabinet.notes as read-only; they remain untouched.
                    self.assertEqual((card / "cabinet.notes").read_bytes(), before["cabinet.notes"])
                self.assertEqual(losses(card, name), [])
                if name == "open":
                    self.assertEqual(snapshot(card), before)
                elif self.connected and name == "note route delete":
                    # Connected cards keep legacy cabinet.notes read-only, so this action first adds a
                    # chip note and then deletes it. The delete really happens (checked above),
                    # and afterwards the card is back to exactly what it was.
                    clean = lambda d: {k: v for k, v in d.items() if k != ".cabinet.lock"}
                    self.assertEqual(clean(snapshot(card)), clean(before))
                    self.assertFalse((card / "notes").exists() and any((card / "notes").glob("*.chip")))
                elif not (self.connected and name in ("edit note", "remove note")):
                    clean = lambda d: {k: v for k, v in d.items() if k != ".cabinet.lock"}
                    self.assertNotEqual(clean(snapshot(card)), clean(before), "the action changed nothing")

    def test_refusal_names_sidecab(self):
        card = self.sc.card(self.connected)
        with (card / "meta.yaml").open("ab") as f:
            f.write(b"duplicate: one\nduplicate: two\n")
        _, v = self.sc.get(card)
        v["io"]["fields"][0]["value"] = "changed"
        for code, doc in (
            self.sc.put(card, v),
            self.sc.req("PUT", "/api/eras", {"eras": [{"title": "event"}]}, path=str(card)),
        ):
            self.assertEqual(code, 400, doc)
            self.assertIn("sideCAB can't safely change", doc["error"])
            self.assertNotIn("datBOX can't safely change", doc["error"])

    def test_connected_chip_notes(self):
        if not self.connected:
            self.skipTest("connected cards use note chips")
        card = self.sc.card(True)
        code, doc = action(self.sc, card, "note route add")
        self.assertEqual(code, 200, doc)
        chips = list((card / "notes").glob("*.chip"))
        self.assertEqual(len(chips), 1)
        masters = list((self.sc.mypi / "blotters").glob("**/*.chip"))
        self.assertEqual(len(masters), 1)
        for f in chips + masters:
            t = f.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
            t = "# chip comment\nowner_extra: keep chip extra\n" + t
            f.write_bytes(b"\xef\xbb\xbf" + t.replace("\n", "\r\n").encode())
        code, v = self.sc.get(card)
        n = next(n for n in v["notes"] if n.get("title") == "Routed note")
        n["body"] = "changed chip"
        code, doc = self.sc.put(card, v)
        self.assertEqual(code, 200, doc)
        for f in list((card / "notes").glob("*.chip")) + list((self.sc.mypi / "blotters").glob("**/*.chip")):
            data = f.read_bytes()
            self.assertTrue(data.startswith(b"\xef\xbb\xbf"), f)
            self.assertIn(b"keep chip extra", data)
            self.assertIn(b"# chip comment", data)
            self.assertIn(b"changed chip", data)
            self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_refused_and_stale_saves_keep_files(self):
        for extra in ("duplicate: one\nduplicate: two\n", "anchored: &a value\n"):
            with self.subTest(extra=extra):
                card = self.sc.card(self.connected)
                with (card / "meta.yaml").open("ab") as f:
                    f.write(extra.encode())
                before = (card / "meta.yaml").read_bytes()
                code, v = self.sc.get(card)
                code, doc = self.sc.put(card, {"io": {"fields": [
                    {"type": "input", "label": "New", "value": "typed"}]}, "meta_sig": v.get("meta_sig", "")})
                self.assertEqual(code, 400, doc)
                self.assertFalse(doc.get("ok"))
                self.assertEqual((card / "meta.yaml").read_bytes(), before)
                code, doc = self.sc.req("PUT", "/api/eras", {"eras": [{"title": "event"}]}, path=str(card))
                self.assertEqual(code, 400, doc)
                self.assertEqual((card / "meta.yaml").read_bytes(), before)
        card = self.sc.card(self.connected)
        _, v = self.sc.get(card)
        meta = card / "meta.yaml"
        meta.write_bytes(meta.read_bytes() + b"# changed elsewhere\r\n")
        before = meta.read_bytes()
        v["io"]["fields"][0]["value"] = "stale edit"
        code, doc = self.sc.put(card, v)
        self.assertEqual(code, 409, doc)
        self.assertEqual(meta.read_bytes(), before)
        code, doc = self.sc.req("PUT", "/api/eras", {"eras": [], "meta_sig": v["meta_sig"]}, path=str(card))
        self.assertEqual(code, 409, doc)
        self.assertEqual(meta.read_bytes(), before)

    def test_filing_loose_page_keeps_its_bytes_format(self):
        base = self.sc.deck if self.connected else self.sc.loose
        original = b"\xef\xbb\xbf---\r\n# front comment\r\ntitle: Loose\r\nextra: kept\r\n---\r\n\r\nLine one\r\nLine two"
        page = base / "loose.md"
        page.write_bytes(original)
        code, w = self.sc.req("GET", "/api/where", path=str(page))
        self.assertEqual(code, 200, w)
        code, doc = self.sc.req("POST", "/api/tfc/convert", {}, c=w["c"], p=w["p"])
        self.assertEqual(code, 200, doc)
        dest = base / "loose.rosedoc" / "file.md"
        try:
            data = dest.read_bytes()
            if self.connected:
                self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
                self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
                self.assertIn(b"# front comment", data)
                self.assertIn(b"extra: kept", data)
                self.assertFalse(data.endswith(b"\n"))
            else:
                self.assertEqual(data, original)
        finally:
            shutil.rmtree(base / "loose.rosedoc", ignore_errors=True)

    def test_diary_shows_only_stamps_and_keeps_clasped_files(self):
        for layout in ("list", "old"):
            with self.subTest(layout=layout):
                base = self.sc.deck if self.connected else self.sc.loose
                night = base / "2026-12-27.rosedoc"
                shutil.rmtree(night, ignore_errors=True)
                (night / "clasped").mkdir(parents=True)
                secret = b'{"entry":"SCRATCH-PRIVATE-DIARY-ENTRY"}'
                (night / "clasped/payload.dry").write_bytes(secret)
                (night / "rosedoc.yaml").write_text(
                    "title: Sun Dec 27\ncrate: crate.00000000000000D1\nkind: diary\n", encoding="utf-8")
                (night / "file.md").write_text("This diary page is private.\n", encoding="utf-8")
                if layout == "list":
                    meta = ("io:\n  fields:\n  - type: input\n    label: diary.date\n    value: '2026-12-27'\n"
                            "tps:\n- title: night\n  at: '2026-12-27'\n  grain: day\n")
                else:
                    meta = ("---\n# diary comment\nio:\n  fields:\n    diary.date: '2026-12-27'\n"
                            "tps: [{title: night, at: '2026-12-27', grain: day}]\n"
                            "note_block: |\n  first line\n  second line\n")
                (night / "meta.yaml").write_bytes(b"\xef\xbb\xbf" + meta.encode())
                (night / "cu-tags.yaml").write_text("thoughts: []\n", encoding="utf-8")
                try:
                    code, v = self.sc.get(night)
                    self.assertEqual(code, 200, v)
                    self.assertNotIn("SCRATCH-PRIVATE", json.dumps(v))
                    self.assertEqual(v["io"]["fields"][0]["label"], "diary.date")
                    self.assertEqual(v["tps"]["stamps"][0]["title"], "night")
                    v["ab"]["fields"].append({"type": "input", "label": "Added", "value": "yes"})
                    code, doc = self.sc.put(night, v)
                    self.assertEqual(code, 200, doc)
                    saved = (night / "meta.yaml").read_text(encoding="utf-8-sig")
                    self.assertIn("diary.date", saved)
                    self.assertIn("2026-12-27", saved)
                    if layout == "old":
                        self.assertIn("# diary comment", saved)
                        self.assertIn("second line", saved)
                    for route in ("cabinets", "notes", "note"):
                        code, doc = self.sc.req("GET", "/api/tfc/" + route, **(
                            {"c": "lib1", "p": night.name + "/clasped/payload.dry"} if self.connected else
                            {"c": "local", "p": str(night / "clasped/payload.dry")}))
                        self.assertGreaterEqual(code, 400, doc)
                        self.assertNotIn("SCRATCH-PRIVATE", json.dumps(doc))
                    for route in ("notes",):
                        code, doc = self.sc.get(night, route)
                        self.assertNotIn("SCRATCH-PRIVATE", json.dumps(doc))
                    code, doc = self.sc.req("GET", "/api/eras", path=str(night / "clasped"))
                    self.assertNotIn("SCRATCH-PRIVATE", json.dumps(doc))
                    self.assertEqual((night / "clasped/payload.dry").read_bytes(), secret)
                finally:
                    shutil.rmtree(night, ignore_errors=True)


class SafeConnected(SafeLocal):
    connected = True

    def test_old_connected_notes_refuse_edits_and_deletes(self):
        import copy
        for kind in ("cabinet.notes", "orphan chip"):
            with self.subTest(kind=kind):
                card = self.sc.card(True)
                if kind == "orphan chip":
                    code, doc = action(self.sc, card, "note route add")
                    self.assertEqual(code, 200, doc)
                    for m in (self.sc.mypi / "blotters").glob("**/*.chip"):
                        m.unlink()
                code, doc = self.sc.put(card, {"house": "io", "title": "Editable", "body": "editable"}, "note", "POST")
                self.assertEqual(code, 200, doc)
                _, v = self.sc.get(card)
                title = "First note" if kind == "cabinet.notes" else "Routed note"
                old = next(n for n in v["notes"] if n.get("title") == title)
                self.assertTrue(old.get("old"))

                def everything():
                    base = self.sc.tmp / "surface"
                    return {k: b for k, b in snapshot(base).items()
                            if not k.startswith("roms/") and not k.endswith(".cabinet.lock")}

                before = everything()
                requests = []
                for key in ("id", "note_id"):
                    if not old.get(key):
                        continue
                    nid = old[key]
                    for route in ("note", "notes"):
                        requests.append((route, {"id": nid, "title": "route title", "body": "changed",
                                                 "house": "io", "base_rev": old.get("rev")}))
                        requests.append((route, {"id": nid, "delete": True, "base_rev": old.get("rev")}))
                    requests.append(("note", {"note_id": nid, "title": "alt title", "body": "changed", "house": "io"}))

                edited = copy.deepcopy(v)
                next(n for n in edited["notes"] if n["id"] == old["id"])["body"] = "changed list"
                requests.append(("cabinets", edited))
                flagged = copy.deepcopy(edited)
                next(n for n in flagged["notes"] if n["id"] == old["id"]).pop("old")
                flagged["io"]["fields"][0]["value"] = "must not be saved either"
                requests.append(("cabinets", flagged))
                removed = copy.deepcopy(v)
                removed["notes"] = [n for n in removed["notes"] if n["id"] != old["id"]]
                requests.append(("cabinets", removed))
                requests.append(("cabinets", {"notes": removed["notes"]}))

                for route, body in requests:
                    with self.subTest(route=route, body=body if route != "cabinets" else "cabinet"):
                        code, doc = self.sc.put(card, body, route, "PUT" if route == "cabinets" else "POST")
                        self.assertEqual(code, 400, doc)
                        self.assertFalse(doc.get("ok"), doc)
                        self.assertIn("read-only", doc.get("error", ""))
                        self.assertIn("Nothing was saved", doc.get("error", ""))
                        self.assertEqual(everything(), before)

                code, doc = self.sc.req("POST", "/api/tfc/note", {"delete": True},
                                        **self.sc.handle(card), id=old["id"])
                self.assertEqual(code, 400, doc)
                self.assertEqual(everything(), before)

                # Unchanged old notes may travel with other edits; editable notes and helper additions still work.
                _, v = self.sc.get(card)
                editable = next(n for n in v["notes"] if n.get("title") == "Editable")
                editable["body"] = "changed editable"
                code, doc = self.sc.put(card, v)
                self.assertEqual(code, 200, doc)
                code, doc = self.sc.propose(card, {"op": "note", "house": "io", "title": "Helper note", "body": "helper"})
                self.assertEqual(code, 200, doc)
                _, after = self.sc.get(card)
                self.assertIn(old, after["notes"])
                self.assertTrue(any(n.get("title") == "Helper note" for n in after["notes"]), after["notes"])


class OldSharedLibrary(unittest.TestCase):
    def test_bundled_safe_writer_wins_over_an_older_shared_library(self):
        # Build an "older" shared library by removing the marker that identifies the safe one.
        with tempfile.TemporaryDirectory(prefix="sidecab-oldlib-") as t:
            old = Path(t) / "cabs"
            shutil.copytree(ROM / "prod/cab_sys/vendor/cabs", old, ignore=shutil.ignore_patterns("__pycache__"))
            p = old / "rosedoc_cabs.py"
            text = p.read_text(encoding="utf-8")
            # An old library is identified by not importing cabinet_yaml.
            p.write_text(text.replace("\nimport cabinet_yaml\n", "\nimport cabinet_yaml as cabinet_yaml\n")
                         + "\nOLD_SHARED_MARKER = True\n", encoding="utf-8")
            (old / "cabinet_yaml.py").unlink()
            # Restore a cabinet_yaml shim is unnecessary: the server must not import this old module.
            sc = Scratch(shared=old)
            try:
                card = sc.card(False)
                code, doc = action(sc, card, "edit field")
                self.assertEqual(code, 200, doc)
                self.assertEqual(losses(card, "edit field"), [])
            finally:
                sc.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
