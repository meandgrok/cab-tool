"""CAB Claude client (ASKCLAUDE 20261128): the "Ask Claude" provider for the word helper strip.

One job: send a chat (a system prompt plus her messages) to the Anthropic Messages API and hand
back plain text, token counts and an estimated cost. It never writes to a cabinet and has no tools.

The key is read per request from the ANTHROPIC_API_KEY env var, else from the key file
(default home folder ~\\.config\\cab\\anthropic.key, outside every repo and rom tree). It is never
returned, logged or put in an error: every message that leaves this module goes through redact().
Standard library only (urllib), like the rest of CAB.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

KEY_FILE = Path(os.environ.get("CAB_CLAUDE_KEY_FILE") or (Path.home() / ".config" / "cab" / "anthropic.key"))
API_URL = (os.environ.get("CAB_CLAUDE_URL") or "https://api.anthropic.com").rstrip("/")
API_VERSION = "2023-06-01"
# Verified against platform.claude.com/docs/en/about-claude/models/overview on 2026-11-28.
PICKS = {"balanced": os.environ.get("CAB_CLAUDE_MODEL", "").strip() or "claude-sonnet-5-5",
         "quick": os.environ.get("CAB_CLAUDE_MODEL_QUICK", "").strip() or "claude-haiku-5-5"}
LABELS = {"balanced": "Sonnet 5.5", "quick": "Haiku 5.5"}
DEFAULT_PICK = os.environ.get("CAB_CLAUDE_PICK", "").strip().lower() or "balanced"
EFFORT = os.environ.get("CAB_CLAUDE_EFFORT", "").strip().lower() or "medium"  # low | medium | high
MAX_TOKENS = int(os.environ.get("CAB_CLAUDE_MAX_TOKENS") or "6000")  # thinking counts toward this
TIMEOUT_S = float(os.environ.get("CAB_CLAUDE_TIMEOUT") or "120")
MONTH_CAP_USD = float(os.environ.get("CAB_CLAUDE_MONTH_CAP_USD") or "90")  # her console credit is the real cap
USAGE_LOG: Path | None = Path(os.environ["CAB_CLAUDE_USAGE_LOG"]) if os.environ.get("CAB_CLAUDE_USAGE_LOG") else None  # helper.py sets it otherwise
# USD per million tokens: (input, output, cache read, 5-minute cache write). List prices effective 2026-11-09.
PRICES = {"claude-sonnet-5-5": (2.0, 10.0, 0.10, 2.50), "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
          "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0)}
_KEY_OK = re.compile(r"^[A-Za-z0-9_\-]{20,400}$")
_SECRET = re.compile(r"sk-ant-[A-Za-z0-9_\-]{6,}|x-api-key[^\s,;]*", re.I)
_CALL = threading.Lock()  # one call at a time: a double-click can't spend twice
_LOG_LOCK = threading.Lock()


def no_key_msg() -> str:
    return "No Anthropic key yet. Save it in " + str(KEY_FILE) + " (or set ANTHROPIC_API_KEY) and send again."


def read_key() -> tuple[str, str]:
    """(key, source). Source is 'env', 'file' or ''. A malformed key counts as missing."""
    k = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if k and _KEY_OK.match(k):
        return k, "env"
    try:
        k = KEY_FILE.read_text(encoding="utf-8-sig").strip()
    except OSError:
        k = ""
    if k and _KEY_OK.match(k):
        return k, "file"
    return "", ""


def redact(text: Any) -> str:
    s = str(text or "")
    k, _ = read_key()
    if k:
        s = s.replace(k, "[key]")
    return _SECRET.sub("[key]", s)


def pick_model(pick: Any) -> str:
    """Only the configured models; anything else falls back to the default pick."""
    p = str(pick or "").strip().lower()
    if p in PICKS:
        return PICKS[p]
    return p if p in PICKS.values() else PICKS.get(DEFAULT_PICK, PICKS["balanced"])


def _url_ok() -> bool:
    u = urlparse(API_URL)
    host = (u.hostname or "").lower()
    return (u.scheme == "https" and host == "api.anthropic.com") or (u.scheme == "http" and host in ("127.0.0.1", "localhost"))


def cost_usd(model: str, usage: dict[str, Any]) -> float | None:
    p = PRICES.get(model)
    if not p:
        return None
    i, o = int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
    cr, cw = int(usage.get("cache_read_input_tokens") or 0), int(usage.get("cache_creation_input_tokens") or 0)
    pin, pout, pread, pwrite = p
    if model == "claude-haiku-5-5" and (i + cr + cw) > 100_000:  # long-prompt rate
        pin, pout, pread, pwrite = 0.50, 2.50, 0.05, 0.625
    return round((i * pin + o * pout + cr * pread + cw * pwrite) / 1e6, 5)


def month_usd(now: float | None = None) -> float:
    """Sum of this calendar month in the usage ledger for Claude (Anthropic) only."""
    if not USAGE_LOG or not USAGE_LOG.is_file():
        return 0.0
    ym = time.strftime("%Y-%m", time.localtime(now or time.time()))
    total = 0.0
    try:
        with open(USAGE_LOG, encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if str(row.get("ts", "")).startswith(ym) and str(row.get("provider") or "anthropic") == "anthropic":
                    total += float(row.get("usd") or 0)
    except OSError:
        pass
    return round(total, 4)


def status() -> dict[str, Any]:
    key, src = read_key()
    return {"has_key": bool(key), "source": src, "key_file": str(KEY_FILE), "picks": PICKS, "labels": LABELS,
            "default": DEFAULT_PICK if DEFAULT_PICK in PICKS else "balanced", "effort": EFFORT,
            "month_usd": month_usd(), "month_cap_usd": MONTH_CAP_USD}


def _log_usage(row: dict[str, Any]) -> None:
    if not USAGE_LOG:
        return
    try:
        USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
        with _LOG_LOCK, open(USAGE_LOG, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _fail(code: str, msg: str, http: int = 0) -> dict[str, Any]:
    return {"ok": False, "code": code, "error": redact(msg), "http": http}


def chat(system: list[dict[str, Any]], messages: list[dict[str, str]], pick: Any = "", page: str = "",
         tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """One Messages API call. Returns {ok, text, tool_uses, model, usage, usd, secs, stop} or {ok: False, code, error}.
    FILING 20261128: tools (client tools only, tool_choice auto) come back as tool_uses [{name, input}]; the caller
    decides what they mean. Nothing is ever run here."""
    key, _src = read_key()
    if not key:
        return _fail("no_key", no_key_msg())
    if not _url_ok():
        return _fail("bad_url", "CAB_CLAUDE_URL must be https://api.anthropic.com (or loopback for tests).")
    if MONTH_CAP_USD > 0 and month_usd() >= MONTH_CAP_USD:
        return _fail("cap", f"CAB has logged ${month_usd():.2f} of Claude use this month, past its ${MONTH_CAP_USD:.0f} stop. "
                            "Raise CAB_CLAUDE_MONTH_CAP_USD to go on.")
    model = pick_model(pick)
    doc: dict[str, Any] = {"model": model, "max_tokens": MAX_TOKENS, "system": system, "messages": messages}
    if EFFORT in ("low", "medium", "high"):
        doc["output_config"] = {"effort": EFFORT}
    if tools:
        doc["tools"] = tools
        doc["tool_choice"] = {"type": "auto"}
    req = urllib.request.Request(API_URL + "/v1/messages", data=json.dumps(doc).encode("utf-8"), method="POST")
    req.add_header("content-type", "application/json")
    req.add_header("x-api-key", key)
    req.add_header("anthropic-version", API_VERSION)
    req.add_header("user-agent", "cab-helper/1")
    if not _CALL.acquire(blocking=False):
        return _fail("busy", "Claude is still answering the last message. Wait a moment.")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            out = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detail = (json.loads(e.read().decode("utf-8", "replace")).get("error") or {}).get("message", "")
        except (ValueError, OSError):
            detail = ""
        if e.code == 401:
            return _fail("auth", "Anthropic did not accept the saved key (401). Check the key in the console and save it again.", 401)
        if e.code == 403:
            return _fail("forbidden", "Anthropic says this key can't use that model or feature (403).", 403)
        if e.code == 429:
            return _fail("rate", "Anthropic says slow down (429). Try again in a minute.", 429)
        if e.code in (500, 502, 503, 529):
            return _fail("overloaded", f"Anthropic is busy right now ({e.code}). Try again shortly.", e.code)
        return _fail("http", f"Anthropic said {e.code}: {detail[:300]}" if detail else f"Anthropic said {e.code}.", e.code)
    except (urllib.error.URLError, OSError) as e:
        if "timed out" in str(e):
            return _fail("timeout", "Claude took too long. Try a shorter message.")
        return _fail("net", "Couldn't reach Anthropic. Check the internet connection.")
    except ValueError:
        return _fail("bad_reply", "Anthropic's answer was not readable.")
    finally:
        _CALL.release()
    parts = [b.get("text", "") for b in (out.get("content") or []) if isinstance(b, dict) and b.get("type") == "text"]
    text = "".join(parts).strip()
    tool_uses = [{"name": str(b.get("name") or ""), "input": b.get("input") if isinstance(b.get("input"), dict) else {}}
                 for b in (out.get("content") or []) if isinstance(b, dict) and b.get("type") == "tool_use"]
    usage = out.get("usage") if isinstance(out.get("usage"), dict) else {}
    used_model = str(out.get("model") or model)
    usd = cost_usd(used_model, usage)
    secs = round(time.time() - t0, 1)
    _log_usage({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "provider": "anthropic", "model": used_model,
                "in": usage.get("input_tokens", 0), "out": usage.get("output_tokens", 0),
                "cache_read": usage.get("cache_read_input_tokens", 0),
                "cache_write": usage.get("cache_creation_input_tokens", 0), "usd": usd or 0, "secs": secs,
                "page": str(page or "")[:300]})
    stop = str(out.get("stop_reason") or "")
    if stop == "max_tokens":
        text = (text + "\n\n(I ran out of room. Say \"go on\" and I'll continue.)").strip()
    if not text and not tool_uses:
        text = "(Claude sent back nothing to read. Try asking again.)"
    return {"ok": True, "text": text, "tool_uses": tool_uses, "model": used_model, "usage": usage, "usd": usd,
            "secs": secs, "stop": stop}
