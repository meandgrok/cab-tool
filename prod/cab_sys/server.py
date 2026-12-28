#!/usr/bin/env python3
"""CAB · cc.cab · the cabinet writer as its own rom.

No storage of its own. It works out which tfc connector holds a file
(/api/where) and passes cabinet reads and writes straight through to
THE FILE CABINET (/api/tfc/... -> 43179/api/...).

SIDECAB_WAKE 20261112: the Surface's side dock runs cc.cab on its own, but the
local tfc (43179) only ran while a File Cabinet window was open on the desk (the
desk stops it when that window closes; the LAN copy sits on 43191). A refused
pass-through now starts the local tfc quietly, waits for its health, and retries
once. Nobody owns that tfc, so the desk never stops it (same as cc.cab itself).

FILING 20261128: POST /api/helper/file applies the rows she ticked from a Claude proposal: it refuses
when the rosedoc's cabinet files changed since the preview, zips a backup of the rosedoc to CAB_BAK_DIR
(outside every rom tree), then saves add-only rows through THE FILE CABINET's PUT /api/cabinets.

ASKCLAUDE / ASKGROK 20261128: POST /api/helper/chat is a plain chat with Claude or Grok about the open page
(helper.handle_chat, claude_client.py / grok_client.py). Loopback pages only.

WORDHELPER 20261112: /api/helper asks a free local model (Ollama on loopback,
see helper.py) for add-only proposals for the active page. Nothing is saved
here: the browser previews them and Apply uses the normal cabinet PUT.
"""

from __future__ import annotations

import json
import mimetypes
import re
import zipfile
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))
import helper  # noqa: E402  WORDHELPER: local Ollama word helper


def _add_cabs() -> None:
    """Shared libs (the connections list among them), found from mypi.yaml root: or MYPI_ROOT,
    else from a shared .mypi/ folder above this app."""
    env = os.environ.get("MYPI_ROOT", "").strip()
    root = None
    if env:
        root = Path(os.path.expandvars(os.path.expanduser(env))).resolve()
    else:
        here = Path(__file__).resolve().parent
        for p in (here, *here.parents):
            cfg = p / "mypi.yaml"
            if not cfg.is_file():
                continue
            raw = ""
            for line in cfg.read_text(encoding="utf-8").splitlines():
                s = line.split("#", 1)[0].strip()
                if s.startswith("root:"):
                    raw = s.split(":", 1)[1].strip().strip("'").strip('"')
                    break
            if not raw:
                break
            root = Path(os.path.expandvars(os.path.expanduser(raw)))
            if not root.is_absolute():
                root = (cfg.parent / root).resolve()
            break
        if root is None:
            # Dropped under a Pocket ROM Surface: a parent .mypi/ folder holds the shared libs.
            for p in (here, *here.parents):
                cand = p / ".mypi"
                if (cand / "libs" / "cabs").is_dir():
                    root = cand
                    break
    if root is None or not (root / "libs" / "cabs").is_dir():
        return
    lib = root / "libs" / "cabs"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    vendor = lib / "vendor"
    if vendor.is_dir() and str(vendor) not in sys.path:
        sys.path.insert(0, str(vendor))


_add_cabs()
# Public export: fall back to the cabinet library bundled beside this file
# (prod/cab_sys/vendor/cabs) when no shared library is found above, so a fresh
# clone runs standalone. A shared library found above still wins.
_BUNDLED_CABS = Path(__file__).resolve().parent / "vendor" / "cabs"
if _BUNDLED_CABS.is_dir():
    for _p in (_BUNDLED_CABS, _BUNDLED_CABS / "vendor"):
        if _p.is_dir() and str(_p) not in sys.path:
            sys.path.append(str(_p))
import connections as conn_lib  # noqa: E402  the shared connections list (read-only here)
try:
    import rosedoc_cabs as cabs_lib  # noqa: E402  DEVOPS_PORT 20261213: TPS events live in meta.yaml tps.eras
except Exception:  # noqa: BLE001
    cabs_lib = None
try:
    import cab_suggest as suggest_lib  # noqa: E402  WWW_HOUSES 20261213: label/value memory shared with DATBOX
except Exception:  # noqa: BLE001
    suggest_lib = None

SKU = "cc.cab"
DBX_URL = (os.environ.get("CAB_DBX_URL") or "http://127.0.0.1:43186").rstrip("/")  # CAB_LINKS 20261213: DATBOX's page index
HERE = Path(__file__).resolve().parent
ROM = HERE.parents[1]                      # .../Maker_CC/CAB
try:
    CONNECTORS = Path(os.environ.get("CAB_TFC_CONNECTORS") or conn_lib.path())
except (FileNotFoundError, OSError):
    # Standalone copy with no shared mypi.yaml: use a local list in store/ (may be absent = no connectors).
    CONNECTORS = ROM / "store" / "connectors.yaml"
HOST = "127.0.0.1"
PORT = int(os.environ.get("CAB_PORT", "43189"))
TFC_URL = (os.environ.get("CAB_TFC_URL") or "http://127.0.0.1:43179").rstrip("/")
def _find_tfc_dir() -> Path:
    """THE FILE CABINET's server folder: CAB_TFC_DIR, else a sibling FILE-CABINET folder
    (the collection layout), else a sibling file-cabinet-tool clone (the public layout)."""
    env = os.environ.get("CAB_TFC_DIR", "").strip()
    if env:
        return Path(os.path.expandvars(os.path.expanduser(env)))
    # SIDECAB_LOCAL 20261228: the Surface installs ROMs as roms/<sku>, so fileCAB is the sibling cc.tfc.
    for name in ("cc.tfc", "fileCAB", "FILE-CABINET", "file-cabinet-tool"):
        cand = ROM.parent / name / "prod" / "tfc_sys"
        if (cand / "server.py").is_file():
            return cand
    return ROM.parent / "FILE-CABINET" / "prod" / "tfc_sys"


TFC_DIR = _find_tfc_dir()
TFC_AUTOSTART = os.environ.get("CAB_TFC_AUTOSTART", "1").strip().lower() not in ("0", "off", "no", "false")
WAKE_S = 15.0      # how long a woken tfc gets to answer /api/health
WAKE_GAP_S = 20.0  # never spawn twice inside this window (two servers could share a port on Windows)
_WAKE = threading.Lock()
_WOKE = {"at": 0.0, "spawns": 0}
MAX_BODY = 4_000_000
# backups: CAB_BAK_DIR wins; else a backups folder in the user's home (never inside the repo)
BAK_DIR = Path(os.environ.get("CAB_BAK_DIR") or (Path.home() / ".rose-backups"))
_FILE_LOCK = threading.Lock()


def crate_index_doc() -> dict[str, Any]:
    """CAB_LINKS 20261213: DATBOX's page index (crate id, title, deck, path), read-only, so a crate id or a [[Title]] in a
    meta value or thread can be drawn as a link. DATBOX not answering is not an error here: values stay plain text."""
    keep = ("crate", "title", "house", "deck", "deck_name", "path", "kind")
    try:
        with urllib.request.urlopen(DBX_URL + "/api/crate-index", timeout=4) as r:
            doc = json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return {"ok": False, "error": "DATBOX is not answering", "crates": [], "dbx": DBX_URL}
    rows = doc.get("crates") if isinstance(doc, dict) else None
    out = [{k: r[k] for k in keep if k in r} for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    return {"ok": True, "crates": out, "dbx": DBX_URL}


def crate_peek_doc(crate: str) -> dict[str, Any]:
    """CAB_PEEK 20261213: one card's fields, threads, stamps and notes for the peek window, read-only. The card is looked up by
    crate id in DATBOX's page index and read through DATBOX's own /api/crate; nothing is written and no path comes from the caller."""
    m = re.match(r"^crate\.([0-9A-Fa-f]{16})$", str(crate or "").strip())
    if not m:
        return {"ok": False, "error": "not a crate id"}
    want = "crate." + m.group(1).upper()
    idx = crate_index_doc()
    if not idx.get("ok"):
        return {"ok": False, "error": "DATBOX is not answering"}
    row = next((r for r in idx["crates"] if r.get("crate") == want and r.get("kind") != "still"), None)
    if row is None:
        return {"ok": False, "error": "no page with that id"}
    url = DBX_URL + "/api/crate?" + urlencode({"d": row.get("deck", ""), "p": row.get("path", "")})
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            doc = json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return {"ok": False, "error": "DATBOX did not answer for that card"}
    view = doc.get("view") if isinstance(doc, dict) else None
    if not isinstance(view, dict) or not doc.get("ok"):
        return {"ok": False, "error": str((doc or {}).get("error") or "the card could not be read")[:160]}

    def rows(v: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
        return [{k: x[k] for k in keys if k in x} for x in v if isinstance(x, dict)] if isinstance(v, list) else []

    cu = view.get("cu") if isinstance(view.get("cu"), dict) else {}
    field = ("type", "label", "value")
    out = {
        "title": view.get("title") or row.get("title"),
        "io": rows(view.get("io"), field), "ab": rows(view.get("ab"), field), "dx": rows(view.get("dx"), field),
        "tps": rows(view.get("tps"), ("id", "title", "at", "grain")),
        "cu": {"fields": rows(cu.get("fields"), field), "threads": rows(cu.get("threads"), ("id", "from", "rel", "to")),
               "pins": rows(cu.get("pins"), ("id", "leaf"))},
        "notes": rows(view.get("notes"), ("id", "house", "title", "classification", "body", "on", "rel", "created", "conflict")),
        "eras": rows(view.get("eras"), ("id", "code", "title", "perspective", "body", "at")),
    }
    return {"ok": True, "crate": want, "deck_name": row.get("deck_name"), "path": row.get("path"), "view": out}


def tfc_cabinet(c: str, p: str) -> dict[str, Any] | None:
    """The cabinet as THE FILE CABINET reads it right now (fresh from disk)."""
    from urllib.parse import urlencode
    code, raw = to_tfc("GET", "cabinets", urlencode({"c": c, "p": p}), None)
    try:
        doc = json.loads(raw.decode("utf-8"))
    except ValueError:
        return None
    return doc if code == 200 and isinstance(doc, dict) and doc.get("ok") else None


def backup_rosedoc(pkg: Path, slug: str = "askclaude-file") -> Path:
    """<NAME>_pre_<slug>_<ts>.zip of the whole rosedoc folder, in BAK_DIR (never inside the rosedoc or CAB)."""
    bak = BAK_DIR.resolve()
    for inside in (pkg.resolve(), ROM.resolve()):
        try:
            bak.relative_to(inside)
            raise OSError("the backup folder is inside the rosedoc or the rom; refusing")
        except ValueError:
            pass
    bak.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", pkg.name[: -len(".rosedoc")] if pkg.name.lower().endswith(".rosedoc") else pkg.name)
    dest = bak / f"{name}_pre_{slug}_{time.strftime('%Y%m%d-%H%M%S')}.zip"
    n = 1
    while dest.exists():
        n += 1
        dest = bak / f"{name}_pre_{slug}_{time.strftime('%Y%m%d-%H%M%S')}-{n}.zip"
    tmp = dest.with_name(dest.name + ".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(pkg.rglob("*")):
            if f.is_file() and ".tmp-" not in f.name:
                z.write(f, Path(pkg.name) / f.relative_to(pkg))
    os.replace(tmp, dest)
    return dest
STATIC = {"/": "index.html", "/index.html": "index.html", "/app.css": "app.css", "/app.js": "app.js",
          "/cab-panel.js": "cab-panel.js", "/helper.js": "helper.js",
          "/cab-lux.js": "cab-lux.js", "/cab-lux.css": "cab-lux.css"}
PASS = ("cabinets", "convert", "note", "notes", "health")  # tfc routes cc.cab may call


# ---------- the shared connections list ----------

def connectors() -> list[dict[str, str]]:
    return conn_lib.brief(CONNECTORS)


# SIDECAB_LOCAL 20261228: the Surface keeps fileCAB's list inside the fileCAB rom (roms/cc.tfc/store/),
# not in a mypi.yaml. When sideCAB's own list is missing or empty, read the sibling fileCAB list so a
# file under a real connector still goes through fileCAB.
TFC_SIBLINGS = ("cc.tfc", "fileCAB", "FILE-CABINET", "file-cabinet-tool")


def effective_connectors() -> list[dict[str, str]]:
    try:
        rows = [r for r in connectors() if r.get("path")]
    except Exception:  # noqa: BLE001  a broken list reads as no connectors
        rows = []
    if rows:
        return rows
    for name in TFC_SIBLINGS:
        cand = ROM.parent / name / "store" / "connectors.yaml"
        try:
            if cand.is_file() and cand.resolve() != Path(CONNECTORS).resolve():
                got = [r for r in conn_lib.brief(cand) if r.get("path")]
                if got:
                    return got
        except OSError:
            continue
    return []


LOCAL_C = "local"  # connector id sideCAB reports for a local roseDOC that no fileCAB connector covers


# ---------- where is this file ----------

def package_of(p: Path) -> Path | None:
    for c in (p, *p.parents):
        if c.name.lower().endswith(".rosedoc") and (c / "rosedoc.yaml").is_file():
            return c
    return None


def where(raw: str) -> dict[str, Any]:
    raw = normalize_raw(raw)
    if not raw:
        return {"ok": False, "error": "no path"}
    try:
        p = Path(raw).expanduser().resolve()
    except OSError:
        return {"ok": False, "error": "bad path"}
    if not p.exists() and os.name != "nt" and "\\" in raw:
        try:  # a Windows-style path announced on this PC: try it with forward slashes
            alt = Path(raw.replace("\\", "/")).expanduser().resolve()
            if alt.exists():
                p = alt
        except OSError:
            pass
    if not p.exists():
        return {"ok": False, "error": "that file is not on this machine"}
    best = None
    for row in effective_connectors():
        try:
            root = Path(row["path"]).expanduser().resolve()
            p.relative_to(root)
        except (OSError, ValueError):
            continue
        if best is None or len(root.parts) > len(best[1].parts):
            best = (row, root)
    pkg = package_of(p)
    if best is None:
        # SIDECAB_LOCAL 20261228: no connector covers this file (or none is configured, as on a Surface
        # with no connectors.yaml). A valid local roseDOC is still opened, straight from its package.
        if pkg is not None and pkg.is_dir():
            return {"ok": True, "path": str(p), "kind": "rosedoc", "c": LOCAL_C, "connector": "This computer",
                    "p": str(pkg), "name": pkg.name, "local": True}
        if p.is_file() and p.suffix.lower() in (".md", ".markdown"):
            return {"ok": True, "path": str(p), "kind": "md", "c": LOCAL_C, "connector": "This computer",
                    "p": str(p), "name": p.name, "local": True}
        return {"ok": False, "error": "that file is not under any File Cabinet connector", "path": str(p)}
    row, root = best
    if pkg is not None:
        kind, target = "rosedoc", pkg
    elif p.is_file() and p.suffix.lower() in (".md", ".markdown"):
        kind, target = "md", p
    else:
        kind, target = "other", p
    return {"ok": True, "path": str(p), "kind": kind, "c": row["id"], "connector": row["name"],
            "p": target.relative_to(root).as_posix(), "name": target.name}


def normalize_raw(raw: str) -> str:
    """Desk paths: file:/// URLs, and Windows-style backslashes that do not exist as written on this PC."""
    raw = (raw or "").strip().strip('"').strip("'")
    if raw.lower().startswith("file:///"):
        raw = raw[8:]
        if os.name != "nt" and not raw.startswith("/"):
            raw = "/" + raw
        try:
            from urllib.parse import unquote
            raw = unquote(raw)
        except Exception:  # noqa: BLE001
            pass
    return raw


def local_package(c: str, rel: str) -> Path | None:
    """The roseDOC package a local handle (c=local, p=<absolute package path>) names, or None.
    Only a real .rosedoc folder (with rosedoc.yaml) or something inside one qualifies."""
    if (c or "") != LOCAL_C or not rel:
        return None
    try:
        p = Path(normalize_raw(rel)).expanduser()
        if not p.is_absolute():
            return None
        p = p.resolve()
    except (OSError, ValueError):
        return None
    if not p.exists():
        return None
    return package_of(p)


def local_root(pkg: Path) -> Path | None:
    """Note-chip root for a local package: the deepest configured connector holding it, else None
    (notes then live in the package's own cabinet.notes, as fileCAB reads an unconnected package)."""
    best = None
    for row in effective_connectors():
        try:
            root = Path(row["path"]).expanduser().resolve()
            pkg.resolve().relative_to(root)
        except (OSError, ValueError):
            continue
        if root.is_dir() and (best is None or len(root.parts) > len(best.parts)):
            best = root
    return best


def local_convert(rel: str) -> tuple[int, dict[str, Any]]:
    """File a loose local .md into <stem>.rosedoc beside it, the same files fileCAB's convert writes."""
    import secrets
    try:
        path = Path(normalize_raw(rel)).expanduser()
        if not path.is_absolute():
            return 400, {"ok": False, "error": "that path is not absolute"}
        path = path.resolve()
    except (OSError, ValueError):
        return 400, {"ok": False, "error": "bad path"}
    if not path.is_file() or path.suffix.lower() not in (".md", ".markdown"):
        return 400, {"ok": False, "error": "that file is not markdown"}
    if package_of(path) is not None:
        return 400, {"ok": False, "error": "that page is already a rosedoc"}
    try:
        if path.stat().st_size > 1_500_000:
            return 400, {"ok": False, "error": "that file is too large"}
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return 400, {"ok": False, "error": "could not read that file"}
    dest = path.parent / (path.stem + ".rosedoc")
    if dest.exists():
        return 400, {"ok": False, "error": "a rosedoc with that name is already here"}
    text = raw.replace("\r\n", "\n")
    title = path.stem.replace("_", " ").strip() or "Untitled"
    m = re.match(r"^---\n(.*?)\n---\n?", text, re.S)
    if m:
        t = re.search(r"^title:\s*(.+)$", m.group(1), re.M)
        if t:
            title = t.group(1).strip().strip('"').strip("'") or title
    else:
        h = re.search(r"^#\s+(.+)$", text, re.M)
        if h and text.lstrip().startswith("#"):
            title = h.group(1).strip() or title
    stamp = int(time.time())
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    page = "pg-" + "".join(secrets.choice(alphabet) for _ in range(9))
    marker = "\n".join(["rosedoc: 1", "crate: crate." + secrets.token_hex(8).upper(),
                        "title: " + json.dumps(title, ensure_ascii=False), "created: " + str(stamp),
                        'page_id: "' + page + '"', "order: 0", 'mark: ""', "updated: " + str(stamp),
                        "sku: cc.tfc", ""])
    meta = ("io:\n  fields: []\nab:\n  fields: []\ndx:\n  fields: []\n"
            "tps:\n  stamps:\n" f"    - {{ id: created-{stamp}, title: created, at: {stamp}, grain: day }}\n")
    try:
        dest.mkdir()
        (dest / "file.md").write_text(raw, encoding="utf-8", newline="\n")
        (dest / "rosedoc.yaml").write_text(marker, encoding="utf-8", newline="\n")
        (dest / "meta.yaml").write_text(meta, encoding="utf-8", newline="\n")
        (dest / "cu-tags.yaml").write_text("next: 1\nthoughts: []\n", encoding="utf-8", newline="\n")
        (dest / "cabinet.notes").write_text("", encoding="utf-8", newline="\n")
        path.unlink()
    except OSError:
        return 400, {"ok": False, "error": "could not make the rosedoc"}
    return 200, {"ok": True, "rel": str(dest), "name": dest.name, "local": True}


def _note_has_id(n: dict[str, Any], nid: str) -> bool:
    """Notes are stored with note_id (older rows may carry id); match either."""
    return str(n.get("note_id") or "") == nid or str(n.get("id") or "") == nid


def local_notes(pkg: Path, q: dict[str, str], body: dict[str, Any] | None, method: str) -> tuple[int, dict[str, Any]]:
    """Notes of a local package, read and written through the same cabinet library fileCAB uses."""
    if cabs_lib is None:
        return 500, {"ok": False, "error": "the cabinet library is not available"}
    root = local_root(pkg)
    cab = cabs_lib.read_cabinets(pkg, root)
    notes = list(cab.get("notes") or [])
    if method == "GET":
        nid = str(q.get("id") or "")
        if nid and q.get("_one"):
            for n in notes:
                if _note_has_id(n, nid):
                    return 200, {"ok": True, "note": n}
            return 404, {"ok": False, "error": "no such note"}
        return 200, {"ok": True, "count": len(notes), "notes": notes}
    body = body or {}
    nid = str(body.get("id") or q.get("id") or "")
    if body.get("delete"):
        keep = [n for n in notes if not _note_has_id(n, nid)]
        if len(keep) == len(notes):
            return 404, {"ok": False, "error": "no such note"}
        notes = keep
    elif nid:
        hit = False
        for i, n in enumerate(notes):
            if _note_has_id(n, nid):
                notes[i] = {**n, **{k: v for k, v in body.items() if k not in ("base_rev",)}}
                hit = True
        if not hit:
            return 404, {"ok": False, "error": "no such note"}
    else:
        notes.append({k: v for k, v in body.items() if k != "base_rev"})
    put: dict[str, Any] = {"notes": notes}
    if cab.get("notes_sig"):
        put["notes_sig"] = cab["notes_sig"]
    res = cabs_lib.write_cabinets(pkg, put, root)
    if not res.get("ok"):
        return (409 if res.get("stale") else 400), res
    saved = res.get("notes") or []
    return 200, {"ok": True, "count": len(saved), "notes": saved}


def local_route(method: str, rest: str, query: str, body: bytes | None) -> tuple[int, bytes] | None:
    """Serve /api/tfc/<route> straight from a local roseDOC when the request carries a local handle.
    Returns None when the request is for a fileCAB connector (normal pass-through)."""
    q = {k: v[0] for k, v in parse_qs(query).items()}
    if q.get("c", "") != LOCAL_C:
        return None
    route = rest.split("/")[0].split(".")[0]
    rel = q.get("p", "")

    def out(code: int, doc: dict[str, Any]) -> tuple[int, bytes]:
        return code, json.dumps(doc, ensure_ascii=False).encode("utf-8")

    if route == "health":
        return out(200, {"ok": True, "sku": SKU, "service": "cab", "local": True})
    if route == "convert" and method == "POST":
        return out(*local_convert(rel))
    pkg = local_package(LOCAL_C, rel)
    if pkg is None:
        return out(400, {"ok": False, "error": "that file is not a rosedoc on this machine"})
    if cabs_lib is None:
        return out(500, {"ok": False, "error": "the cabinet library is not available"})
    if route == "cabinets" and method == "GET":
        return out(200, cabs_lib.read_cabinets(pkg, local_root(pkg)))
    if route == "cabinets" and method == "PUT":
        try:
            doc = json.loads((body or b"{}").decode("utf-8"))
        except ValueError:
            return out(400, {"ok": False, "error": "bad json"})
        res = cabs_lib.write_cabinets(pkg, doc, local_root(pkg))
        return out(200 if res.get("ok") else (409 if res.get("stale") else 400), res)
    if route in ("note", "notes"):
        doc = None
        if method != "GET":
            try:
                doc = json.loads((body or b"{}").decode("utf-8"))
            except ValueError:
                return out(400, {"ok": False, "error": "bad json"})
        if rest.startswith("note") and not rest.startswith("notes") and method == "GET":
            q["_one"] = "1"
        return out(*local_notes(pkg, q, doc, method))
    return out(404, {"ok": False, "error": "not here"})


# ---------- wake tfc (SIDECAB_WAKE): the side dock needs it with no File Cabinet window open ----------

def _tfc_addr() -> tuple[str, int] | None:
    """Only ever start a tfc on this PC, on the port cc.cab talks to."""
    u = urlparse(TFC_URL)
    if u.scheme != "http" or (u.hostname or "") not in ("127.0.0.1", "localhost"):
        return None
    try:
        return "127.0.0.1", int(u.port or 80)
    except ValueError:
        return None


def _tfc_up(timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(TFC_URL + "/api/health", timeout=timeout) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def _refused(e: BaseException) -> bool:
    return isinstance(getattr(e, "reason", e), ConnectionRefusedError)


def wake_tfc() -> bool:
    """THE FILE CABINET refused the connection: start it quietly and wait for its health.
    Local only (127.0.0.1, no LAN file), one spawn per WAKE_GAP_S."""
    addr = _tfc_addr()
    if not TFC_AUTOSTART or addr is None or not (TFC_DIR / "server.py").is_file():
        return False
    with _WAKE:
        if _tfc_up():
            return True
        now = time.time()
        if now - _WOKE["at"] > WAKE_GAP_S:
            _WOKE["at"] = now
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith("TFC_")}
            env.update(TFC_HOST=addr[0], TFC_PORT=str(addr[1]))
            kw: dict[str, Any] = {"cwd": str(TFC_DIR), "env": env, "stdin": subprocess.DEVNULL,
                                  "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
            if sys.platform == "win32":
                kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
                    subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            else:
                kw["start_new_session"] = True
            try:
                subprocess.Popen([sys.executable, "server.py"], **kw)
            except OSError:
                return False
            _WOKE["spawns"] += 1
        end = time.time() + WAKE_S
        while time.time() < end:
            if _tfc_up():
                return True
            time.sleep(0.25)
    return False


# ---------- pass-through to tfc ----------

def _tfc_call(method: str, url: str, body: bytes | None) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, method=method)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def to_tfc(method: str, rest: str, query: str, body: bytes | None) -> tuple[int, bytes]:
    url = TFC_URL + "/api/" + rest + ("?" + query if query else "")
    try:
        return _tfc_call(method, url, body)
    except (urllib.error.URLError, OSError) as e:
        if _refused(e) and wake_tfc():  # refused = never reached, so one retry is safe for writes too
            try:
                return _tfc_call(method, url, body)
            except (urllib.error.URLError, OSError):
                pass
    return 502, json.dumps({"ok": False, "error": "THE FILE CABINET did not answer"}).encode("utf-8")


# DEVOPS_PORT 20261213: TPS events (the DevOps PIN EVENT shape: title, code, perspective, body, at) on this
# page, kept in the rosedoc's meta.yaml under tps.eras, under the same cabinet lock and meta_sig TFC uses.
# TFC's own saves only replace tps.stamps, so the eras key rides along untouched.
ERA_CODE = re.compile(r"[A-Z][A-Z0-9]{0,7}-\d{1,5}")
ERA_MAX = 200
ERA_BODY_MAX = 4000


def _era_line(raw: Any, limit: int) -> str:
    return " ".join(str(raw or "").replace("\r", " ").replace("\n", " ").split())[:limit]


def _era_code(raw: Any) -> str:
    s = str(raw or "").strip().upper().replace(" ", "").replace("_", "-").lstrip("^")
    return s if ERA_CODE.fullmatch(s) else ""


def _era_body(raw: Any) -> str:
    return str(raw or "").replace("\r\n", "\n").replace("\r", "\n").strip()[:ERA_BODY_MAX]


def eras_out(meta: Any) -> list[dict[str, Any]]:
    tps = meta.get("tps") if isinstance(meta, dict) else None
    rows = tps.get("eras") if isinstance(tps, dict) else None
    out: list[dict[str, Any]] = []
    for item in rows if isinstance(rows, list) else []:
        if not isinstance(item, dict):
            continue
        title = _era_line(item.get("title"), 120)
        if not title:
            continue
        try:
            at = int(item.get("at") or 0)
        except (TypeError, ValueError):
            at = 0
        out.append({"id": _era_line(item.get("id"), 80), "code": _era_code(item.get("code")), "title": title,
                    "perspective": _era_line(item.get("perspective"), 200), "body": _era_body(item.get("body")), "at": at})
    return out


def clean_eras(rows: Any, now: int) -> tuple[list[dict[str, Any]] | None, str]:
    if not isinstance(rows, list):
        return None, "events need a list"
    if len(rows) > ERA_MAX:
        return None, "too many events"
    out: list[dict[str, Any]] = []
    ids: set[str] = set()
    for item in rows:
        if not isinstance(item, dict):
            continue
        body = _era_body(item.get("body"))
        title = _era_line(item.get("title"), 120) or _era_line(body.split("\n", 1)[0], 80)
        if not title:
            return None, "need an event"
        raw_code = str(item.get("code") or "").strip()
        code = _era_code(raw_code)
        if raw_code and not code:
            return None, "an event code looks like EV-001"
        try:
            at = int(item.get("at") or 0)
        except (TypeError, ValueError):
            at = 0
        eid = _era_line(item.get("id"), 80)
        if not eid or eid in ids:
            eid = f"ev-{now}-{len(out) + 1}"
        ids.add(eid)
        out.append({"id": eid, "code": code, "title": title, "perspective": _era_line(item.get("perspective"), 200),
                    "body": body, "at": at if at > 0 else now})
    n = 0
    for row in out:
        if row["code"].startswith("EV-"):
            n = max(n, int(row["code"].split("-", 1)[1]))
    for row in out:
        if not row["code"]:
            n += 1
            row["code"] = f"EV-{n:03d}"
    return out, ""


def eras_doc(raw_path: str, body: dict[str, Any] | None) -> tuple[int, dict[str, Any]]:
    if cabs_lib is None:
        return 500, {"ok": False, "error": "the cabinet library is not available"}
    r = where(raw_path)
    pkg = package_of(Path(r["path"])) if r.get("ok") and r.get("kind") == "rosedoc" else None
    if pkg is None:
        return 400, {"ok": False, "error": "this isn't a rosedoc under a connector"}
    meta_path = pkg / cabs_lib.META
    if body is None:
        meta = cabs_lib.load_yaml(cabs_lib._read(meta_path)) or {}
        return 200, {"ok": True, "eras": eras_out(meta), "meta_sig": cabs_lib.file_sig(meta_path)}
    rows, err = clean_eras(body.get("eras"), int(time.time()))
    if rows is None:
        return 400, {"ok": False, "error": err}
    with cabs_lib.cabinet_lock(pkg):
        want = str(body.get("meta_sig") or "")
        if want and want != cabs_lib.file_sig(meta_path):
            return 409, {"ok": False, "stale": True, "error": "the cabinets changed since you opened them; reload the cabinets"}
        meta = cabs_lib.load_yaml(cabs_lib._read(meta_path)) or {}
        if not isinstance(meta, dict):
            meta = {}
        tps = meta.get("tps") if isinstance(meta.get("tps"), dict) else {}
        if rows:
            tps["eras"] = rows
        else:
            tps.pop("eras", None)
        if tps or "tps" in meta:
            meta["tps"] = tps
        ordered = {h: meta[h] for h in ("io", "cu", "ab", "dx", "tps") if h in meta}
        ordered.update({k: v for k, v in meta.items() if k not in ordered})
        cabs_lib._atomic(meta_path, cabs_lib.dump_yaml(ordered))
        return 200, {"ok": True, "eras": eras_out(meta), "meta_sig": cabs_lib.file_sig(meta_path)}


class Handler(BaseHTTPRequestHandler):
    server_version = "CAB/1"

    def log_message(self, fmt: str, *args: Any) -> None:
        pass

    def _send(self, code: int, raw: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, code: int, doc: dict[str, Any]) -> None:
        self._send(code, json.dumps(doc, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _pass(self, method: str) -> bool:
        u = urlparse(self.path)
        if not u.path.startswith("/api/tfc/"):
            return False
        rest = u.path[len("/api/tfc/"):]
        if rest.split("/")[0].split(".")[0] not in PASS:
            self._json(404, {"ok": False, "error": "not here"})
            return True
        body = None
        if method != "GET":
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                self._json(413, {"ok": False, "error": "too large"})
                return True
            body = self.rfile.read(n) if n else b"{}"
        local = local_route(method, rest, u.query, body)
        if local is not None:  # SIDECAB_LOCAL 20261228: a roseDOC no fileCAB connector covers
            code, raw = local
        else:
            code, raw = to_tfc(method, rest, u.query, body)
        if method == "PUT" and code == 200 and rest.split(".")[0] == "cabinets" and suggest_lib is not None:
            try:  # WWW_HOUSES 20261213: remember the labels and values she filed (never blocks the save)
                suggest_lib.remember_cabinets(json.loads((body or b"{}").decode("utf-8")))
            except Exception:  # noqa: BLE001
                pass
        self._send(code, raw, "application/json; charset=utf-8")
        return True

    def do_GET(self) -> None:
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in STATIC:
                f = HERE / STATIC[u.path]
                ctype = (mimetypes.guess_type(f.name)[0] or "text/plain") + "; charset=utf-8"
                return self._send(200, f.read_bytes(), ctype)
            if u.path == "/api/health":
                return self._json(200, {"ok": True, "sku": SKU, "service": "cab"})
            if u.path == "/api/where":
                r = where(q.get("path", ""))
                return self._json(200 if r["ok"] else 400, r)
            if u.path == "/api/suggest":  # WWW_HOUSES 20261213: per-house label/value memory, seeded from the user's cards
                if suggest_lib is None:
                    return self._json(200, {"ok": False, "error": "suggestion memory not available"})
                roots = [str(r.get("path") or "") for r in connectors() if r.get("path")]
                return self._json(200, {"ok": True, "houses": suggest_lib.get(roots)})
            if u.path == "/api/helper/status":
                return self._json(200, helper.status())
            if u.path == "/api/eras":
                code, doc = eras_doc(q.get("path", ""), None)
                return self._json(code, doc)
            if u.path == "/api/crate-index":  # CAB_LINKS 20261213
                return self._json(200, crate_index_doc())
            if u.path == "/api/crate-peek":  # CAB_PEEK 20261213
                return self._json(200, crate_peek_doc(q.get("crate", "")))
            if self._pass("GET"):
                return
            return self._json(404, {"ok": False, "error": "not here"})
        except Exception as e:  # noqa: BLE001
            return self._json(500, {"ok": False, "error": type(e).__name__})

    def _helper(self) -> None:
        """WORDHELPER: {message, path, house, cabinet} -> proposed add-only ops. Never writes."""
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            return self._json(413, {"ok": False, "error": "too large"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._json(400, {"ok": False, "error": "bad json"})
        if not isinstance(body, dict):
            return self._json(400, {"ok": False, "error": "bad json"})
        pkg = None
        r = where(str(body.get("path") or ""))
        if r.get("ok") and r.get("kind") == "rosedoc":
            pkg = package_of(Path(r["path"]))
        code, doc = helper.handle(body, pkg)
        return self._json(code, doc)

    def _local_request(self) -> bool:
        """ASKCLAUDE: the chat spends the user's credits, so only this page on loopback may call it (no other site, no rebinding)."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        origin = self.headers.get("Origin")
        ok_origin = origin is None or (urlparse(origin).hostname or "").lower() in ("127.0.0.1", "localhost")
        return host in ("127.0.0.1", "localhost") and ok_origin

    def _helper_chat(self) -> None:
        """ASK: {messages, cabinet, name, path, model, provider} -> Claude's or Grok's reply. Never writes."""
        if not self._local_request():
            return self._json(403, {"ok": False, "error": "not from here"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            return self._json(413, {"ok": False, "error": "too large"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._json(400, {"ok": False, "error": "bad json"})
        if not isinstance(body, dict):
            return self._json(400, {"ok": False, "error": "bad json"})
        pkg = None
        r = where(str(body.get("path") or ""))
        if r.get("ok") and r.get("kind") == "rosedoc":
            pkg = package_of(Path(r["path"]))
        if pkg is not None and r.get("local"):
            fetch = (lambda: cabs_lib.read_cabinets(pkg, local_root(pkg))) if cabs_lib is not None else None
        else:
            fetch = (lambda: tfc_cabinet(r["c"], r["p"])) if pkg is not None else None
        code, doc = helper.handle_chat(body, pkg, fetch)
        return self._json(code, doc)

    def _helper_file(self) -> None:
        """FILING: {path, sig, ops} -> backup, hash check, add-only save of the ticked rows through tfc."""
        if not self._local_request():
            return self._json(403, {"ok": False, "error": "not from here"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            return self._json(413, {"ok": False, "error": "too large"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._json(400, {"ok": False, "error": "bad json"})
        ops = body.get("ops") if isinstance(body, dict) else None
        if not isinstance(ops, list) or not ops or len(ops) > helper.MAX_ITEMS:
            return self._json(400, {"ok": False, "error": "tick at least one row"})
        r = where(str(body.get("path") or ""))
        pkg = package_of(Path(r["path"])) if r.get("ok") and r.get("kind") == "rosedoc" else None
        if pkg is None:
            return self._json(400, {"ok": False, "error": "this isn't a rosedoc under a connector"})
        with _FILE_LOCK:
            sig = str(body.get("sig") or "")
            if not sig or helper.doc_sig(pkg) != sig:
                return self._json(409, {"ok": False, "stale": True,
                                        "error": "this page's cabinet changed after Claude's proposal, so nothing was filed. Ask Claude again."})
            is_local = bool(r.get("local")) and cabs_lib is not None
            fresh = cabs_lib.read_cabinets(pkg, local_root(pkg)) if is_local else tfc_cabinet(r["c"], r["p"])
            if fresh is None:
                return self._json(502, {"ok": False, "error": "THE FILE CABINET did not answer, so nothing was filed"})
            put, done, skipped = helper.apply_ops(fresh, [o for o in ops if isinstance(o, dict)], int(time.time()))
            if not done:
                return self._json(200, {"ok": True, "filed": 0, "skipped": skipped, "cabinet": fresh, "backup": ""})
            try:
                bak = backup_rosedoc(pkg)
            except OSError as e:
                return self._json(500, {"ok": False, "error": f"couldn't make the backup, so nothing was filed ({e})"})
            if helper.doc_sig(pkg) != sig:  # changed while the backup was made
                return self._json(409, {"ok": False, "stale": True, "backup": str(bak),
                                        "error": "this page's cabinet changed during filing, so nothing was filed. Ask Claude again."})
            if is_local:
                out = cabs_lib.write_cabinets(pkg, put, local_root(pkg))
                code = 200 if out.get("ok") else (409 if out.get("stale") else 400)
            else:
                from urllib.parse import urlencode
                code, raw = to_tfc("PUT", "cabinets", urlencode({"c": r["c"], "p": r["p"]}), json.dumps(put).encode("utf-8"))
                try:
                    out = json.loads(raw.decode("utf-8"))
                except ValueError:
                    out = {"ok": False, "error": "bad reply from THE FILE CABINET"}
        if code != 200 or not out.get("ok"):
            return self._json(409 if out.get("stale") else 502,
                              {"ok": False, "stale": bool(out.get("stale")), "backup": str(bak),
                               "error": (out.get("error") or "THE FILE CABINET refused the save") + "; nothing was filed"})
        return self._json(200, {"ok": True, "filed": len(done), "done": done, "skipped": skipped, "backup": str(bak),
                                "cabinet": out})

    def _helper_log(self) -> None:
        """cab-helper log: one JSONL line per Apply (what she actually applied). Ids only, never page text."""
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            return self._json(413, {"ok": False, "error": "too large"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._json(400, {"ok": False, "error": "bad json"})
        code, doc = helper.log_training(body)
        return self._json(code, doc)

    def do_POST(self) -> None:
        try:
            if urlparse(self.path).path == "/api/helper":
                return self._helper()
            if urlparse(self.path).path == "/api/helper/log":
                return self._helper_log()
            if urlparse(self.path).path == "/api/helper/chat":
                return self._helper_chat()
            if urlparse(self.path).path == "/api/helper/file":
                return self._helper_file()
            if not self._pass("POST"):
                self._json(404, {"ok": False, "error": "not here"})
        except Exception as e:  # noqa: BLE001
            self._json(500, {"ok": False, "error": type(e).__name__})

    def _eras_put(self) -> None:
        if not self._local_request():
            return self._json(403, {"ok": False, "error": "not from here"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            return self._json(413, {"ok": False, "error": "too large"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._json(400, {"ok": False, "error": "bad json"})
        if not isinstance(body, dict):
            return self._json(400, {"ok": False, "error": "bad json"})
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        code, doc = eras_doc(q.get("path", ""), body)
        return self._json(code, doc)

    def do_PUT(self) -> None:
        try:
            if urlparse(self.path).path == "/api/eras":
                return self._eras_put()
            if not self._pass("PUT"):
                self._json(404, {"ok": False, "error": "not here"})
        except Exception as e:  # noqa: BLE001
            self._json(500, {"ok": False, "error": type(e).__name__})


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"CAB - {SKU} - http://{HOST}:{PORT}/", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
