<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/banner/sidecab-banner-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/banner/sidecab-banner-light.png">
  <img alt="sideCAB: Notes and clues that stay beside the file you have open." src="docs/banner/sidecab-banner-light.png" width="100%">
</picture>

# CAB · cc.cab

[![Companion ROM · ROM DECK](https://img.shields.io/badge/Companion%20ROM-ROM%20DECK-6d28d9?style=flat-square&labelColor=b45309)](https://github.com/meandgrok/rom-deck-surface) [![Surface System · ROM DECK](https://img.shields.io/badge/Surface%20System-ROM%20DECK-6d28d9?style=flat-square&labelColor=b45309)](https://github.com/meandgrok/rom-deck-surface)

**Early-stage production — runs.**

The cabinet writer as its own small app, by Dani and Grok · ALICE_BOX ([alicebox.io](https://alicebox.io), [dani@alicebox.io](mailto:dani@alicebox.io)), shared as part of [me & grok](https://github.com/meandgrok).

CAB shows the cabinet for one file: the IO, CU, AB, DX and TPS houses with their
fields, stamps, words and threads, and notes. It follows whatever file is active
on the desk, and **Pin** stops it from following.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/sidecab-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/sidecab-light.png">
  <img alt="sideCAB showing cabinet details for Sunday by the sea, including the season, harbor location, weather, and picnic." src="docs/screenshots/sidecab-light.png" width="100%">
</picture>

CAB keeps no storage of its own. Every cabinet read and write goes through
[THE FILE CABINET](https://github.com/meandgrok/file-cabinet-tool) (`cc.tfc`,
port 43179), so CAB works alongside it. Notes land as master chips in the
blotters plus a copy in the rosedoc, exactly as THE FILE CABINET writes them.

- Open a file with `http://127.0.0.1:43189/?path=<full path>`, or use **Open by path…** at the bottom and paste or drop a path.
- A file inside a `.rosedoc` folder uses that rosedoc's cabinet. A loose `.md` gets a **File it** button, which turns the `.md` into a rosedoc beside it.
- The path must sit under one of THE FILE CABINET's connectors.
- If THE FILE CABINET is not running when CAB needs it, CAB starts it quietly when it can find it (see below).

Port: **43189** (loopback only, `127.0.0.1`).

## Word helper: Ollama, Claude or Grok

The strip under the cabinet has a **Claude | Grok | Ollama** toggle.

- **Ollama** is the original helper: rules plus a local model (`qwen2.5:7b` or `qwen2.5:3b`), with add-only proposals that you Apply to file them.
- **Claude** and **Grok** are a plain chat about the open page. Each reads the page, its cabinets and your glossary. You can ask either one to propose filings; the proposal card shows each row and whether it is new, fills an empty field, is already filed, or would change what is there. Only add-only rows can be ticked, and **Apply** saves the ticked rows. Before saving, CAB zips a backup of the rosedoc to `CAB_BAK_DIR` (default `~/.rose-backups`).
- Claude's key: `ANTHROPIC_API_KEY`, or one line in `~/.config/cab/anthropic.key` (override with `CAB_CLAUDE_KEY_FILE`).
- Grok's key: `XAI_API_KEY`, or one line in `~/.config/cab/xai.key` (override with `CAB_XAI_KEY_FILE`). Without a key, that option shows a calm "needs a key" state.
- The chat only answers pages on 127.0.0.1, because it spends credits. Each provider has its own monthly stop (`CAB_CLAUDE_MONTH_CAP_USD`, default 90; `CAB_XAI_MONTH_CAP_USD`, default 20). Only token counts and cost are logged, never text.

## Quick start

Python 3.9 or newer. Everything is standard library plus the bundled cabinet
library and vendored PyYAML, so nothing needs to be installed. Node.js is only
needed for `node --check`.

CAB needs THE FILE CABINET to read and write cabinets. Clone
[file-cabinet-tool](https://github.com/meandgrok/file-cabinet-tool) next to this
repository (as a sibling folder named `file-cabinet-tool`), or point
`CAB_TFC_DIR` at its `prod/tfc_sys` folder. You can also start THE FILE CABINET
yourself on port 43179.

From the repository root:

```
python run-standalone.py
```

This starts CAB and opens [http://127.0.0.1:43189/](http://127.0.0.1:43189/) in
your browser. Use `python run-standalone.py --no-open` to start it without
opening a browser, and press Ctrl+C to stop it. On Windows, `run.bat` does the
same thing. Set `CAB_PORT` to use another port.

## Where data lives

On its own, with no shared `mypi.yaml` or `.mypi/` folder above the repository
and no `MYPI_ROOT`, CAB uses the cabinet library bundled in
`prod/cab_sys/vendor/cabs/` and keeps its own local files in `store/`:

| Path | What it is |
|---|---|
| `store/connectors.yaml` | optional local connector list, used only when no shared list is found |
| `store/common-language.md` | your glossary for the word helper; a starter is written on first use |
| `store/claude-instructions.md` | your instructions for the Claude and Grok chat; a starter draft is written on first use |
| `store/training/` | helper logs (ids, token counts and cost only) |
| `store/blotters/` | note-chip masters, when no shared blotters folder is found |

`store/` contents are local and ignored by git.

## Running inside a Pocket ROM Surface

When CAB sits inside a Pocket ROM collection or Surface, it finds the shared
library above it: first a `mypi.yaml` (`root:`), then a parent `.mypi/` folder.
The shared library, connectors list and blotters are then used, and the bundled
library is only a fallback. Inside the desk, CAB opens as a narrow desk window
(420×680) or in the Surface's side dock (`?dock=1`), and follows the desk
message `{desk: "cc.srf", t: "active", path: "<full path>"}`.
`prod/run-in-deck-host.py` is kept for that setup; it needs the desk's window
host, which is not part of this repository.

Skins are loaded from the desk's skin server on port 43170 when it is running.
Without it, CAB uses its built-in dark styling.

## Tests

From `prod/cab_sys/`:

```
python test_cab_helper.py
python test_cab_claude.py
python test_cab_grok.py
python test_cab_wake.py
```

Anthropic, xAI and THE FILE CABINET are faked in these tests; nothing is spent.

## Layout

| Path | What it is |
|---|---|
| `run-standalone.py` | starts CAB and opens it in the browser |
| `run.bat` | Windows launcher that calls `run-standalone.py` |
| `prod/cab_sys/server.py` | loopback-only HTTP server |
| `prod/cab_sys/index.html`, `app.js`, `app.css` | the CAB page |
| `prod/cab_sys/cab-panel.js` | the cabinet panel |
| `prod/cab_sys/helper.py`, `helper.js` | the word helper strip and proposals |
| `prod/cab_sys/claude_client.py`, `grok_client.py` | Claude and Grok chat clients |
| `prod/cab_sys/vendor/cabs/` | bundled cabinet library, with vendored PyYAML in `vendor/yaml/` |
| `prod/run-in-deck-host.py` | launcher for the ROM desk window host (not included here) |
| `rom.manifest` | desk manifest (title, port, window size) |
| `store/` | local data (see above) |
