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
from contextlib import contextmanager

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
# An older shared library must not bring back lossy card saves. Keep its shared
# connections and folders, but load the safe cabinet writer shipped with sideCAB.
def _prefer_safe_cabs() -> None:
    import importlib.util
    try:
        spec = importlib.util.find_spec("rosedoc_cabs")
    except (ImportError, ValueError):
        spec = None
    if spec is None or not spec.origin:
        return
    chosen = Path(spec.origin).resolve().parent
    if chosen == _BUNDLED_CABS.resolve():
        return
    source = Path(spec.origin).read_text(encoding="utf-8", errors="replace")
    if (chosen / "cabinet_yaml.py").is_file() and "\nimport cabinet_yaml" in source:
        return
    # Pin shared configuration modules before loading the bundled cabinet writer.
    import connections  # noqa: F401
    try:
        import cab_suggest  # noqa: F401
    except Exception:
        pass
    saved = list(sys.path)
    try:
        sys.path[:0] = [str(_BUNDLED_CABS), str(_BUNDLED_CABS / "vendor")]
        for name in ("chipstore", "cabinet_yaml", "notechips", "rosedoc_cabs"):
            sys.modules.pop(name, None)
            __import__(name)
    finally:
        sys.path[:] = saved


_safe_cabs_error = False
try:
    _prefer_safe_cabs()
except Exception:
    _safe_cabs_error = True
import connections as conn_lib  # noqa: E402  the shared connections list (read-only here)
try:
    import rosedoc_cabs as cabs_lib  # noqa: E402  DEVOPS_PORT 20261213: TPS events live in meta.yaml tps.eras
except Exception:  # noqa: BLE001
    cabs_lib = None
if _safe_cabs_error:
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
    text = raw.lstrip("\ufeff").replace("\r\n", "\n")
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
        (dest / "file.md").write_bytes(path.read_bytes())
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


def old_note_refusal(note: dict[str, Any] | None = None) -> dict[str, Any]:
    title = str((note or {}).get("title") or "")
    which = f'"{title}" is an old note and is read-only' if title else "that old note is read-only"
    return {"ok": False, "refused": True, "read_only": True,
            "error": f"sideCAB can't change or delete this note: {which}. Nothing was saved."}


def _ids(n: dict[str, Any]) -> set[str]:
    return {str(n[k]) for k in ("id", "note_id") if n.get(k) not in (None, "")}


def old_notes_for(pkg: Path, root: Path | None, hidden: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if root is None or cabs_lib is None or not cabs_lib.notechips.is_migrated(root):
        return [], []
    with connected_notes():
        current = cabs_lib.read_cabinets(pkg, root).get("notes") or []
        old = [n for n in current if isinstance(n, dict) and n.get("old")]
        live = [n for n in current if isinstance(n, dict) and not n.get("old")]
        if hidden and hasattr(cabs_lib, "_display_notes") and hasattr(cabs_lib, "_read"):
            live_ids = set().union(*[_ids(n) for n in live]) if live else set()
            known = set().union(*[_ids(n) for n in old]) if old else set()
            for n in cabs_lib._display_notes(cabs_lib._read(pkg / "cabinet.notes")):
                if not isinstance(n, dict):
                    continue
                ids = _ids(n)
                if ids and not (ids & live_ids) and not (ids & known):
                    old.append({**n, "old": True, "_hidden": True})
                    known |= ids
        return old, live


def find_old_note(pkg: Path, root: Path | None, *requests: dict[str, Any]) -> dict[str, Any] | None:
    if root is None:
        return None
    refs: set[str] = set()
    for req in requests:
        if isinstance(req, dict):
            refs |= _ids(req)
    if not refs:
        return None
    old, live = old_notes_for(pkg, root, hidden=True)
    for n in old:
        if refs & _ids(n):
            return n
    return None


def old_note_list_refusal(pkg: Path, root: Path | None, body: Any) -> dict[str, Any] | None:
    if root is None or not isinstance(body, dict) or "notes" not in body:
        return None
    rows = body.get("notes")
    old, live = old_notes_for(pkg, root, hidden=True)
    if not isinstance(rows, list):
        visible = [n for n in old if not n.get("_hidden")]
        return old_note_refusal(visible[0]) if visible else None
    seen: set[int] = set()
    for item in rows:
        if not isinstance(item, dict):
            continue
        ids = _ids(item)
        matches = [i for i, n in enumerate(old) if ids & _ids(n)]
        if not matches:
            if item.get("old") or str(item.get("id") or "").startswith("old-"):
                return old_note_refusal(item)
            continue
        i = matches[0]
        n = old[i]
        original = {k: v for k, v in n.items() if k != "_hidden"}
        if len(matches) != 1 or i in seen or item != original:
            return old_note_refusal(n)
        seen.add(i)
    for i, n in enumerate(old):
        if not n.get("_hidden") and i not in seen:
            return old_note_refusal(n)
    return None


def side_wording(doc: Any) -> Any:
    """Name sideCAB in refusal messages, including those from a shared cabinet library.
    Only message fields change; the card's own text stays as written."""
    if isinstance(doc, list):
        return [side_wording(x) for x in doc]
    if not isinstance(doc, dict):
        return doc
    out = dict(doc)
    for k, v in doc.items():
        if k in ("error", "note_warnings", "warnings"):
            if isinstance(v, str):
                out[k] = v.replace("datBOX can't safely change ", "sideCAB can't safely change ")
            elif isinstance(v, list):
                out[k] = [x.replace("datBOX can't safely change ", "sideCAB can't safely change ")
                          if isinstance(x, str) else x for x in v]
        elif k in ("cabinet", "stashes") and isinstance(v, (dict, list)):
            out[k] = side_wording(v)
    return out


def local_notes(pkg: Path, q: dict[str, str], body: dict[str, Any] | None, method: str) -> tuple[int, dict[str, Any]]:
    """Notes of a local package, read and written through the same cabinet library fileCAB uses."""
    if cabs_lib is None:
        return 500, {"ok": False, "error": "the cabinet library is not available"}
    root = local_root(pkg)
    cab = cabs_lib.read_cabinets(pkg, root)
    notes = list(cab.get("notes") or [])
    if method != "GET":
        old_hit = find_old_note(pkg, root, body or {}, {k: q[k] for k in ("id", "note_id") if k in q})
        if old_hit is not None:
            return 400, old_note_refusal(old_hit)
        if isinstance(body, dict) and body.get("old"):
            return 400, old_note_refusal(body)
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
    if pkg is None or private_package(pkg) or private_path(Path(normalize_raw(rel)).expanduser()):
        return encode_doc(400, {"ok": False, "error": "that file is not a rosedoc on this machine"})
    if cabs_lib is None:
        return out(500, {"ok": False, "error": "the cabinet library is not available"})
    if route == "cabinets" and method == "GET":
        return out(200, cabs_lib.read_cabinets(pkg, local_root(pkg)))
    if route == "cabinets" and method == "PUT":
        try:
            doc = json.loads((body or b"{}").decode("utf-8"))
        except ValueError:
            return out(400, {"ok": False, "error": "bad json"})
        refused = old_note_list_refusal(pkg, local_root(pkg), doc)
        if refused:
            return out(400, refused)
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


# ---------- connector-backed cards: fileCAB checks access, sideCAB saves safely ----------

def is_clasped(path: Path) -> bool:
    parts = [str(x).casefold().rstrip(". ") for x in path.parts]
    return any(parts[i] == "clasped" and parts[i - 1].endswith(".rosedoc") for i in range(1, len(parts)))


def private_path(path: Path) -> bool:
    try:
        return is_clasped(path.absolute()) or is_clasped(path.resolve())
    except (OSError, RuntimeError):
        return True


def private_package(pkg: Path) -> bool:
    """A diary night itself is readable; its clasped folder is not."""
    if private_path(pkg):
        return True
    for name in ("rosedoc.yaml", "meta.yaml", "cu-tags.yaml", "cabinet.notes", "notes", ".cabinet.lock"):
        child = pkg / name
        if child.is_symlink() and private_path(child):
            return True
        if child.is_dir():
            try:
                if private_path(child.resolve()):
                    return True
            except OSError:
                return True
    return False


def connector_rows() -> list[dict[str, Any]]:
    """fileCAB's own read-only list, including folders it offers automatically."""
    code, raw = to_tfc("GET", "connectors", "", None)
    if code == 200:
        try:
            doc = json.loads(raw.decode("utf-8"))
            rows = doc.get("connectors") if isinstance(doc, dict) else None
            if isinstance(rows, list):
                return [r for r in rows if isinstance(r, dict) and r.get("id") and r.get("path")]
        except (ValueError, UnicodeDecodeError):
            pass
    return effective_connectors()


def connector_target(cid: str, rel: str, rows: list[dict[str, Any]]) -> tuple[Path | None, Path | None]:
    row = next((r for r in rows if str(r.get("id") or "") == cid.strip()), None)
    if row is None:
        return None, None
    try:
        root = Path(str(row["path"])).expanduser().resolve()
    except (OSError, ValueError):
        return None, None
    if not root.is_dir() or private_path(root):
        return None, None
    cleaned = (rel or "").replace("\\", "/").strip().lstrip("/")
    parts = [x for x in cleaned.split("/") if x not in ("", ".")]
    if any(x == ".." or ":" in x for x in parts):
        return root, None
    target = root.joinpath(*parts)
    if private_path(target):
        return root, None
    try:
        target = target.resolve()
        target.relative_to(root)
    except (OSError, ValueError):
        return root, None
    return root, target


def deepest_root(pkg: Path, rows: list[dict[str, Any]]) -> Path | None:
    best = None
    for row in rows:
        try:
            root = Path(str(row["path"])).expanduser().resolve()
            pkg.resolve().relative_to(root)
        except (OSError, ValueError):
            continue
        if not root.is_dir() or private_path(root):
            continue
        if best is None or len(root.parts) > len(best.parts):
            best = root
    return best


def tfc_is_loopback() -> bool:
    return urlparse(TFC_URL).hostname in ("127.0.0.1", "localhost", "::1")


_CONNECT = threading.local()


@contextmanager
def connected_notes():
    """Use the same master-note folder that fileCAB uses for connected cards."""
    nc = cabs_lib.notechips
    ctx = getattr(nc, "_sidecab_context", None)
    previous = getattr(ctx, "folder", None) if ctx is not None else None
    if ctx is not None:
        store = TFC_DIR.parents[1] / "store" if len(TFC_DIR.parents) > 1 else None
        ctx.folder = store if store is not None and (TFC_DIR / "server.py").is_file() else None
    try:
        yield
    finally:
        if ctx is not None:
            ctx.folder = previous


def encode_doc(code: int, doc: dict[str, Any]) -> tuple[int, bytes]:
    return code, json.dumps(doc, ensure_ascii=False).encode("utf-8")


def connected_package(cid: str, rel: str):
    rows = connector_rows()
    root, target = connector_target(cid, rel, rows)
    if root is None or target is None:
        return None, None
    pkg = None
    for c in (target, *target.parents):
        if (c / "rosedoc.yaml").is_file() and c.is_dir():
            # Picture packages use a configurable suffix; accept any direct package
            # only when it is the requested folder, otherwise require .rosedoc.
            if c.name.lower().endswith(".rosedoc") or c == target or c == target.parent:
                pkg = c
                break
        if c == root:
            break
    if pkg is None:
        return None, None
    try:
        pkg.resolve().relative_to(root)
    except ValueError:
        return None, None
    return pkg, deepest_root(pkg, rows) or root


def restore_converted_format(original: bytes, converted: Path) -> None:
    """Keep a filed page's BOM, CRLF line endings and missing final newline."""
    if not converted.is_file():
        return
    try:
        old = original.decode("utf-8")
        new = converted.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return
    if new.endswith("\n") and old and not old.endswith(("\n", "\r")):
        body = old.lstrip("\ufeff").replace("\r\n", "\n")
        if body.startswith("---\n"):
            end = body.find("\n---\n", 4)
            rest = body[end + 5:] if end >= 0 else body
        else:
            rest = body
        if rest.strip():
            new = new[:-2] if new.endswith("\r\n") else new[:-1]
    if "\r\n" in old and old.count("\r\n") == old.count("\n") and "\r" not in old.replace("\r\n", ""):
        new = new.replace("\r\n", "\n").replace("\n", "\r\n")
    if old.startswith("\ufeff") and not new.startswith("\ufeff"):
        new = "\ufeff" + new
    converted.write_bytes(new.encode("utf-8"))


def connected_convert(cid: str, rel: str, query: str, body: bytes | None) -> tuple[int, bytes]:
    if not tfc_is_loopback():
        return encode_doc(400, {"ok": False, "error": "sideCAB can only file pages on this computer safely"})
    rows = connector_rows()
    root, target = connector_target(cid, rel, rows)
    original = None
    if target is not None and target.is_file():
        try:
            original = target.read_bytes()
        except OSError:
            return encode_doc(400, {"ok": False, "error": "could not read that file"})
    # fileCAB still performs its own conversion and checks protected folders.
    code, raw = to_tfc("POST", "convert", query, body)
    if code == 200 and original is not None and root is not None:
        try:
            doc = json.loads(raw.decode("utf-8"))
            if doc.get("ok"):
                out_root, dest = connector_target(cid, str(doc.get("rel") or ""), rows)
                if dest is not None:
                    restore_converted_format(original, dest / "file.md")
        except (ValueError, OSError, AttributeError):
            return encode_doc(500, {"ok": False, "error": "the page was filed, but its original formatting could not be restored"})
    return code, raw


def connected_route(method: str, rest: str, query: str, body: bytes | None) -> tuple[int, bytes] | None:
    """Connector handles keep going through fileCAB for access checks. The cabinet
    itself is then read and written by sideCAB's safe library, even when the
    installed fileCAB still has the older writer."""
    q = {k: v[0] for k, v in parse_qs(query).items()}
    route = rest.split("/")[0].split(".")[0]
    if route == "health":
        return None
    cid, rel = q.get("c", ""), q.get("p", "")
    if route == "convert":
        if method == "POST":
            return connected_convert(cid, rel, query, body)
        return None
    if cabs_lib is None:
        return encode_doc(500, {"ok": False, "error": "the cabinet library is not available"})
    if not tfc_is_loopback():
        if method == "GET":
            return None
        return encode_doc(502, {"ok": False, "error": "sideCAB couldn't save safely to that File Cabinet. Nothing was saved."})

    doc = None
    if method != "GET":
        try:
            doc = json.loads((body or b"{}").decode("utf-8"))
        except ValueError:
            return encode_doc(400, {"ok": False, "error": "bad json"})
        if not isinstance(doc, dict):
            return encode_doc(400, {"ok": False, "error": "nothing to save"})

    if not cid and doc:
        cid = str(doc.get("c") or "")
        rel = str(doc.get("p") or "")
    if not cid:
        return encode_doc(400, {"ok": False, "error": "open the card to save its cabinet; nothing was saved"})

    access_q = urlencode({"c": cid, "p": rel})
    code, raw = to_tfc("GET", "cabinets", access_q, None)
    if code != 200:
        return code, raw
    try:
        allowed = json.loads(raw.decode("utf-8"))
    except ValueError:
        allowed = None
    if not isinstance(allowed, dict) or not allowed.get("ok"):
        return encode_doc(400, allowed if isinstance(allowed, dict) else
                          {"ok": False, "error": "THE FILE CABINET did not answer"})

    pkg, root = connected_package(cid, rel)
    if pkg is None or private_package(pkg):
        return encode_doc(400, {"ok": False, "error": "sideCAB couldn't safely open that card on this computer. Nothing was saved."})

    with connected_notes():
        if route == "cabinets" and method == "GET":
            return encode_doc(200, cabs_lib.read_cabinets(pkg, root))
        if route == "cabinets" and method == "PUT":
            refused = old_note_list_refusal(pkg, root, doc)
            if refused:
                return encode_doc(400, refused)
            res = cabs_lib.write_cabinets(pkg, doc, root)
            return encode_doc(200 if res.get("ok") else (409 if res.get("stale") else 400), res)
        if route in ("note", "notes"):
            if method == "GET" and rest in ("notes", "notes.json", "notes.md", "notes/bin"):
                nq = {**q, "c": LOCAL_C, "p": str(pkg)}
                # Markdown and bin views remain read-only fileCAB reports.
                if rest != "notes" and rest != "notes.json":
                    return to_tfc(method, rest, query, body)
            if rest == "notes/migrate":
                return encode_doc(400, {"ok": False, "error": "sideCAB doesn't move notes between folders"})
            if rest == "note/resolve" and method == "POST":
                nc = cabs_lib.notechips
                merged = {**q, **(doc or {})}
                try:
                    got = nc.resolve(root, pkg, nc.cs.to_id(str(merged.get("id") or "")), str(merged.get("keep") or ""))
                    return encode_doc(200, {"ok": True, **got})
                except (KeyError, ValueError) as e:
                    return encode_doc(400, {"ok": False, "error": str(e).strip("'")})
            if rest.startswith("note") and not rest.startswith("notes") and method == "GET":
                q["_one"] = "1"
            if doc is not None and cabs_lib.notechips.is_migrated(root):
                old_hit = find_old_note(pkg, root, doc, {k: q[k] for k in ("id", "note_id") if k in q})
                if old_hit is not None:
                    return encode_doc(400, old_note_refusal(old_hit))
                if doc.get("old"):
                    return encode_doc(400, old_note_refusal(doc))
                nc = cabs_lib.notechips
                merged = {**q, **doc}
                nid = str(merged.get("id") or "")
                if nid:
                    # Existing local-style callers may address a chip by note_id.
                    rows = cabs_lib.read_cabinets(pkg, root).get("notes") or []
                    hit = next((n for n in rows if _note_has_id(n, nid)), None)
                    if hit is None:
                        return encode_doc(404, {"ok": False, "error": "no such note"})
                    chip = str(hit.get("id") or "")
                else:
                    chip = ""
                try:
                    if merged.get("delete"):
                        if not chip:
                            return encode_doc(404, {"ok": False, "error": "no such note"})
                        nc.drop(root, pkg, nc.cs.to_id(chip))
                        rows = cabs_lib.read_cabinets(pkg, root).get("notes") or []
                        return encode_doc(200, {"ok": True, "dropped": nid, "count": len(rows), "notes": rows})
                    base = merged.get("base_rev")
                    if chip and base in (None, ""):
                        return encode_doc(400, {"ok": False, "error": "send base_rev when updating a note"})
                    clean = {k: v for k, v in doc.items() if k not in ("base_rev", "c", "p", "path")}
                    if chip:
                        existing = next(n for n in rows if str(n.get("id") or "") == chip)
                        clean = {**existing, **clean, "id": chip}
                    n = nc.save(root, pkg, clean, int(base) if str(base or "").isdigit() else None)
                    rows = cabs_lib.read_cabinets(pkg, root).get("notes") or []
                    return encode_doc(200, {"ok": True, "note": nc.public(n, pkg), "count": len(rows), "notes": rows})
                except nc.Stale as e:
                    return encode_doc(409, {"ok": False, "stale": True, "error": f"stale: {e}; reload and try again"})
                except (KeyError, ValueError) as e:
                    return encode_doc(400, {"ok": False, "error": str(e).strip("'")})
            return encode_doc(*local_notes(pkg, q, doc, method))
    return encode_doc(404, {"ok": False, "error": "not here"})


def connected_cabinet(c: str, p: str) -> dict[str, Any] | None:
    routed = connected_route("GET", "cabinets", urlencode({"c": c, "p": p}), None)
    if routed is None:
        return tfc_cabinet(c, p)
    code, raw = routed
    try:
        doc = json.loads(raw.decode("utf-8"))
    except ValueError:
        return None
    return doc if code == 200 and isinstance(doc, dict) and doc.get("ok") else None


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
    import copy
    if cabs_lib is None:
        return 500, {"ok": False, "error": "the cabinet library is not available"}
    r = where(raw_path)
    pkg = package_of(Path(r["path"])) if r.get("ok") and r.get("kind") == "rosedoc" else None
    if pkg is None or private_package(pkg):
        return 400, {"ok": False, "error": "this isn't a rosedoc under a connector"}
    meta_path = pkg / cabs_lib.META
    if body is None:
        meta = cabs_lib.load_yaml(cabs_lib._read(meta_path)) or {}
        return 200, {"ok": True, "eras": eras_out(meta), "meta_sig": cabs_lib.file_sig(meta_path)}
    rows, err = clean_eras(body.get("eras"), int(time.time()))
    if rows is None:
        return 400, {"ok": False, "error": err}
    unsafe = cabs_lib.cabinet_yaml.UnsafeFile
    try:
        with cabs_lib.cabinet_lock(pkg):
            want = str(body.get("meta_sig") or "")
            if want and want != cabs_lib.file_sig(meta_path):
                return 409, {"ok": False, "stale": True, "error": "the cabinets changed since you opened them; reload the cabinets"}
            raw, meta = cabs_lib._read_for_write(pkg, cabs_lib.META)
            updated = copy.deepcopy(meta)
            stored_tps = updated.get("tps")
            if isinstance(stored_tps, list):
                # Diary-style lists hold stamps directly. Event writes need a mapping;
                # don't restructure that list.
                return 400, {"ok": False, "refused": True,
                             "error": "This card keeps a different stamp layout. Nothing was saved; your text is still here."}
            if stored_tps is not None and not isinstance(stored_tps, dict):
                return 400, {"ok": False, "refused": True, "error": "This card's stamps can't be changed safely. Nothing was saved."}
            tps = stored_tps if isinstance(stored_tps, dict) else {}
            stored = tps.get("eras")
            if stored is not None and not isinstance(stored, list):
                return 400, {"ok": False, "refused": True, "error": "This card's events can't be changed safely. Nothing was saved."}
            stored = stored or []

            visible = []
            for i, item in enumerate(stored):
                view = eras_out({"tps": {"eras": [item]}})
                if view:
                    visible.append((i, item, view[0]))
            used: set[int] = set()
            combined: list[tuple[int | None, Any]] = []
            incoming = [x for x in body.get("eras") or [] if isinstance(x, dict)]
            for n, row in enumerate(rows):
                sent = incoming[n] if n < len(incoming) else {}
                eid = str(sent.get("id") or "")
                match = None
                if eid:
                    match = next(((i, item, view) for i, item, view in visible
                                  if i not in used and view["id"] == _era_line(eid, 80)), None)
                elif n < len(visible):
                    # Older callers send every event; match an unchanged id-less event by content.
                    i, item, view = visible[n]
                    if i not in used and not view["id"] and all(
                            str(sent.get(k) or "") == str(view.get(k) or "") for k in ("title", "code", "perspective", "body")):
                        match = (i, item, view)
                if match is None:
                    combined.append((None, row))
                    continue
                i, item, view = match
                used.add(i)
                kept = copy.deepcopy(item)
                for key in ("title", "code", "perspective", "body"):
                    if key in sent and _era_same(key, sent.get(key), view.get(key)):
                        continue
                    if key == "code" and not str(sent.get("code") or "").strip() and view.get("code") == "":
                        continue
                    if row[key] != view[key]:
                        kept[key] = row[key]
                # Changing one event must not assign new codes or dates to untouched events.
                if not view["id"] or "id" not in kept:
                    pass
                combined.append((i, kept))

            # Keep entries the window never displayed (and their positions).
            merged: list[Any] = []
            visible_ids = {i for i, _, _ in visible}
            queue = list(combined)
            # Preserve original ordering around hidden entries.
            remaining_existing = {i: value for i, value in combined if i is not None}
            result = []
            # If the caller reordered events, follow the caller's order.
            order_before = [i for i, _, _ in visible if i in used]
            order_after = [i for i, _ in combined if i is not None]
            if order_before == order_after:
                for i, item in enumerate(stored):
                    if i not in visible_ids:
                        result.append(copy.deepcopy(item))
                    elif i in remaining_existing:
                        result.append(remaining_existing[i])
                result.extend(value for i, value in combined if i is None)
            else:
                result = [value for _, value in combined]
                for i, item in enumerate(stored):
                    if i not in visible_ids:
                        result.insert(min(i, len(result)), copy.deepcopy(item))
            if result:
                tps["eras"] = result
            elif "eras" in tps:
                if stored:
                    tps.pop("eras", None)
            if tps or "tps" in updated:
                updated["tps"] = tps
            if not cabs_lib.cabinet_yaml.equal(meta, updated):
                text = cabs_lib.cabinet_yaml.rewrite(raw, updated)
                cabs_lib._atomic(meta_path, cabs_lib._exact(text, raw))
            return 200, {"ok": True, "eras": eras_out(updated), "meta_sig": cabs_lib.file_sig(meta_path)}
    except unsafe as e:
        return 400, {"ok": False, "refused": True, "error": str(e)}
    except TimeoutError as e:
        return 409, {"ok": False, "stale": True, "error": str(e)}


def _era_same(key: str, sent: Any, view: Any) -> bool:
    if key == "body":
        return _era_body(sent) == view
    if key == "code":
        return _era_code(sent) == view if str(sent or "").strip() else not view
    limit = {"title": 120, "perspective": 200}.get(key, 200)
    return _era_line(sent, limit) == view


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
        self._send(code, json.dumps(side_wording(doc), ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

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
        if local is None:
            local = connected_route(method, rest, u.query, body)
        if local is not None:  # SIDECAB_LOCAL 20261228: a roseDOC no fileCAB connector covers
            code, raw = local
        else:
            code, raw = to_tfc(method, rest, u.query, body)
        if method == "PUT" and code == 200 and rest.split(".")[0] == "cabinets" and suggest_lib is not None:
            try:  # WWW_HOUSES 20261213: remember the labels and values she filed (never blocks the save)
                suggest_lib.remember_cabinets(json.loads((body or b"{}").decode("utf-8")))
            except Exception:  # noqa: BLE001
                pass
        if b"datBOX can't safely change " in raw:
            try:
                raw = json.dumps(side_wording(json.loads(raw.decode("utf-8"))), ensure_ascii=False).encode("utf-8")
            except ValueError:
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
            fetch = (lambda: connected_cabinet(r["c"], r["p"])) if pkg is not None else None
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
            fresh = cabs_lib.read_cabinets(pkg, local_root(pkg)) if is_local else connected_cabinet(r["c"], r["p"])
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
                routed = connected_route("PUT", "cabinets", urlencode({"c": r["c"], "p": r["p"]}), json.dumps(put).encode("utf-8"))
                code, raw = routed if routed is not None else (404, b'{"ok": false}')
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
