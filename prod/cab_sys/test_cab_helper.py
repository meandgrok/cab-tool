"""WORDHELPER 20261112 / WORDHELPER2: the side cabinet's word helper (helper.py, /api/helper).

The structure comes from the rule-based clause parser; the model (faked here, a tiny
HTTP server on a free port) only gets the clauses the parser couldn't place. The page
is a scratch rosedoc in a temp folder and the training log is a temp file, so nothing
real is read or written.
    python test_cab_helper.py
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helper  # noqa: E402
import server as cab  # noqa: E402

CAB = {
    "ok": True, "title": "glim", "chips": True,
    "houses": [{"id": "io", "name": "IO", "place": "Librarian"}, {"id": "cu", "name": "CU", "place": "Gamemaker"},
               {"id": "ab", "name": "AB", "place": "Detective"}, {"id": "dx", "name": "DX", "place": "Developer"},
               {"id": "tps", "name": "TPS", "place": "Stamps"}],
    "io": {"fields": [{"type": "input", "label": "author", "value": "Author"},
                      {"type": "input", "label": "era", "value": ""}]},
    "ab": {"fields": []}, "dx": {"fields": []}, "tps": {"stamps": []},
    "cu": {"thoughts": [{"id": "lantern", "leaf": "lantern", "at": 1}],
           "threads": [{"from": "glim", "rel": "sounds like", "to": "glimmer", "at": 1}], "fields": []},
    "notes": [],
}

GUESSES = {"guesses": [{"i": 0, "type": "note", "title": "forest kids whisper it at night"}]}


def triples(msg, title="glim"):
    return [(c["from"], c["rel"], c["to"]) for c in helper.parse_message(msg, title) if c["kind"] == "thread"]


def kinds(msg, title="glim"):
    return [c["kind"] for c in helper.parse_message(msg, title)]


class FakeOllama(BaseHTTPRequestHandler):
    answer: dict = GUESSES
    seen: list = []
    raw: str | None = None

    def log_message(self, *a):
        pass

    def _j(self, code, doc):
        raw = json.dumps(doc).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/api/version":
            return self._j(200, {"version": "fake"})
        if self.path == "/api/tags":
            return self._j(200, {"models": [{"name": m} for m in helper.MODELS.values()]})
        return self._j(404, {"error": "no"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        FakeOllama.seen.append(json.loads(self.rfile.read(n)))
        content = FakeOllama.raw if FakeOllama.raw is not None else json.dumps(FakeOllama.answer)
        return self._j(200, {"message": {"role": "assistant", "content": content}})


def post(port, path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def get(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=20) as r:
        return r.status, json.loads(r.read())


class ParserReadsHerPhrasing(unittest.TestCase):
    def test_misery_is_sounds_like_oasis(self):
        # her report: the old helper filed  misery > is > sounds like oasis
        self.assertEqual(triples("misery is sounds like oasis"), [("misery", "sounds like", "oasis")])
        self.assertEqual(kinds("misery is sounds like oasis"), ["thread"])

    def test_relation_never_lands_in_the_object_slot(self):
        for msg in ("misery is sounds like oasis", "misery sounds like oasis connected to desert",
                    "misery is kinda sounds like oasis and its connected to the desert"):
            for frm, rel, to in triples(msg):
                self.assertIsNone(helper.find_relation(to), (msg, to))
                self.assertNotIn(to.split()[0].lower(), ("is", "sounds", "connected", "like"), msg)
        self.assertEqual(triples("misery sounds like oasis connected to desert"),
                         [("misery", "sounds like", "oasis"), ("misery", "connected to", "desert")])

    def test_relation_variants(self):
        self.assertEqual(triples("glim sounds kinda like glimmer"), [("glim", "sounds like", "glimmer")])
        self.assertEqual(triples("glim rhymes with brim"), [("glim", "rhymes with", "brim")])
        self.assertEqual(triples("glim links to lantern"), [("glim", "connected to", "lantern")])
        self.assertEqual(triples("glim is related to the moon"), [("glim", "connected to", "moon")])
        self.assertEqual(triples("glim goes with fog"), [("glim", "connected to", "fog")])
        self.assertEqual(triples("glim is the opposite of gloom"), [("glim", "opposite of", "gloom")])
        means = [c for c in helper.parse_message("oasis is a pool in the desert") if c["kind"] == "field"]
        self.assertEqual((means[0]["label"], means[0]["value"]), ("oasis · means", "a pool in the desert"))
        means = [c for c in helper.parse_message("glim can mean a quick look") if c["kind"] == "field"]
        self.assertEqual(means[0]["value"], "a quick look")
        means = [c for c in helper.parse_message("glim is like a wink") if c["kind"] == "field"]
        self.assertEqual(means[0]["value"], "a wink")

    def test_bramblewick(self):
        msg = ("bramblewick sounds kinda like bramble wick, and it can mean a candle made of thorns. its connected "
               "to the hollowmere and to glim. write a note that I want to look up thorn candle folklore on the AB cabinet")
        cl = helper.parse_message(msg, "bramblewick")
        self.assertEqual([(c["from"], c["rel"], c["to"]) for c in cl if c["kind"] == "thread"],
                         [("bramblewick", "sounds like", "bramble wick"), ("bramblewick", "connected to", "hollowmere"),
                          ("bramblewick", "connected to", "glim")])
        field = [c for c in cl if c["kind"] == "field"][0]
        self.assertEqual((field["label"], field["value"]), ("bramblewick · means", "a candle made of thorns"))
        note = [c for c in cl if c["kind"] == "note"][0]
        self.assertEqual((note["title"], note["house"]), ("Look up: thorn candle folklore", "ab"))
        self.assertNotIn("unsure", [c["kind"] for c in cl])

    def test_it_refers_back_to_the_last_word(self):
        self.assertEqual(triples("misery sounds like oasis. it rhymes with history"),
                         [("misery", "sounds like", "oasis"), ("misery", "rhymes with", "history")])
        self.assertEqual(triples("glim. it sounds like glimmer", "page"), [("glim", "sounds like", "glimmer")])
        self.assertEqual(triples("its connected to lantern", "glim"), [("glim", "connected to", "lantern")])  # page word
        self.assertEqual(triples("oasis sounds like basis, and misery sounds like history, it goes with sorrow"),
                         [("oasis", "sounds like", "basis"), ("misery", "sounds like", "history"),
                          ("misery", "connected to", "sorrow")])

    def test_mixed_notes_and_threads(self):
        msg = ("hollowmere is the opposite of glim, it goes with the ferryman. remind me to draw the lake. "
               "note to self: look up who first drew the ferryman. put it on the detective cabinet")
        cl = helper.parse_message(msg, "hollowmere")
        self.assertEqual([(c["from"], c["rel"], c["to"]) for c in cl if c["kind"] == "thread"],
                         [("hollowmere", "opposite of", "glim"), ("hollowmere", "connected to", "ferryman")])
        notes = [(c["title"], c["house"]) for c in cl if c["kind"] == "note"]
        self.assertEqual(notes, [("Remind me: draw the lake", ""), ("Look up: who first drew the ferryman", "ab")])

    def test_a_note_is_never_split_into_threads(self):
        cl = helper.parse_message("write a note to look up lantern myths and moon songs, on the AB cabinet", "glim")
        self.assertEqual([c["kind"] for c in cl], ["note"])
        self.assertEqual(cl[0]["title"], "Look up: lantern myths and moon songs")

    def test_unclear_clause_is_unsure_not_guessed(self):
        self.assertEqual(kinds("the forest kids whisper it at night"), ["unsure"])
        self.assertEqual(kinds("hollowmere rhymes with ferryman? no. ok"), ["thread"])  # filler is dropped

    def test_ab_cabinet_resolves_to_detective(self):
        houses = helper.houses_of(CAB)
        self.assertEqual(helper.resolve_cabinet("AB", houses), ["ab"])
        self.assertEqual(helper.resolve_cabinet("the AB cabinet", houses), ["ab"])
        self.assertEqual(helper.resolve_cabinet("detective", houses), ["ab"])


class PlanIsAddOnly(unittest.TestCase):
    def plan(self, msg, cab_doc=CAB, house="io", guesses=None):
        labels = [f["label"] for h in ("io", "cu", "ab", "dx") for f in cab_doc.get(h, {}).get("fields", [])]
        cl = helper.parse_message(msg, cab_doc["title"], helper.houses_of(cab_doc), labels)
        return helper.plan_ops(cl, msg, cab_doc, house, cab_doc["title"], guesses)

    def test_plan_from_her_sentence(self):
        p = self.plan("glim sounds like glimmer or gleam, it can mean a quick look, it's connected to lantern. "
                      "write a note that I want to look up lantern myths on the AB cabinet")
        ops = [(o["op"], o["house"]) for o in p["ops"]]
        self.assertIn(("note", "ab"), ops)
        threads = [(o["from"], o["rel"], o["to"]) for o in p["ops"] if o["op"] == "thread"]
        self.assertEqual(threads, [("glim", "sounds like", "gleam"), ("glim", "connected to", "lantern")])
        self.assertTrue(any("glimmer" in s for s in p["skipped"]))      # already on the page
        self.assertEqual([o["value"] for o in p["ops"] if o.get("label") == "glim · means"], ["a quick look"])
        self.assertFalse(any(o["op"] in ("remove", "delete") for o in p["ops"]))
        self.assertEqual(p["ask"], "")

    def test_note_without_a_cabinet_asks_and_is_not_guessed(self):
        p = self.plan("remind me to draw the lake")
        note = [o for o in p["ops"] if o["op"] == "note"][0]
        self.assertEqual(note["house"], "")
        self.assertIn("Which cabinet", p["ask"])

    def test_unknown_or_ambiguous_cabinet_asks(self):
        p = self.plan("look up x on the ZQ cabinet")
        self.assertIn("ZQ", p["ask"])
        self.assertEqual([o["house"] for o in p["ops"] if o["op"] == "note"], [""])
        two = dict(CAB, houses=CAB["houses"] + [{"id": "ab2", "name": "AB", "place": "Archive"}])
        p = self.plan("look up lantern myths on the AB cabinet", two)
        self.assertIn("could be", p["ask"])
        self.assertEqual([o["house"] for o in p["ops"] if o["op"] == "note"], [""])

    def test_filled_field_is_kept_unless_she_asks(self):
        p = self.plan("the author is Someone Else, era is 1920s")
        ops = {o["label"]: o for o in p["ops"] if "label" in o}
        self.assertNotIn("author", ops)                       # never overwrites without being asked
        self.assertEqual(ops["era"]["op"], "fill")            # empty field gets filled
        p2 = self.plan("change it so the author is Someone Else")
        ops2 = {o["label"]: o for o in p2["ops"] if "label" in o}
        self.assertEqual(ops2["author"]["op"], "replace")
        self.assertEqual(ops2["author"]["old"], "Author")     # preview shows what it replaces
        p3 = self.plan("change the author to Someone Else")
        self.assertEqual([o["op"] for o in p3["ops"] if o.get("label") == "author"], ["replace"])

    def test_meanings_append_to_an_existing_means_field(self):
        c = json.loads(json.dumps(CAB))
        c["cu"]["fields"] = [{"type": "textbox", "label": "glim · means", "value": "a faint light"}]
        p = self.plan("glim can mean a faint light. it means a quick look", c, "cu")
        op = [o for o in p["ops"] if o.get("label") == "glim · means"][0]
        self.assertEqual(op["op"], "append")
        self.assertEqual(op["value"], "a quick look")  # "a faint light" is already there

    def test_unsure_rows_carry_only_validated_guesses(self):
        msg = "the forest kids whisper it at night"
        cl = helper.parse_message(msg, "glim")
        good = helper.check_guess({"type": "note", "title": "forest kids whisper it"}, msg)
        bad = helper.check_guess({"type": "thread", "from": "glim", "rel": "is", "to": "sounds like oasis"}, msg)
        made_up = helper.check_guess({"type": "field", "label": "origin", "value": "an old sea shanty"}, msg)
        self.assertIsNotNone(good)
        self.assertIsNone(bad)
        self.assertIsNone(made_up)
        p = helper.plan_ops(cl, msg, CAB, "io", "glim", {0: good})
        self.assertEqual([o["op"] for o in p["ops"]], ["unsure"])   # still hers to pick
        self.assertEqual(p["ops"][0]["guess"]["type"], "note")

    def test_glossary_starter_has_no_bom(self):
        tmp = Path(tempfile.mkdtemp(prefix="cab_helper_scratch_"))
        old = helper.GLOSSARY
        try:
            helper.GLOSSARY = tmp / "common-language.md"
            helper.ensure_glossary()
            raw = helper.GLOSSARY.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            for w in ("rosedoc", "chip", "cabinet", "drawer", "host", "ark builder", "loom", "IOX", "mindset", "deck"):
                self.assertIn(w, raw.decode("utf-8"))
        finally:
            helper.GLOSSARY = old
            shutil.rmtree(tmp, ignore_errors=True)

    def test_model_pick_is_limited_to_the_two_offered(self):
        self.assertEqual(helper.pick_model("fast"), helper.MODELS["fast"])
        self.assertEqual(helper.pick_model("accurate"), helper.MODELS["accurate"])
        self.assertEqual(helper.pick_model("some-other:70b"), helper.MODEL)


class HelperEndpoint(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cab_helper_scratch_"))
        self.doc = self.tmp / "lib" / "glim.rosedoc"
        self.doc.mkdir(parents=True)
        (self.doc / "rosedoc.yaml").write_text("title: glim\n", encoding="utf-8")
        (self.doc / "file.md").write_text("# glim\nA word I keep hearing in the forest.\n", encoding="utf-8")
        conn = self.tmp / "connectors.yaml"
        conn.write_text(f"connectors:\n- id: scratch\n  name: Scratch\n  path: {json.dumps(str(self.tmp / 'lib'))}\n", encoding="utf-8")
        self.before = {p: p.read_bytes() for p in self.doc.rglob("*") if p.is_file()}
        self.fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        threading.Thread(target=self.fake.serve_forever, daemon=True).start()
        FakeOllama.seen = []
        FakeOllama.raw = None
        self.saved = (cab.CONNECTORS, helper.OLLAMA_URL, helper.OLLAMA_AUTOSTART, helper.GLOSSARY, helper.TRAIN_LOG,
                      dict(helper._WOKE))
        cab.CONNECTORS = conn
        helper.OLLAMA_URL = f"http://127.0.0.1:{self.fake.server_address[1]}"
        helper.OLLAMA_AUTOSTART = False
        helper.GLOSSARY = self.tmp / "common-language.md"
        helper.TRAIN_LOG = self.tmp / "training" / "cab-helper.jsonl"
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), cab.Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown(); self.httpd.server_close()
        self.fake.shutdown(); self.fake.server_close()
        cab.CONNECTORS, helper.OLLAMA_URL, helper.OLLAMA_AUTOSTART, helper.GLOSSARY, helper.TRAIN_LOG, woke = self.saved
        helper._WOKE.clear(); helper._WOKE.update(woke)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def body(self, msg="look up lantern myths on the AB cabinet", model="fast"):
        return {"message": msg, "path": str(self.doc / "file.md"), "house": "io", "cabinet": CAB, "model": model}

    def test_parsed_message_needs_no_model_and_never_writes(self):
        code, doc = post(self.port, "/api/helper", self.body("misery is sounds like oasis. look up lantern myths on the AB cabinet"))
        self.assertEqual(code, 200, doc)
        self.assertFalse(doc["asked_model"])
        self.assertEqual(FakeOllama.seen, [])
        self.assertIn(("thread", "misery", "sounds like", "oasis"),
                      [(o["op"], o.get("from"), o.get("rel"), o.get("to")) for o in doc["ops"]])
        self.assertIn(("note", "ab"), [(o["op"], o["house"]) for o in doc["ops"]])
        after = {p: p.read_bytes() for p in self.doc.rglob("*") if p.is_file()}
        self.assertEqual(after, self.before)                        # proposal only; nothing saved

    def test_only_unsure_clauses_go_to_the_model(self):
        code, doc = post(self.port, "/api/helper", self.body("glim sounds like glow. the forest kids whisper it at night", "accurate"))
        self.assertEqual(code, 200, doc)
        self.assertTrue(doc["asked_model"])
        sent = FakeOllama.seen[-1]
        self.assertEqual(sent["model"], helper.MODELS["accurate"])
        self.assertEqual(sent["format"]["type"], "object")         # structured JSON
        self.assertEqual(sent["messages"][1]["content"], "0. the forest kids whisper it at night")
        system = sent["messages"][0]["content"]
        self.assertIn("A word I keep hearing in the forest.", system)  # the page text
        self.assertIn("narrative holder of thoughts", system)       # the glossary
        unsure = [o for o in doc["ops"] if o["op"] == "unsure"]
        self.assertEqual(len(unsure), 1)
        self.assertEqual(unsure[0]["guess"]["type"], "note")
        self.assertIn(("thread", "glow"), [(o["op"], o.get("to")) for o in doc["ops"]])

    def test_status_reports_up_and_models(self):
        code, doc = get(self.port, "/api/helper/status")
        self.assertEqual(code, 200)
        self.assertTrue(doc["up"])
        self.assertTrue(doc["have_model"])
        self.assertEqual(set(doc["models"]), {"accurate", "fast"})

    def test_unreadable_answer_leaves_rows_unsure(self):
        FakeOllama.raw = "sorry, no json today"
        code, doc = post(self.port, "/api/helper", self.body("the forest kids whisper it at night"))
        self.assertEqual(code, 200)
        self.assertIn("not readable", doc["warn"])
        self.assertEqual([o["op"] for o in doc["ops"]], ["unsure"])

    def test_down_ollama_says_so_plainly_and_rules_still_work(self):
        self.fake.shutdown(); self.fake.server_close()
        code, doc = post(self.port, "/api/helper", self.body("glim sounds like glow. the forest kids whisper it at night"))
        self.assertEqual(code, 200)
        self.assertTrue(doc["down"])
        self.assertIn("Ollama isn't running", doc["warn"])
        self.assertIn(("thread", "glow"), [(o["op"], o.get("to")) for o in doc["ops"]])
        self.assertEqual(helper._WOKE["spawns"], 0)                 # autostart off: never spawns
        code, st = get(self.port, "/api/helper/status")
        self.assertFalse(st["up"])
        self.assertIn("Ollama isn't running", st["message"])

    def test_empty_message_is_refused(self):
        code, doc = post(self.port, "/api/helper", self.body("   "))
        self.assertEqual(code, 400)

    def test_never_talks_to_a_remote_ollama(self):
        helper.OLLAMA_URL = "http://192.0.2.1:11434"
        helper.OLLAMA_AUTOSTART = True
        self.assertFalse(helper.ollama_up())
        self.assertFalse(helper.wake_ollama())
        self.assertEqual(helper._WOKE["spawns"], 0)

    def test_helper_js_is_served(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/helper.js", timeout=5) as r:
            self.assertIn(b"CabHelper", r.read())

    def test_training_log_appends_one_line_ids_only_no_bom(self):
        row = {"message": "misery is sounds like oasis", "clauses": [{"kind": "thread", "from": "misery",
               "rel": "sounds like", "to": "oasis", "text": "misery is sounds like oasis"}],
               "edits": [{"op": "thread", "house": "cu", "from": "misery", "rel": "sounds like", "to": "oasis"}],
               "applied": True, "model": "rules only", "c": "scratch", "p": "glim.rosedoc", "house": "io",
               "page_text": "SHOULD NOT BE KEPT"}
        self.assertEqual(post(self.port, "/api/helper/log", row)[0], 200)
        self.assertEqual(post(self.port, "/api/helper/log", dict(row, applied=False, edits=[]))[0], 200)
        raw = helper.TRAIN_LOG.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        lines = [json.loads(x) for x in raw.decode("utf-8").splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["applied_edits"][0]["to"], "oasis")
        self.assertEqual((lines[0]["connector"], lines[0]["page"]), ("scratch", "glim.rosedoc"))
        self.assertFalse(lines[1]["applied"])
        self.assertNotIn("SHOULD NOT BE KEPT", raw.decode("utf-8"))
        self.assertNotIn("forest", raw.decode("utf-8"))             # no page text


if __name__ == "__main__":
    unittest.main(verbosity=2)
