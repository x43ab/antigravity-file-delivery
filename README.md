# Antigravity File Delivery (`file-delivery` / 交付文件柜)

> **Google Antigravity（反重力）Windows Local File Delivery Plugin** — Open delivered files directly with your system default app (Excel / Word / PDF / Browser) and jump straight to the containing folder in Windows Explorer with exact file highlighting.
>
> **反重力插件**：解决交付结果文件无法**直接用默认应用打开**、无法**直接穿透打开文件存放目录**的痛点，零黑框。

<p align="left">
  <strong>English</strong> | <a href="README.zh-CN.md">简体中文</a>
</p>

[![CI](https://github.com/x43ab/antigravity-file-delivery/actions/workflows/ci.yml/badge.svg)](https://github.com/x43ab/antigravity-file-delivery/actions/workflows/ci.yml)
[![Platform](https://img.shields.io/badge/platform-Windows-0078D6)](#requirements)
[![Python](https://img.shields.io/badge/python-3.10%2B%20(stdlib%20only)-3776AB)](#requirements)
[![MCP Apps](https://img.shields.io/badge/MCP%20Apps-SEP--1865-6E56CF)](#architecture)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A lightweight, zero-dependency **Windows plugin for Google Antigravity** (App & IDE) that solves two daily workflow gaps when AI agents deliver local result files:

1. **Open with OS default app** directly from chat cards or the File Shelf (open `.xlsx` in Excel, `.docx` in Word, `.pdf` in your default reader, `.html` in your browser, or directories directly in Explorer).
2. **Reveal in Windows Explorer** with exact file highlighting — including **multi-file batch selection** when multiple deliverables live in the same folder — with **zero flashing CMD/PowerShell windows**.

---

## Why This Exists

When **Google Antigravity（反重力）** delivers local result files via `file:///` Markdown links on Windows:
- **Cannot open with system default app（无法直接用默认应用打开）**: Clicking a link always opens inside Antigravity's built-in file viewer; Office files (`.xlsx`, `.docx`, `.pptx`) hit a non-previewable placeholder page instead of launching Excel, Word, or PowerPoint.
- **Cannot directly open the containing folder（无法直接穿透打开文件存放目录）**: Reaching Windows Explorer from a chat reply takes 3–4 extra clicks (`link → placeholder/viewer → Reveal → double-click`), with no multi-file selection.

If you are looking for a way to **open Antigravity files with the default external app**, **reveal files in Windows Explorer directly from chat**, or manage delivered reports in a persistent shelf, **Antigravity File Delivery** solves it in one zero-dependency local plugin:

| Capability | How It Works |
| :--- | :--- |
| **Inline Delivery Card (`deliver_files`)** | Renders a clean interactive card right inside the chat bubble whenever final results (reports, exports, charts, decks, folders) are delivered. |
| **Persistent File Shelf (`open_file_shelf`)** | Available in the side pane (`aux_pane`) and left sidebar (`global`) as **「交付文件柜」** — with real-data search auto-suggest, source tabs (`All` / `Delivered` / `Auto`), extension filter, active filter chips, top & bottom full pagination, and back-to-top. |
| **4 Actions + Batch Highlight** | Every row offers **Open Default**, **Reveal in Explorer**, **Copy Path**, and **In-App Preview** (`com.google.antigravity/toggle-aux-pane`). Same-directory deliveries with ≥2 files get a one-click **Select All in Explorer** bar. |
| **Auto-Record Hook (`PostToolUse`)** | Automatically logs files created/edited via `write_file` / `edit_file` into the shared ledger while filtering noise (`.git`, `node_modules`, `__pycache__`, `.venv`, `.system_generated`, `.tmp`, Office lock files `~$*`) and never downgrading formally delivered items. |
| **100% Windowless Win32 Execution** | Uses Python stdlib Win32 calls directly (`os.startfile`, STA-thread `SHOpenFolderAndSelectItems`, Win32 Clipboard API) — never spawns `cmd.exe`, `powershell.exe`, or `clip.exe`. |

---

## Architecture

```mermaid
flowchart LR
    Agent["Antigravity Agent"] -->|"deliver_files / open_file_shelf"| MCP["Stdio MCP Server (server.py)"]
    Agent -.->|"write_file / edit_file"| Hook["PostToolUse Hook (hook_record.py)"]
    Hook -->|"locked append (source=auto)"| Ledger[("PLUGIN_DATA/ledger.jsonl")]
    MCP <-->|"read/write (source=delivered)"| Ledger
    MCP -->|"ui://file-delivery/app.html"| UI["Offline Single-File MCP App (Inline / Aux Pane / Global)"]
    UI -->|"app.callServerTool (visibility: app)"| MCP
    MCP -->|"Win32 API (zero console flash)"| Win32["win32_shell.py: os.startfile / SHOpenFolderAndSelectItems / Clipboard"]
    UI -->|"toggle-aux-pane RPC"| Host["Antigravity File Viewer"]
```

---

## Requirements

- **OS**: Windows 10 / 11 (64-bit)
- **Antigravity**: Desktop App or IDE with local plugin discovery (`%USERPROFILE%\.gemini\config\plugins\`)
- **Runtime**: **Python 3.10+** on `PATH` as `python` (tested on Python 3.14; **zero third-party `pip` packages required**)
- **Build from source (optional)**: Node.js 20+ (only needed if you modify `web/src/` — the pre-built offline `plugin/assets/app.html` is included in both the repo and Release archives!)

---

## Quick Start (Zero Node.js Required)

### Option 1: Install from GitHub Release (Recommended for End Users)

1. Download `file-delivery-v0.1.0-windows.zip` from [Releases](https://github.com/x43ab/antigravity-file-delivery/releases).
2. Extract the archive and run the installer in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_plugin.ps1
```

### Option 2: Install from Git Clone

```powershell
git clone https://github.com/x43ab/antigravity-file-delivery.git
cd antigravity-file-delivery
powershell -ExecutionPolicy Bypass -File .\scripts\install_plugin.ps1
```

`install_plugin.ps1` copies only the 12 lean runtime files (no `node_modules`, no `__pycache__`) into:

```text
%USERPROFILE%\.gemini\config\plugins\file-delivery\
```

Antigravity automatically discovers and hot-loads the plugin — no manual registration required. (If the left-sidebar global entry does not appear immediately in an already-open window, restart Antigravity once.)

---

## Usage

- **Automatic inline delivery cards**: Just work normally. Whenever an agent finishes producing final deliverables (`.xlsx`, `.docx`, `.pdf`, `.html`, `.md`, images, output folders), the bundled `rules/AGENTS.md` and `skills/file-delivery/SKILL.md` guide it to call `deliver_files` once with all delivered paths merged into one card.
- **Open the File Shelf anytime**:
  - Click **「交付文件柜」** in the side pane `+` menu or left navigation bar, or
  - Click **「打开文件柜」** on the top-right of any inline delivery card, or
  - Ask Antigravity: *"打开交付文件柜，查看最近生成的成果文件"*.
- **Clean up stale rows**: Clicking the remove icon on a File Shelf row removes **only** the ledger record — it never deletes files on disk.

---

## Security Model

Local OS integration is intentionally locked down with defense-in-depth:

| Control | Implementation |
| :--- | :--- |
| **LLM Isolation** | All 5 OS/ledger action tools (`app_open_default`, `app_reveal_in_explorer`, `app_copy_path`, `app_list_files`, `app_remove_entry`) declare `visibility: ["app"]` — completely hidden from the LLM; only explicit user UI clicks can call them. |
| **Ledger Whitelist** | `app_open_default`, `app_reveal_in_explorer`, and `app_copy_path` only operate on canonical paths recorded in `${PLUGIN_DATA}/ledger.jsonl`. Arbitrary paths are rejected (`NOT_WHITELISTED`). |
| **Executable Blocklist** | 23 high-risk executable/script extensions (`.exe`, `.bat`, `.cmd`, `.ps1`, `.vbs`, `.vbe`, `.js`, `.jse`, `.wsf`, `.wsh`, `.msi`, `.msp`, `.hta`, `.scr`, `.com`, `.pif`, `.lnk`, `.url`, `.reg`, `.cpl`, `.inf`, `.msc`, `.jar`) plus trailing-dot/space/ADS (`:`) tricks are blocked from **Open Default** (`BLOCKED_EXECUTABLE`). **Reveal in Explorer**, **Copy Path**, and **In-App Preview** remain enabled so you can inspect them safely. |
| **UNC & Device Path Blocking** | Rejects `\\server\share`, `\\?\UNC\...`, `\\.\...`, null bytes, and relative paths to prevent unintended SMB/Net-NTLM credential leaks. Local and mapped drive letters (`C:\`, `D:\`, `Z:\`) are supported. |
| **Strict Offline CSP & Zero Dynamic `innerHTML`** | `assets/app.html` is a single self-contained offline bundle with zero external scripts/styles/fonts/network requests, verified against `default-src 'none'` (including jitless `zod/v4`) and zero dynamic `innerHTML` injection. |

See [SECURITY.md](SECURITY.md) for reporting security issues.

---

## Repository Layout

```text
antigravity-file-delivery/
├── plugin/                             # Lean runtime bundle deployed to ~/.gemini/config/plugins/file-delivery/
│   ├── plugin.json                     # Antigravity plugin manifest
│   ├── README.md                       # In-bundle user reference
│   ├── mcp_config.json                 # Stdio MCP server definition (Python stdlib + PYTHONUTF8=1)
│   ├── hooks.json                      # PostToolUse hook matching file-writing tools only
│   ├── server.py                       # Stdio MCP JSON-RPC 2.0 server
│   ├── ledger.py                       # Locked JSONL ledger, deduplication, noise filter, query/pagination engine
│   ├── win32_shell.py                  # Pure ctypes/stdlib Win32 API layer (64-bit safe, zero console flash)
│   ├── hook_record.py                  # Fail-open PostToolUse recorder (<100ms)
│   ├── rules/AGENTS.md                 # Concise delivery etiquette rule
│   ├── skills/file-delivery/SKILL.md   # Standard Antigravity skill guide
│   └── assets/
│       ├── logo.svg                    # Plugin icon
│       └── app.html                    # Pre-built single-file offline MCP App (~337 KiB)
├── web/                                # Frontend TypeScript + esbuild source
├── scripts/
│   ├── install_plugin.ps1              # Whitelist runtime installer (PowerShell 5.1+)
│   ├── uninstall_plugin.ps1            # Safe uninstaller (preserves ledger data by default)
│   └── package_release.ps1             # Builds Windows release ZIP + SHA-256 checksum
├── tests/
│   └── test_backend.py                 # Backend, Win32 safety, ledger, stdio MCP & hook test suite
└── .github/workflows/ci.yml            # Windows GitHub Actions CI
```

---

## Development & Testing

```powershell
# 1. Build and verify the offline single-file MCP App frontend
cd web
npm ci
npm run typecheck
npm run build
npm run verify
cd ..

# 2. Run the full backend, Win32 safety, MCP stdio, and hook test suite
python -W error::ResourceWarning -m unittest discover -s tests -v

# 3. Redeploy to your local Antigravity plugin directory
powershell -ExecutionPolicy Bypass -File .\scripts\install_plugin.ps1

# 4. (Optional) Package a Windows release ZIP + SHA-256 under dist/
powershell -ExecutionPolicy Bypass -File .\scripts\package_release.ps1
```

---

## Uninstall

```powershell
# Uninstall plugin while keeping your ledger history:
powershell -ExecutionPolicy Bypass -File .\scripts\uninstall_plugin.ps1

# Uninstall plugin AND delete persistent ledger data:
powershell -ExecutionPolicy Bypass -File .\scripts\uninstall_plugin.ps1 -PurgeData
```

---

## FAQ

- **Does it pop up or flash black CMD windows?**
  No. `open_default` calls `os.startfile`, `reveal_in_explorer` calls `SHOpenFolderAndSelectItems` on a dedicated STA thread, and `copy_path` writes directly via `OpenClipboard` / `SetClipboardData(CF_UNICODETEXT)`.
- **What happens if a file was moved or deleted after delivery?**
  The UI shows a missing badge, disables **Open Default** and **In-App Preview**, and automatically turns **Reveal in Explorer** into opening the parent folder (if it still exists) while keeping **Copy Path** and **Remove Record** available.
- **Why is "In-App Preview" unavailable in the left-sidebar Global view?**
  Antigravity's `com.google.antigravity/toggle-aux-pane` RPC requires a conversation side pane. In the Global full-page view, the UI gracefully prompts you to use **Open Default** or switch to a conversation side pane.

---

## Contributing & License

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

Licensed under the [MIT License](LICENSE).
