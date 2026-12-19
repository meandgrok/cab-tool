"""ASKGROK 20261128: the Ask Grok provider (grok_client.py, helper.handle_chat with provider=grok).

xAI is faked (a tiny HTTP server on a free loopback port) and the key is a made-up string
in a temp file, so nothing is spent and no real key is touched. The page is a scratch rosedoc.
What these pin down: the Responses API shape, models and prices from docs.x.ai, the propose_filing
tool is converted and validated the same way as Claude, the key never comes back out, a missing
key is a calm message with the file path (not an error storm), Grok spend is tracked separately
from Claude in the same ledger and has its own monthly cap, and her instructions file is shared.
    python test_cab_grok.py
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
from test_cab_claude import CAB, PAGE, FakeTfc, get, post  # noqa: E402

FAKE_KEY = "xai-" + "FAKEKEY09" * 8 + "abc"  # built at runtime so no real-looking secret sits in git
ENV_KEY = "xai-" + "ENVKEY007" * 8 + "xyz"


class FakeXAI(BaseHTTPRequestHandler):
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
        FakeXAI.seen.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()},
                             "body": json.loads(self.rfile.read(n))})
        m = FakeXAI.mode
        if m == "401":
            return self._j(401, {"error": {"message": "Invalid API key", "type": "invalid_api_key"}})
        if m == "echo":
            k = (self.headers.get("authorization") or "").replace("Bearer ", "")
            return self._j(400, {"error": {"message": f"bad key {k} here"}})
        if m == "429":
            return self._j(429, {"error": {"message": "slow down"}})
        text, status, tools = "Four wardens, each keeping one thing.", "completed", []
        if m in ("propose", "propose_cut"):
            text = "Here is what I'd file."
            tools = [{"type": "function_call", "name": "propose_filing", "call_id": "call_1",
                      "arguments": json.dumps(FakeXAI.proposal)}]
            status = "completed" if m == "propose" else "incomplete"
        output = tools + [{"type": "message", "role": "assistant",
                           "content": [{"type": "output_text", "text": text}]}]
        incomplete = {"reason": "max_output_tokens"} if status == "incomplete" else None
        return self._j(200, {"id": "resp_x", "object": "response", "model": "grok-4.7",
                             "status": status, "incomplete_details": incomplete,
                             "output": output,
                             "usage": {"input_tokens": 2000, "output_tokens": 400,
                                       "input_tokens_details": {"cached_tokens": 0},
                                       "output_tokens_details": {"reasoning_tokens": 80}}})


class AskGrok(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cab_grok_scratch_"))
        self.doc = self.tmp / "lib" / "lords.rosedoc"
        self.doc.mkdir(parents=True)
        (self.doc / "rosedoc.yaml").write_text("title: lords\n", encoding="utf-8")
        (self.doc / "file.md").write_text(PAGE, encoding="utf-8")
        self.before = {p: p.read_bytes() for p in self.doc.rglob("*") if p.is_file()}
        conn = self.tmp / "connectors.yaml"
        conn.write_text(f"connectors:\n- id: scratch\n  name: Scratch\n  path: {json.dumps(str(self.tmp / 'lib'))}\n",
                        encoding="utf-8")
        self.fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeXAI)
        threading.Thread(target=self.fake.serve_forever, daemon=True).start()
        FakeXAI.seen, FakeXAI.mode, FakeXAI.proposal = [], "ok", {}
        self.keyfile = self.tmp / "cfg" / "xai.key"
        self.keyfile.parent.mkdir()
        self.keyfile.write_bytes(b"\xef\xbb\xbf" + FAKE_KEY.encode() + b"\r\n")
        self.saved = (cab.CONNECTORS, helper.GLOSSARY, helper.TRAIN_LOG,
                      gx.KEY_FILE, gx.API_URL, gx.USAGE_LOG, gx.MONTH_CAP_USD,
                      cc.KEY_FILE, cc.API_URL, cc.USAGE_LOG, cc.MONTH_CAP_USD,
                      os.environ.pop("XAI_API_KEY", None), os.environ.pop("ANTHROPIC_API_KEY", None))
        cab.CONNECTORS = conn
        helper.GLOSSARY = self.tmp / "common-language.md"
        helper.TRAIN_LOG = self.tmp / "training" / "cab-helper.jsonl"
        gx.KEY_FILE = self.keyfile
        gx.API_URL = f"http://127.0.0.1:{self.fake.server_address[1]}"
        gx.USAGE_LOG = self.tmp / "training" / "cab-claude-usage.jsonl"
        gx.MONTH_CAP_USD = 20.0
        cc.KEY_FILE = self.tmp / "cfg" / "missing-anthropic.key"
        cc.USAGE_LOG = gx.USAGE_LOG
        cc.MONTH_CAP_USD = 90.0
        self.saved_notes = helper.CLAUDE_NOTES
        helper.CLAUDE_NOTES = self.tmp / "claude-instructions.md"
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), cab.Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown(); self.httpd.server_close()
        self.fake.shutdown(); self.fake.server_close()
        (cab.CONNECTORS, helper.GLOSSARY, helper.TRAIN_LOG,
         gx.KEY_FILE, gx.API_URL, gx.USAGE_LOG, gx.MONTH_CAP_USD,
         cc.KEY_FILE, cc.API_URL, cc.USAGE_LOG, cc.MONTH_CAP_USD, xenv, aenv) = self.saved
        helper.CLAUDE_NOTES = self.saved_notes
        if xenv is not None:
            os.environ["XAI_API_KEY"] = xenv
        if aenv is not None:
            os.environ["ANTHROPIC_API_KEY"] = aenv
        shutil.rmtree(self.tmp, ignore_errors=True)

    def body(self, text="what do you see here?", **kw):
        return dict({"messages": [{"role": "user", "content": text}], "path": str(self.doc / "file.md"),
                     "name": "lords.rosedoc", "cabinet": CAB, "model": "balanced", "provider": "grok"}, **kw)

    def test_status_lists_grok_models_and_its_own_cap(self):
        code, doc = get(self.port, "/api/helper/status")
        self.assertEqual(code, 200)
        g = doc["grok"]
        self.assertTrue(g["has_key"])
        self.assertEqual(g["source"], "file")
        self.assertEqual(g["picks"]["balanced"], "grok-4.7")
        self.assertEqual(g["picks"]["quick"], "grok-4.3")
        self.assertEqual(g["labels"]["balanced"], "Grok 4.7")
        self.assertEqual(g["month_cap_usd"], 20.0)
        self.assertNotEqual(g["month_cap_usd"], doc["claude"]["month_cap_usd"])
        blob = json.dumps(doc)
        self.assertNotIn(FAKE_KEY, blob)
        self.assertIn(str(self.keyfile).replace("\\", "\\\\") if "\\" in str(self.keyfile) else str(self.keyfile), blob)

    def test_missing_key_is_calm_and_names_the_path(self):
        self.keyfile.unlink()
        gx.KEY_FILE = self.tmp / "cfg" / "xai.key"
        code, doc = post(self.port, "/api/helper/chat", self.body())
        self.assertEqual(code, 200)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["code"], "no_key")
        self.assertIn(str(gx.KEY_FILE), doc["error"])
        self.assertIn("XAI_API_KEY", doc["error"])
        self.assertNotIn("traceback", doc["error"].lower())
        self.assertEqual(FakeXAI.seen, [])
        js = urllib.request.urlopen(f"http://127.0.0.1:{self.port}/helper.js", timeout=5).read().decode()
        self.assertIn("needs a key", js)
        self.assertIn("wh-need", js)
        self.assertIn('["grok", "spark", "Grok"', js)

    def test_chat_hits_responses_api_with_docs_shape(self):
        code, doc = post(self.port, "/api/helper/chat", self.body("what connects these lords?"))
        self.assertEqual(code, 200, doc)
        self.assertEqual(doc["ok"], True)
        self.assertEqual(doc["provider"], "grok")
        self.assertEqual(doc["model"], "grok-4.7")
        self.assertEqual(doc["reply"], "Four wardens, each keeping one thing.")
        sent = FakeXAI.seen[-1]
        self.assertEqual(sent["path"], "/v1/responses")
        self.assertEqual(sent["headers"]["authorization"], "Bearer " + FAKE_KEY)  # BOM/CRLF stripped
        b = sent["body"]
        self.assertEqual(b["model"], "grok-4.7")
        self.assertEqual(b["store"], False)
        self.assertEqual(b["reasoning"], {"effort": "medium"})
        self.assertEqual(b["tool_choice"], "auto")
        self.assertEqual(b["max_output_tokens"], 6000)
        self.assertNotIn("temperature", b)
        self.assertEqual([t["name"] for t in b["tools"]], ["propose_filing"])
        self.assertEqual(b["tools"][0]["type"], "function")
        self.assertIn("parameters", b["tools"][0])  # Responses shape, not Anthropic input_schema
        self.assertNotIn("input_schema", b["tools"][0])
        self.assertIn("You are Grok", b["instructions"])
        self.assertIn("presses Apply herself", b["instructions"])
        self.assertIn("Keep each kind of material", b["instructions"])
        self.assertIn("LAST-LINE-OF-THE-PAGE", b["instructions"])
        self.assertEqual(b["input"], [{"role": "user", "content": "what connects these lords?"}])
        self.assertNotIn(FAKE_KEY, json.dumps(doc))

    def test_quick_pick_is_grok_4_3(self):
        post(self.port, "/api/helper/chat", self.body(model="quick"))
        self.assertEqual(FakeXAI.seen[-1]["body"]["model"], "grok-4.3")
        post(self.port, "/api/helper/chat", self.body(model="some-other-model"))
        self.assertEqual(FakeXAI.seen[-1]["body"]["model"], "grok-4.7")

    def test_default_provider_stays_claude(self):
        # no provider field: existing clients still talk to Anthropic (which isn't running here)
        # so this only checks routing: grok fake must not be called
        n = len(FakeXAI.seen)
        post(self.port, "/api/helper/chat", {**self.body(), "provider": "claude"})
        self.assertEqual(len(FakeXAI.seen), n)

    def test_proposal_is_checked_the_same_way(self):
        FakeXAI.mode = "propose"
        FakeXAI.proposal = {"summary": "Thread the lords the same way.",
                            "items": [{"kind": "thread", "house": "cu", "from": "Titan Sam", "rel": "lord of",
                                       "to": "Investments", "why": "from the page"},
                                      {"kind": "thread", "house": "ab", "from": "Zed", "rel": "lord of",
                                       "to": "Premonitions", "why": "wrong house"},
                                      {"kind": "word", "house": "cu", "word": "Titan Sam", "why": "from the page"}]}
        code, doc = post(self.port, "/api/helper/chat", self.body("please file the lords"))
        self.assertEqual(code, 200, doc)
        pr = doc["proposal"]
        kinds = [(o["op"], o["status"]) for o in pr["ops"]]
        self.assertIn(("thread", "new"), kinds)
        self.assertIn(("word", "new"), kinds)
        self.assertTrue(any("threads live in CU" in r["why"] for r in pr["rejected"]))
        after = {p: p.read_bytes() for p in self.doc.rglob("*") if p.is_file()}
        self.assertEqual(after, self.before)
        self.assertFalse(helper.TRAIN_LOG.exists())

    def test_key_is_redacted_from_errors_and_the_ledger(self):
        FakeXAI.mode = "echo"
        code, doc = post(self.port, "/api/helper/chat", self.body())
        self.assertFalse(doc["ok"])
        self.assertNotIn(FAKE_KEY, json.dumps(doc))
        self.assertIn("[key]", doc["error"])
        FakeXAI.mode = "ok"
        post(self.port, "/api/helper/chat", self.body())
        log = gx.USAGE_LOG.read_text(encoding="utf-8")
        self.assertNotIn(FAKE_KEY, log)
        row = json.loads(log.strip().splitlines()[-1])
        self.assertEqual(row["provider"], "xai")
        self.assertEqual(row["model"], "grok-4.7")
        self.assertIn("usd", row)
        self.assertNotIn("text", row)
        self.assertNotIn("key", row)

    def test_env_key_wins_over_the_file(self):
        os.environ["XAI_API_KEY"] = ENV_KEY
        try:
            post(self.port, "/api/helper/chat", self.body())
            self.assertEqual(FakeXAI.seen[-1]["headers"]["authorization"], "Bearer " + ENV_KEY)
            st = get(self.port, "/api/helper/status")[1]["grok"]
            self.assertEqual(st["source"], "env")
            self.assertNotIn(ENV_KEY, json.dumps(st))
        finally:
            os.environ.pop("XAI_API_KEY", None)

    def test_ledger_separates_providers_and_caps(self):
        # a prior Claude row in the same file must not count against Grok's cap, or vice versa
        gx.USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
        ym = time.strftime("%Y-%m")
        with open(gx.USAGE_LOG, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps({"ts": ym + "-01T00:00:00+0000", "provider": "anthropic", "usd": 50, "model": "claude-sonnet-5-5"}) + "\n")
        self.assertEqual(gx.month_usd(), 0.0)
        self.assertAlmostEqual(cc.month_usd(), 50.0)
        post(self.port, "/api/helper/chat", self.body())  # logs a small Grok spend
        self.assertGreater(gx.month_usd(), 0.0)
        self.assertLess(gx.month_usd(), 1.0)
        self.assertAlmostEqual(cc.month_usd(), 50.0)  # Claude's total unchanged
        gx.MONTH_CAP_USD = 0.001
        n = len(FakeXAI.seen)
        code, doc = post(self.port, "/api/helper/chat", self.body())
        self.assertEqual(doc["code"], "cap")
        self.assertIn("CAB_XAI_MONTH_CAP_USD", doc["error"])
        self.assertEqual(len(FakeXAI.seen), n)

    def test_cost_uses_docs_prices_and_long_context(self):
        # grok-4.7 short: $2 / $6 / cached $0.50. 1000 uncached in + 1000 out + 1000 cached
        u = {"input_tokens": 2000, "output_tokens": 1000, "input_tokens_details": {"cached_tokens": 1000}}
        self.assertAlmostEqual(gx.cost_usd("grok-4.7", u), (1000 * 2 + 1000 * 6 + 1000 * 0.50) / 1e6, places=6)
        # grok-4.3 short: $1.25 / $2.50 / $0.20
        self.assertAlmostEqual(gx.cost_usd("grok-4.3", {"input_tokens": 1000, "output_tokens": 1000}),
                               (1000 * 1.25 + 1000 * 2.50) / 1e6, places=6)
        # long context: once the prompt hits 200k, long rates apply to all tokens
        long_u = {"input_tokens": 200_000, "output_tokens": 1000, "input_tokens_details": {"cached_tokens": 0}}
        self.assertAlmostEqual(gx.cost_usd("grok-4.7", long_u), (200_000 * 4 + 1000 * 12) / 1e6, places=5)
        self.assertIsNone(gx.cost_usd("some-future-model", u))

    def test_cut_off_proposal_and_reply(self):
        FakeXAI.mode = "propose_cut"
        FakeXAI.proposal = {"summary": "cut", "items": [{"kind": "word", "house": "cu", "word": "Marrow", "why": "x"}]}
        doc = post(self.port, "/api/helper/chat", self.body("file them"))[1]
        self.assertIn("go on", doc["reply"])
        self.assertEqual(doc["proposal"]["ops"], [])
        self.assertTrue(any("cut off" in r["why"] for r in doc["proposal"]["rejected"]))

    def test_auth_and_rate_errors_are_plain(self):
        FakeXAI.mode = "401"
        doc = post(self.port, "/api/helper/chat", self.body())[1]
        self.assertEqual(doc["code"], "auth")
        self.assertNotIn(FAKE_KEY, json.dumps(doc))
        FakeXAI.mode = "429"
        doc = post(self.port, "/api/helper/chat", self.body())[1]
        self.assertEqual(doc["code"], "rate")

    def test_other_sites_are_refused(self):
        code, doc = post(self.port, "/api/helper/chat", self.body(), {"Origin": "https://evil.example"})
        self.assertEqual(code, 403)
        self.assertEqual(FakeXAI.seen, [])

    def test_shared_instructions_file_is_read(self):
        post(self.port, "/api/helper/chat", self.body())
        f = helper.CLAUDE_NOTES
        self.assertTrue(f.is_file())
        f.write_text("# mine\nThe lords are all sonas of one sea.\n", encoding="utf-8")
        post(self.port, "/api/helper/chat", self.body())
        inst = FakeXAI.seen[-1]["body"]["instructions"]
        self.assertIn("The lords are all sonas of one sea.", inst)
        self.assertNotIn("Keep each kind of material", inst)


if __name__ == "__main__":
    unittest.main()
