"""CAB Grok client (ASKGROK 20261128): the "Ask Grok" provider for the word helper strip.

One job: send a chat (instructions plus her messages) to the xAI Responses API and hand
back plain text, any propose_filing tool call, token counts and an estimated cost. It never
writes to a cabinet and never runs a tool.

The key is read per request from the XAI_API_KEY env var, else from the key file
(default home folder ~\\.config\\cab\\xai.key, outside every repo and rom tree). It is never
returned, logged or put in an error: every message that leaves this module goes through redact().
Standard library only (urllib), like the rest of CAB.

Models and prices verified against https://docs.x.ai/developers/models and
https://docs.x.ai/developers/pricing on 2026-11-28. Endpoint: POST https://api.x.ai/v1/responses
(https://docs.x.ai/developers/rest-api-reference/inference/responses). Function calling:
https://docs.x.ai/developers/tools/function-calling.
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

KEY_FILE = Path(os.environ.get("CAB_XAI_KEY_FILE") or (Path.home() / ".config" / "cab" / "xai.key"))
API_URL = (os.environ.get("CAB_XAI_URL") or "https://api.x.ai").rstrip("/")
# Verified on docs.x.ai/developers/models 2026-11-28. grok-4.7 is the current flagship for chat.
# The cheapest current public text model on the pricing page is grok-4.3 (retired "fast" slugs
# redirect there; grok-4.7 Fast is Cursor/Grok Build only, not the public API).
PICKS = {"balanced": os.environ.get("CAB_XAI_MODEL", "").strip() or "grok-4.7",
         "quick": os.environ.get("CAB_XAI_MODEL_QUICK", "").strip() or "grok-4.3"}
LABELS = {"balanced": "Grok 4.7", "quick": "Grok 4.3"}
DEFAULT_PICK = os.environ.get("CAB_XAI_PICK", "").strip().lower() or "balanced"
EFFORT = os.environ.get("CAB_XAI_EFFORT", "").strip().lower() or "medium"  # none | low | medium | high | xhigh
MAX_TOKENS = int(os.environ.get("CAB_XAI_MAX_TOKENS") or "6000")
TIMEOUT_S = float(os.environ.get("CAB_XAI_TIMEOUT") or "120")
MONTH_CAP_USD = float(os.environ.get("CAB_XAI_MONTH_CAP_USD") or "20")  # her own stop; not Anthropic's $90
USAGE_LOG: Path | None = Path(os.environ["CAB_XAI_USAGE_LOG"]) if os.environ.get("CAB_XAI_USAGE_LOG") else None
# USD per million tokens: (input, output, cached input, long input, long output, long cached, long-context threshold).
# Short-context rates apply below the threshold; at/above it, the long rates apply to all tokens in the request.
# docs.x.ai/developers/pricing 2026-11-28.
PRICES = {
    "grok-4.7": (2.00, 6.00, 0.50, 4.00, 12.00, 1.00, 200_000),
    "grok-4.6": (2.00, 6.00, 0.50, 4.00, 12.00, 1.00, 200_000),
    "grok-4.5": (2.00, 6.00, 0.30, 4.00, 12.00, 0.60, 200_000),
    "grok-4.3": (1.25, 2.50, 0.20, 2.50, 5.00, 0.40, 200_000),
}
PROVIDER = "xai"
_KEY_OK = re.compile(r"^[A-Za-z0-9_\-]{20,400}$")
_SECRET = re.compile(r"xai-[A-Za-z0-9_\-]{6,}|Bearer\s+[A-Za-z0-9_\-]+", re.I)
_CALL = threading.Lock()
_LOG_LOCK = threading.Lock()


def no_key_msg() -> str:
    return "No xAI key yet. Save it in " + str(KEY_FILE) + " (or set XAI_API_KEY) and send again."


def read_key() -> tuple[str, str]:
    """(key, source). Source is 'env', 'file' or ''. A malformed key counts as missing."""
    k = (os.environ.get("XAI_API_KEY") or "").strip()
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
    p = str(pick or "").strip().lower()
    if p in PICKS:
        return PICKS[p]
    return p if p in PICKS.values() else PICKS.get(DEFAULT_PICK, PICKS["balanced"])


def _url_ok() -> bool:
    u = urlparse(API_URL)
    host = (u.hostname or "").lower()
    return (u.scheme == "https" and host in ("api.x.ai", "us.api.x.ai")) or (u.scheme == "http" and host in ("127.0.0.1", "localhost"))


def _cached_tokens(usage: dict[str, Any]) -> int:
    details = usage.get("input_tokens_details") if isinstance(usage.get("input_tokens_details"), dict) else {}
    return int(usage.get("cache_read_input_tokens") or details.get("cached_tokens") or 0)


def cost_usd(model: str, usage: dict[str, Any]) -> float | None:
    p = PRICES.get(model)
    if not p:
        return None
    pin, pout, prec, lpin, lpout, lprec, thresh = p
    i = int(usage.get("input_tokens") or 0)
    o = int(usage.get("output_tokens") or 0)
    cr = _cached_tokens(usage)
    if cr > i:
        cr = i
    if thresh and i >= thresh:
        pin, pout, prec = lpin, lpout, lprec
    return round(((i - cr) * pin + o * pout + cr * prec) / 1e6, 5)


def month_usd(now: float | None = None) -> float:
    """Sum of this calendar month in the usage ledger for Grok (xAI) only."""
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
                if str(row.get("ts", "")).startswith(ym) and str(row.get("provider") or "") == PROVIDER:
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


def _tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Anthropic-shaped tools (input_schema) become Responses function tools (parameters)."""
    out: list[dict[str, Any]] = []
    for t in tools or []:
        if not isinstance(t, dict) or not t.get("name"):
            continue
        params = t.get("parameters") if isinstance(t.get("parameters"), dict) else t.get("input_schema")
        out.append({"type": "function", "name": str(t["name"]), "description": str(t.get("description") or ""),
                    "parameters": params if isinstance(params, dict) else {"type": "object", "properties": {}}})
    return out


def _instructions(system: list[dict[str, Any]] | str) -> str:
    if isinstance(system, str):
        return system
    parts = []
    for b in system or []:
        if isinstance(b, dict) and b.get("text"):
            parts.append(str(b["text"]))
        elif isinstance(b, str):
            parts.append(b)
    return "\n\n".join(parts)


def _parse_output(out: dict[str, Any]) -> tuple[str, list[dict[str, Any]], str]:
    texts: list[str] = []
    tool_uses: list[dict[str, Any]] = []
    for item in out.get("output") or []:
        if not isinstance(item, dict):
            continue
        typ = str(item.get("type") or "")
        if typ == "message":
            for c in item.get("content") or []:
                if isinstance(c, dict) and c.get("type") in ("output_text", "text"):
                    texts.append(str(c.get("text") or ""))
        elif typ in ("function_call", "tool_call"):
            args = item.get("arguments") if "arguments" in item else item.get("input")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            tool_uses.append({"name": str(item.get("name") or (item.get("function") or {}).get("name") or ""),
                              "input": args if isinstance(args, dict) else {}})
    text = "".join(texts).strip()
    status = str(out.get("status") or "")
    reason = ""
    if isinstance(out.get("incomplete_details"), dict):
        reason = str(out["incomplete_details"].get("reason") or "")
    stop = "max_tokens" if status == "incomplete" and "max" in reason.lower() else (reason or status)
    return text, tool_uses, stop


def chat(system: list[dict[str, Any]] | str, messages: list[dict[str, str]], pick: Any = "", page: str = "",
         tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """One Responses API call. Returns {ok, text, tool_uses, model, usage, usd, secs, stop} or {ok: False, code, error}.
    Tools are client tools only (tool_choice auto); the caller decides what they mean. Nothing is ever run here.
    store is False so the page is not kept on xAI's servers."""
    key, _src = read_key()
    if not key:
        return _fail("no_key", no_key_msg())
    if not _url_ok():
        return _fail("bad_url", "CAB_XAI_URL must be https://api.x.ai (or loopback for tests).")
    if MONTH_CAP_USD > 0 and month_usd() >= MONTH_CAP_USD:
        return _fail("cap", f"CAB has logged ${month_usd():.2f} of Grok use this month, past its ${MONTH_CAP_USD:.0f} stop. "
                            "Raise CAB_XAI_MONTH_CAP_USD to go on.")
    model = pick_model(pick)
    doc: dict[str, Any] = {"model": model, "instructions": _instructions(system), "input": messages,
                           "max_output_tokens": MAX_TOKENS, "store": False}
    if EFFORT in ("none", "low", "medium", "high", "xhigh"):
        doc["reasoning"] = {"effort": EFFORT}
    if page:
        doc["prompt_cache_key"] = "cab:" + str(page)[:200]
    if tools:
        doc["tools"] = _tools(tools)
        doc["tool_choice"] = "auto"
    req = urllib.request.Request(API_URL + "/v1/responses", data=json.dumps(doc).encode("utf-8"), method="POST")
    req.add_header("content-type", "application/json")
    req.add_header("authorization", "Bearer " + key)
    req.add_header("user-agent", "cab-helper/1")
    if not _CALL.acquire(blocking=False):
        return _fail("busy", "Grok is still answering the last message. Wait a moment.")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            out = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            raw = json.loads(e.read().decode("utf-8", "replace"))
            detail = str((raw.get("error") or raw).get("message") if isinstance(raw.get("error") or raw, dict) else raw)[:300]
        except (ValueError, OSError, AttributeError):
            detail = ""
        if e.code == 401:
            return _fail("auth", "xAI did not accept the saved key (401). Check the key in the console and save it again.", 401)
        if e.code == 403:
            return _fail("forbidden", "xAI says this key can't use that model or feature (403).", 403)
        if e.code == 429:
            return _fail("rate", "xAI says slow down (429). Try again in a minute.", 429)
        if e.code in (500, 502, 503, 529):
            return _fail("overloaded", f"xAI is busy right now ({e.code}). Try again shortly.", e.code)
        return _fail("http", f"xAI said {e.code}: {detail}" if detail else f"xAI said {e.code}.", e.code)
    except (urllib.error.URLError, OSError) as e:
        if "timed out" in str(e):
            return _fail("timeout", "Grok took too long. Try a shorter message.")
        return _fail("net", "Couldn't reach xAI. Check the internet connection.")
    except ValueError:
        return _fail("bad_reply", "xAI's answer was not readable.")
    finally:
        _CALL.release()
    if not isinstance(out, dict):
        return _fail("bad_reply", "xAI's answer was not readable.")
    text, tool_uses, stop = _parse_output(out)
    usage = out.get("usage") if isinstance(out.get("usage"), dict) else {}
    used_model = str(out.get("model") or model)
    usd = cost_usd(used_model, usage)
    secs = round(time.time() - t0, 1)
    cached = _cached_tokens(usage)
    _log_usage({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "provider": PROVIDER, "model": used_model,
                "in": usage.get("input_tokens", 0), "out": usage.get("output_tokens", 0),
                "cache_read": cached, "cache_write": 0, "usd": usd or 0, "secs": secs,
                "page": str(page or "")[:300]})
    if stop == "max_tokens":
        text = (text + "\n\n(I ran out of room. Say \"go on\" and I'll continue.)").strip()
    if not text and not tool_uses:
        text = "(Grok sent back nothing to read. Try asking again.)"
    # Normalise usage so the helper can show the same keys as Claude.
    shown = {"input_tokens": int(usage.get("input_tokens") or 0), "output_tokens": int(usage.get("output_tokens") or 0),
             "cache_read_input_tokens": cached, "cache_creation_input_tokens": 0}
    return {"ok": True, "text": text, "tool_uses": tool_uses, "model": used_model, "usage": shown, "usd": usd,
            "secs": secs, "stop": stop}
