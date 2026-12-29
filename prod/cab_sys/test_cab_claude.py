"""ASKCLAUDE 20261128: the Ask Claude provider (claude_client.py, helper.handle_chat, POST /api/helper/chat).

Anthropic is faked (a tiny HTTP server on a free loopback port) and the key is a made-up string
in a temp file, so nothing is spent and no real key is touched. The page is a scratch rosedoc in a
temp folder. What these pin down: the whole page and cabinet reach the prompt, the chat writes nothing
by itself, proposals are validated against real cabinet shapes, Apply backs up and refuses stale
previews and only adds, the key never comes back out (status, errors, ledger), and only loopback pages may call it.
    python test_cab_claude.py
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import claude_client as cc  # noqa: E402
import grok_client as gx  # noqa: E402
import helper  # noqa: E402
import server as cab  # noqa: E402

FAKE_KEY = "sk-" + "ant-api03-" + "FAKE" * 7 + "-test0123456789"  # built at runtime so no key-shaped literal sits in git
ENV_KEY = "sk-" + "ant-api03-" + "ENV" * 8 + "-abcdef"
LORDS = ("Elion is Lord of Return (Ocean)\nTitan Sam is Lord of Investments (Coast)\n"
         "Joe-Jason is Lord of Glamour (Island)\nZed is Lord of Premonitions (Well)\n")
PAGE = "# lords\n" + LORDS + ("The tide keeps its own calendar. " * 80) + "\nLAST-LINE-OF-THE-PAGE\n"  # well past 1500 chars
CAB = {"ok": True, "title": "lords", "chips": True,
       "houses": [{"id": "io", "name": "IO", "place": "Librarian"}, {"id": "cu", "name": "CU", "place": "Gamemaker"},
                  {"id": "ab", "name": "AB", "place": "Detective"}, {"id": "dx", "name": "DX", "place": "Developer"},
                  {"id": "tps", "name": "TPS", "place": "Stamps"}],
       "io": {"fields": [{"type": "input", "label": "author", "value": "Author"}]},
       "ab": {"fields": []}, "dx": {"fields": []}, "tps": {"stamps": []},
       "cu": {"thoughts": [{"id": "ocean", "leaf": "ocean", "at": 1}],
              "threads": [{"from": "Elion", "rel": "lord of", "to": "Return", "at": 1}], "fields": []},
       "notes": [{"house": "ab", "title": "check the coast names"}]}


class FakeAnthropic(BaseHTTPRequestHandler):
    seen: list = []
    mode = "ok"
    proposal: dict = {}

    def log_message(self, *a):
        pass

    def _j(self, code, doc):
        raw = json.dumps(doc).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        FakeAnthropic.seen.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()},
                                   "body": json.loads(self.rfile.read(n))})
        m = FakeAnthropic.mode
        if m == "401":
            return self._j(401, {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}})
        if m == "echo":
            k = self.headers.get("x-api-key")
            return self._j(400, {"type": "error", "error": {"type": "invalid_request_error", "message": f"bad key {k} here"}})
        if m == "429":
            return self._j(429, {"type": "error", "error": {"type": "rate_limit_error", "message": "slow"}})
        if m == "credit":
            return self._j(400, {"type": "error", "error": {"type": "invalid_request_error",
                                                            "message": "Your credit balance is too low to access the Anthropic API."}})
        content = [{"type": "thinking", "thinking": "hmm"}, {"type": "text", "text": "I see four lords, each tied to a place."}]
        stop = "end_turn"
        if m in ("propose", "propose_cut"):
            content = [{"type": "text", "text": "Here is what I'd file."},
                       {"type": "tool_use", "id": "toolu_1", "name": "propose_filing", "input": FakeAnthropic.proposal}]
            stop = "tool_use" if m == "propose" else "max_tokens"
        if m == "cut":
            stop = "max_tokens"
        return self._j(200, {"id": "msg_x", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
                             "content": content, "stop_reason": stop,
                             "usage": {"input_tokens": 3000, "output_tokens": 500, "cache_creation_input_tokens": 0,
                                       "cache_read_input_tokens": 0}})


def post(port, path, body, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def get(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=20) as r:
        return r.status, json.loads(r.read())


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cab_claude_scratch_"))
        self.doc = self.tmp / "lib" / "lords.rosedoc"
        self.doc.mkdir(parents=True)
        (self.doc / "rosedoc.yaml").write_text("title: lords\n", encoding="utf-8")
        (self.doc / "file.md").write_text(PAGE, encoding="utf-8")
        conn = self.tmp / "connectors.yaml"
        conn.write_text(f"connectors:\n- id: scratch\n  name: Scratch\n  path: {json.dumps(str(self.tmp / 'lib'))}\n", encoding="utf-8")
        self.before = {p: p.read_bytes() for p in self.doc.rglob("*") if p.is_file()}
        self.fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeAnthropic)
        threading.Thread(target=self.fake.serve_forever, daemon=True).start()
        FakeAnthropic.seen, FakeAnthropic.mode = [], "ok"
        self.keyfile = self.tmp / "cfg" / "anthropic.key"
        self.keyfile.parent.mkdir()
        self.keyfile.write_bytes(b"\xef\xbb\xbf" + FAKE_KEY.encode() + b"\r\n")  # a BOM + CRLF key file still reads
        self.saved = (cab.CONNECTORS, helper.GLOSSARY, helper.TRAIN_LOG, cc.KEY_FILE, cc.API_URL, cc.USAGE_LOG, cc.MONTH_CAP_USD,
                      os.environ.pop("ANTHROPIC_API_KEY", None))
        self.saved_xai = (gx.KEY_FILE, gx.API_URL, gx.USAGE_LOG, gx.MONTH_CAP_USD, os.environ.pop("XAI_API_KEY", None))
        gx.KEY_FILE = self.tmp / "cfg" / "missing-xai.key"
        gx.USAGE_LOG = cc.USAGE_LOG
        cab.CONNECTORS = conn
        helper.GLOSSARY = self.tmp / "common-language.md"
        helper.TRAIN_LOG = self.tmp / "training" / "cab-helper.jsonl"
        cc.KEY_FILE = self.keyfile
        cc.API_URL = f"http://127.0.0.1:{self.fake.server_address[1]}"
        cc.USAGE_LOG = self.tmp / "training" / "cab-claude-usage.jsonl"
        cc.MONTH_CAP_USD = 90.0
        self.saved_notes = helper.CLAUDE_NOTES
        helper.CLAUDE_NOTES = self.tmp / "claude-instructions.md"
        # Connected cards keep their note masters where fileCAB keeps them (its own store/ when
        # there is no shared folder). Point that at this test's temp folder so filing a note
        # never writes into a real fileCAB checkout beside this repo.
        self.saved_tfc_dir = cab.TFC_DIR
        fake_tfc = self.tmp / "filecab" / "prod" / "tfc_sys"
        fake_tfc.mkdir(parents=True)
        (fake_tfc / "server.py").write_text("# scratch fileCAB marker\n", encoding="utf-8")
        cab.TFC_DIR = fake_tfc
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), cab.Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown(); self.httpd.server_close()
        self.fake.shutdown(); self.fake.server_close()
        (cab.CONNECTORS, helper.GLOSSARY, helper.TRAIN_LOG, cc.KEY_FILE, cc.API_URL, cc.USAGE_LOG, cc.MONTH_CAP_USD, env) = self.saved
        (gx.KEY_FILE, gx.API_URL, gx.USAGE_LOG, gx.MONTH_CAP_USD, xenv) = self.saved_xai
        helper.CLAUDE_NOTES = self.saved_notes
        cab.TFC_DIR = self.saved_tfc_dir
        if env is not None:
            os.environ["ANTHROPIC_API_KEY"] = env
        if xenv is not None:
            os.environ["XAI_API_KEY"] = xenv
        shutil.rmtree(self.tmp, ignore_errors=True)

    def body(self, text="what do you see here?", **kw):
        return dict({"messages": [{"role": "user", "content": text}], "path": str(self.doc / "file.md"),
                     "name": "lords.rosedoc", "cabinet": CAB, "model": "balanced"}, **kw)


class AskClaude(Base):
    # ----- what Claude is sent -----

    def test_whole_page_cabinet_and_glossary_reach_the_prompt(self):
        code, doc = post(self.port, "/api/helper/chat", self.body("Elion is Lord of Return (Ocean). what connects these?"))
        self.assertEqual(code, 200, doc)
        self.assertEqual(doc["reply"], "I see four lords, each tied to a place.")   # thinking blocks are not shown
        sent = FakeAnthropic.seen[-1]
        self.assertEqual(sent["path"], "/v1/messages")
        b = sent["body"]
        self.assertEqual(b["model"], "claude-sonnet-5-5")
        for banned in ("temperature", "top_p", "top_k"):
            self.assertNotIn(banned, b)                             # Sonnet 5.5 rejects these
        self.assertEqual([t["name"] for t in b["tools"]], ["propose_filing"])  # the one tool, and it only proposes
        self.assertEqual(b["tool_choice"], {"type": "auto"})
        ctx = b["system"][1]["text"]
        self.assertIn("LAST-LINE-OF-THE-PAGE", ctx)                 # the page is far past the old 1500-char cut
        self.assertIn("Joe-Jason is Lord of Glamour (Island)", ctx)
        self.assertIn("thread Elion * lord of > Return", ctx)       # the cabinet digest
        self.assertIn("note check the coast names", ctx)
        self.assertIn("narrative holder of thoughts", ctx)          # the glossary, whole
        self.assertEqual(b["system"][1]["cache_control"], {"type": "ephemeral"})
        self.assertIn("presses Apply herself", b["system"][0]["text"])
        self.assertIn("Keep each kind of material", b["system"][0]["text"])               # her instructions file (starter draft)
        self.assertEqual(b["messages"], [{"role": "user", "content": "Elion is Lord of Return (Ocean). what connects these?"}])

    def test_multi_turn_history_is_sent_in_order_and_tidied(self):
        msgs = [{"role": "assistant", "content": "stray opener"}, {"role": "user", "content": "one"},
                {"role": "user", "content": "two"}, {"role": "assistant", "content": "ok"}, {"role": "user", "content": "three"}]
        code, doc = post(self.port, "/api/helper/chat", self.body(messages=msgs))
        self.assertEqual(code, 200, doc)
        sent = FakeAnthropic.seen[-1]["body"]["messages"]
        self.assertEqual([m["role"] for m in sent], ["user", "assistant", "user"])  # leading assistant dropped, user turns merged
        self.assertEqual(sent[0]["content"], "one\n\ntwo")

    def test_must_end_on_a_user_message(self):
        code, doc = post(self.port, "/api/helper/chat", self.body(messages=[{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]))
        self.assertEqual(code, 400)
        self.assertEqual(FakeAnthropic.seen, [])
        self.assertEqual(post(self.port, "/api/helper/chat", self.body("   "))[0], 400)

    def test_default_models_and_picks(self):
        post(self.port, "/api/helper/chat", self.body(model="quick"))
        self.assertEqual(FakeAnthropic.seen[-1]["body"]["model"], "claude-haiku-5-5")
        post(self.port, "/api/helper/chat", self.body(model="some-other-model"))
        self.assertEqual(FakeAnthropic.seen[-1]["body"]["model"], "claude-sonnet-5-5")   # unknown pick -> default

    # ----- it writes nothing -----

    def test_chat_writes_nothing_to_the_rosedoc_or_the_training_log(self):
        post(self.port, "/api/helper/chat", self.body())
        after = {p: p.read_bytes() for p in self.doc.rglob("*") if p.is_file()}
        self.assertEqual(after, self.before)
        self.assertFalse(helper.TRAIN_LOG.exists())

    def test_ollama_path_is_untouched_by_chat(self):
        self.assertTrue(callable(helper.handle) and callable(helper.parse_message))
        code, doc = post(self.port, "/api/helper", {"message": "glim sounds like glimmer", "path": str(self.doc / "file.md"),
                                                    "house": "io", "cabinet": CAB, "model": "fast"})
        self.assertEqual(code, 200)
        self.assertEqual(FakeAnthropic.seen, [])                    # the Ollama route never calls Anthropic

    # ----- the key -----

    def test_key_goes_out_as_a_header_only_and_is_never_returned(self):
        code, doc = post(self.port, "/api/helper/chat", self.body())
        self.assertEqual(FakeAnthropic.seen[-1]["headers"]["x-api-key"], FAKE_KEY)   # BOM/CRLF stripped
        self.assertEqual(FakeAnthropic.seen[-1]["headers"]["anthropic-version"], "2023-06-01")
        self.assertNotIn(FAKE_KEY, json.dumps(doc))
        code, st = get(self.port, "/api/helper/status")
        self.assertTrue(st["claude"]["has_key"])
        self.assertEqual(st["claude"]["source"], "file")
        self.assertNotIn(FAKE_KEY, json.dumps(st))
        self.assertNotIn("FAKEFAKE", json.dumps(st))
        self.assertNotIn(FAKE_KEY, (self.tmp / "training" / "cab-claude-usage.jsonl").read_text(encoding="utf-8"))

    def test_env_key_wins_over_the_file(self):
        os.environ["ANTHROPIC_API_KEY"] = ENV_KEY
        try:
            post(self.port, "/api/helper/chat", self.body())
            self.assertEqual(FakeAnthropic.seen[-1]["headers"]["x-api-key"], ENV_KEY)
            self.assertEqual(get(self.port, "/api/helper/status")[1]["claude"]["source"], "env")
        finally:
            os.environ.pop("ANTHROPIC_API_KEY", None)

    def test_no_key_says_where_to_put_it_and_calls_nothing(self):
        self.keyfile.unlink()
        code, doc = post(self.port, "/api/helper/chat", self.body())
        self.assertEqual((code, doc["ok"], doc["code"]), (200, False, "no_key"))
        self.assertIn(str(self.keyfile), doc["error"])
        self.assertEqual(FakeAnthropic.seen, [])
        self.assertFalse(get(self.port, "/api/helper/status")[1]["claude"]["has_key"])

    def test_malformed_key_counts_as_missing(self):
        self.keyfile.write_text("sk-ant-bad key with spaces\n", encoding="utf-8")
        self.assertEqual(cc.read_key(), ("", ""))

    def test_errors_never_echo_the_key(self):
        FakeAnthropic.mode = "401"
        code, doc = post(self.port, "/api/helper/chat", self.body())
        self.assertEqual((code, doc["code"]), (502, "auth"))
        self.assertIn("401", doc["error"])
        FakeAnthropic.mode = "echo"                                  # the server itself repeats the key back
        code, doc = post(self.port, "/api/helper/chat", self.body())
        self.assertNotIn(FAKE_KEY, json.dumps(doc))
        self.assertNotIn("FAKEFAKE", json.dumps(doc))
        self.assertIn("[key]", doc["error"])

    def test_other_errors_are_plain(self):
        FakeAnthropic.mode = "429"
        self.assertEqual(post(self.port, "/api/helper/chat", self.body())[1]["code"], "rate")
        FakeAnthropic.mode = "credit"
        doc = post(self.port, "/api/helper/chat", self.body())[1]
        self.assertIn("credit balance is too low", doc["error"])

    def test_only_https_anthropic_or_loopback(self):
        cc.API_URL = "https://example.com"
        code, doc = post(self.port, "/api/helper/chat", self.body())
        self.assertEqual(doc["code"], "bad_url")
        self.assertEqual(FakeAnthropic.seen, [])

    # ----- cost -----

    def test_cost_and_ledger_hold_numbers_not_text(self):
        code, doc = post(self.port, "/api/helper/chat", self.body("secret words about the tide"))
        self.assertAlmostEqual(doc["usd"], (3000 * 2 + 500 * 10) / 1e6, places=6)    # Sonnet 5.5: $2 in / $10 out per MTok
        self.assertEqual(doc["usage"]["output_tokens"], 500)
        raw = (self.tmp / "training" / "cab-claude-usage.jsonl").read_text(encoding="utf-8")
        row = json.loads(raw.splitlines()[0])
        self.assertEqual((row["in"], row["out"], row["model"]), (3000, 500, "claude-sonnet-5-5"))
        self.assertNotIn("secret", raw)
        self.assertNotIn("Lord of", raw)
        self.assertAlmostEqual(cc.month_usd(), doc["usd"], places=5)
        self.assertAlmostEqual(get(self.port, "/api/helper/status")[1]["claude"]["month_usd"], doc["usd"], places=5)

    def test_cache_and_haiku_prices(self):
        u = {"input_tokens": 1000, "output_tokens": 1000, "cache_read_input_tokens": 10000, "cache_creation_input_tokens": 2000}
        self.assertAlmostEqual(cc.cost_usd("claude-sonnet-5-5", u), (1000 * 2 + 1000 * 10 + 10000 * 0.10 + 2000 * 2.5) / 1e6, places=6)
        self.assertAlmostEqual(cc.cost_usd("claude-haiku-5-5", {"input_tokens": 1000, "output_tokens": 1000}), (100 + 500) / 1e6, places=7)
        self.assertIsNone(cc.cost_usd("some-future-model", u))

    def test_month_stop_refuses_before_spending(self):
        cc.MONTH_CAP_USD = 0.01
        post(self.port, "/api/helper/chat", self.body())              # logs about $0.011
        n = len(FakeAnthropic.seen)
        code, doc = post(self.port, "/api/helper/chat", self.body())
        self.assertEqual(doc["code"], "cap")
        self.assertEqual(len(FakeAnthropic.seen), n)

    def test_cut_off_reply_says_so(self):
        FakeAnthropic.mode = "cut"
        doc = post(self.port, "/api/helper/chat", self.body())[1]
        self.assertIn("go on", doc["reply"])

    # ----- who may call it -----

    def test_other_sites_and_hosts_are_refused(self):
        code, doc = post(self.port, "/api/helper/chat", self.body(), {"Origin": "https://evil.example"})
        self.assertEqual(code, 403)
        code, doc = post(self.port, "/api/helper/chat", self.body(), {"Host": "evil.example"})
        self.assertEqual(code, 403)
        self.assertEqual(FakeAnthropic.seen, [])
        code, doc = post(self.port, "/api/helper/chat", self.body(), {"Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(code, 200)

    def test_helper_js_has_the_toggle(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/helper.js", timeout=5) as r:
            js = r.read().decode("utf-8")
        self.assertIn("/api/helper/chat", js)
        self.assertIn("cab.helper.provider", js)
        self.assertIn("Grok", js)
        self.assertIn("needs a key", js)


    # ----- her instructions file -----

    def test_instructions_file_is_hers_and_read_every_call(self):
        post(self.port, "/api/helper/chat", self.body())
        f = helper.CLAUDE_NOTES
        self.assertTrue(f.is_file())                                  # starter written once, as a draft
        raw = f.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        self.assertIn(b"DRAFT", raw)
        self.assertIn(b"Keep each kind of material", raw)
        f.write_text("# mine\nThe lords are all sonas of one sea.\n", encoding="utf-8")
        post(self.port, "/api/helper/chat", self.body())
        sysblock = FakeAnthropic.seen[-1]["body"]["system"]
        self.assertIn("The lords are all sonas of one sea.", sysblock[0]["text"])
        self.assertNotIn("Keep each kind of material", sysblock[0]["text"])                # her edit replaces the draft, nothing baked in
        self.assertNotIn("cache_control", sysblock[0])                  # stable prefix; the page block carries the cache mark
        self.assertIn("cache_control", sysblock[1])


# ---------- FILING: propose_filing -> preview -> Apply ----------

import rosedoc_cabs  # noqa: E402  (server.py put the shared cabs lib on the path)


class FakeTfc(BaseHTTPRequestHandler):
    """THE FILE CABINET's /api/cabinets, backed by the real rosedoc_cabs read/write (root=None: notes stay in the doc)."""
    folder: Path = Path(".")
    puts: list = []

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
        if self.path.startswith("/api/health"):
            return self._j(200, {"ok": True})
        return self._j(200, rosedoc_cabs.read_cabinets(FakeTfc.folder, None))

    def do_PUT(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n))
        FakeTfc.puts.append(body)
        out = rosedoc_cabs.write_cabinets(FakeTfc.folder, body, None)
        return self._j(200 if out.get("ok") else (409 if out.get("stale") else 400), out)


PROPOSAL = {"summary": "Thread the other lords the same way.", "items": [
    {"kind": "thread", "house": "cu", "from": "Titan Sam", "rel": "lord of", "to": "Investments", "why": "from the page"},
    {"kind": "word", "house": "cu", "word": "Titan Sam", "why": "from the page"},
    {"kind": "thread", "house": "cu", "from": "Elion", "rel": "lord of", "to": "Return", "why": "already filed"},
    {"kind": "field", "house": "io", "label": "author", "value": "Someone Else", "why": "guess"},
    {"kind": "field", "house": "io", "label": "era", "value": "the drowned age", "why": "guess"},
    {"kind": "note", "house": "ab", "title": "who says the coast names?", "body": "my guess: a rumor", "why": "guess"},
    {"kind": "thread", "house": "io", "from": "Zed", "rel": "lord of", "to": "Premonitions", "why": "wrong house"},
    {"kind": "word", "house": "cu", "word": "x" * 81, "why": "too long"},
    {"kind": "word", "house": "cu", "word": "two\nlines", "why": "newline"},
    {"kind": "spell", "house": "cu", "why": "unknown"},
]}


class Filing(Base):
    def setUp(self):
        super().setUp()
        d = self.doc
        (d / "meta.yaml").write_text("io:\n  fields:\n  - type: input\n    label: author\n    value: Author\n"
                                     "  - type: input\n    label: era\n    value: ''\n", encoding="utf-8", newline="\n")
        (d / "cu-tags.yaml").write_text("thoughts:\n- id: Elion\n  at: 1\n  leaf: Elion\nthreads:\n- id: ''\n  at: 1\n"
                                        "  from: Elion\n  rel: lord of\n  to: Return\nnext: 2\n", encoding="utf-8", newline="\n")
        self.before = {p: p.read_bytes() for p in d.rglob("*") if p.is_file()}
        FakeTfc.folder, FakeTfc.puts = d, []
        self.tfc = ThreadingHTTPServer(("127.0.0.1", 0), FakeTfc)
        threading.Thread(target=self.tfc.serve_forever, daemon=True).start()
        self.saved_tfc = (cab.TFC_URL, cab.TFC_AUTOSTART, cab.BAK_DIR)
        cab.TFC_URL = f"http://127.0.0.1:{self.tfc.server_address[1]}"
        cab.TFC_AUTOSTART = False
        cab.BAK_DIR = self.tmp / "bak"
        FakeAnthropic.mode, FakeAnthropic.proposal = "propose", PROPOSAL

    def tearDown(self):
        self.tfc.shutdown(); self.tfc.server_close()
        cab.TFC_URL, cab.TFC_AUTOSTART, cab.BAK_DIR = self.saved_tfc
        super().tearDown()

    def propose(self):
        code, doc = post(self.port, "/api/helper/chat", self.body("file the lords please"))
        self.assertEqual(code, 200, doc)
        return doc

    def by(self, ops):
        return {(o["op"], o.get("from") or o.get("word") or o.get("label") or o.get("title")): o for o in ops}

    def test_proposal_is_checked_against_the_real_cabinet_and_writes_nothing(self):
        doc = self.propose()
        pr = doc["proposal"]
        self.assertEqual(doc["reply"], "Here is what I'd file.")
        self.assertEqual(pr["summary"], "Thread the other lords the same way.")
        ops = self.by(pr["ops"])
        self.assertEqual(ops[("thread", "Titan Sam")]["status"], "new")
        self.assertEqual(ops[("word", "Titan Sam")]["status"], "new")
        self.assertEqual(ops[("thread", "Elion")]["status"], "already")
        self.assertEqual(ops[("field", "author")]["status"], "blocked")       # would overwrite "Author"
        self.assertEqual(ops[("field", "author")]["old"], "Author")
        self.assertEqual(ops[("fill", "era")]["status"], "fill")              # an empty field: marked, not a plain add
        self.assertEqual(ops[("note", "who says the coast names?")]["house"], "ab")
        whys = " | ".join(r["why"] for r in pr["rejected"])
        for bit in ("threads live in CU", "longer than 80", "one line", "unknown kind"):
            self.assertIn(bit, whys)                                          # flagged, never trimmed or moved
        self.assertEqual(len(pr["ops"]) + len(pr["rejected"]), len(PROPOSAL["items"]))
        self.assertEqual(len(pr["sig"]), 64)
        self.assertEqual({p: p.read_bytes() for p in self.doc.rglob("*") if p.is_file()}, self.before)
        self.assertEqual(FakeTfc.puts, [])

    def test_apply_backs_up_then_adds_only_the_ticked_rows(self):
        pr = self.propose()["proposal"]
        ops = self.by(pr["ops"])
        ticked = [ops[("thread", "Titan Sam")], ops[("note", "who says the coast names?")]]
        code, doc = post(self.port, "/api/helper/file", {"path": str(self.doc / "file.md"), "sig": pr["sig"], "ops": ticked})
        self.assertEqual(code, 200, doc)
        self.assertEqual(doc["filed"], 2)
        cu = (self.doc / "cu-tags.yaml").read_bytes()
        self.assertIn(b"Titan Sam", cu)
        self.assertIn(b"from: Elion", cu)                                     # what was there stays
        self.assertNotIn(b"\r", cu)
        self.assertFalse(cu.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"word: Titan Sam", cu)                              # unticked word not filed
        self.assertNotIn(b"leaf: Titan Sam", cu)
        chips = list((self.doc / "notes").glob("*.chip"))
        self.assertEqual(len(chips), 1)
        self.assertIn("who says the coast names?", chips[0].read_text(encoding="utf-8"))
        masters = list((self.tmp / "filecab" / "store" / "blotters").glob("**/*.chip"))
        self.assertEqual(len(masters), 1)                                     # master note stays in the temp store
        self.assertEqual((self.doc / "meta.yaml").read_bytes(), self.before[self.doc / "meta.yaml"])  # no field touched
        self.assertEqual(FakeTfc.puts, [])                                    # fileCAB's older writer is never used
        self.assertEqual(list(self.doc.rglob("*.bak*")), [])
        baks = list((self.tmp / "bak").glob("lords_pre_askclaude-file_*.zip"))
        self.assertEqual(len(baks), 1)
        import zipfile
        names = zipfile.ZipFile(baks[0]).namelist()
        self.assertIn("lords.rosedoc/cu-tags.yaml", [n.replace("\\", "/") for n in names])
        with zipfile.ZipFile(baks[0]) as z:
            self.assertEqual(z.read([n for n in names if n.replace("\\", "/").endswith("cu-tags.yaml")][0]),
                             self.before[self.doc / "cu-tags.yaml"])         # the backup is the before
        self.assertEqual(doc["cabinet"]["cu"]["threads"][-1]["from"], "Titan Sam")  # fresh cabinet for the strip

    def test_apply_fills_an_empty_field_but_never_overwrites(self):
        pr = self.propose()["proposal"]
        ops = self.by(pr["ops"])
        forced = dict(ops[("field", "author")], status="new")                # a client lying about status
        code, doc = post(self.port, "/api/helper/file", {"path": str(self.doc / "file.md"), "sig": pr["sig"],
                                                         "ops": [forced, ops[("fill", "era")], ops[("thread", "Elion")]]})
        self.assertEqual(code, 200, doc)
        self.assertEqual(doc["filed"], 1)
        meta = (self.doc / "meta.yaml").read_text(encoding="utf-8")
        self.assertIn("Author", meta)
        self.assertNotIn("Someone Else", meta)
        self.assertIn("the drowned age", meta)
        self.assertEqual(len([t for t in doc["cabinet"]["cu"]["threads"] if t["from"] == "Elion"]), 1)  # no duplicate
        self.assertEqual(len(doc["skipped"]), 2)

    def test_apply_refuses_when_the_cabinet_changed_after_the_preview(self):
        pr = self.propose()["proposal"]
        (self.doc / "cu-tags.yaml").write_text("thoughts: []\nthreads: []\nnext: 1\n", encoding="utf-8", newline="\n")
        changed = (self.doc / "cu-tags.yaml").read_bytes()
        code, doc = post(self.port, "/api/helper/file", {"path": str(self.doc / "file.md"), "sig": pr["sig"],
                                                         "ops": [self.by(pr["ops"])[("thread", "Titan Sam")]]})
        self.assertEqual(code, 409)
        self.assertTrue(doc["stale"])
        self.assertIn("Ask Claude again", doc["error"])
        self.assertEqual((self.doc / "cu-tags.yaml").read_bytes(), changed)
        self.assertFalse((self.tmp / "bak").exists())                         # no backup, no write
        self.assertEqual(FakeTfc.puts, [])
        self.assertEqual(post(self.port, "/api/helper/file", {"path": str(self.doc / "file.md"), "sig": "",
                                                              "ops": [{"op": "word"}]})[0], 409)

    def test_apply_is_loopback_only_and_needs_rows(self):
        pr = self.propose()["proposal"]
        body = {"path": str(self.doc / "file.md"), "sig": pr["sig"], "ops": [self.by(pr["ops"])[("thread", "Titan Sam")]]}
        self.assertEqual(post(self.port, "/api/helper/file", body, {"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(post(self.port, "/api/helper/file", dict(body, ops=[]))[0], 400)
        self.assertEqual(FakeTfc.puts, [])

    def test_backup_dir_inside_the_rosedoc_is_refused(self):
        cab.BAK_DIR = self.doc / "bak"
        pr = self.propose()["proposal"]
        code, doc = post(self.port, "/api/helper/file", {"path": str(self.doc / "file.md"), "sig": pr["sig"],
                                                         "ops": [self.by(pr["ops"])[("thread", "Titan Sam")]]})
        self.assertEqual(code, 500)
        self.assertIn("nothing was filed", doc["error"])
        self.assertEqual(FakeTfc.puts, [])

    def test_cut_off_proposal_offers_nothing_to_apply(self):
        FakeAnthropic.mode = "propose_cut"
        pr = self.propose()["proposal"]
        self.assertEqual(pr["ops"], [])
        self.assertIn("cut off", pr["rejected"][-1]["why"])

    def test_ledger_and_cap_still_hold_with_tools(self):
        doc = self.propose()
        self.assertGreater(doc["usd"], 0)
        cc.MONTH_CAP_USD = 0.001
        code, doc = post(self.port, "/api/helper/chat", self.body("again"))
        self.assertEqual(doc["code"], "cap")


if __name__ == "__main__":
    unittest.main(verbosity=2)
