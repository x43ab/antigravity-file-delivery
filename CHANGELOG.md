# Changelog

All notable changes to **Antigravity File Delivery (`file-delivery`)** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-28

### Added

- **MCP App Server (`plugin/server.py`)**: Pure Python stdlib Stdio JSON-RPC 2.0 server serving `ui://file-delivery/app.html` (`text/html;profile=mcp-app`) with `deliver_files`, `open_file_shelf` (`aux_pane` + `global` entrypoints titled `交付文件柜`), and 5 `visibility: ["app"]` tools (`app_list_files`, `app_open_default`, `app_reveal_in_explorer`, `app_copy_path`, `app_remove_entry`).
- **Windowless Win32 Shell Layer (`plugin/win32_shell.py`)**:
  - `os.startfile` (`ShellExecuteW`) for OS default app opening with zero console window flashes.
  - STA-thread `SHOpenFolderAndSelectItems` for single-file and same-directory multi-file batch Explorer highlight (plus parent-directory fallback for moved/deleted files).
  - Direct Win32 Clipboard API (`OpenClipboard` / `SetClipboardData(CF_UNICODETEXT)`).
  - Defense-in-depth validation: ledger path whitelist, 23 dangerous executable/script extension blocklist (including trailing-dot/space/ADS defenses), UNC & device path rejection, and `\\?\` prefix normalization.
- **Persistent Ledger & Auto-Record Hook (`plugin/ledger.py`, `plugin/hook_record.py`, `plugin/hooks.json`)**:
  - `msvcrt.locking` concurrency-safe JSONL ledger with case-insensitive deduplication and anti-downgrade preservation for `delivered` items.
  - Fail-open `PostToolUse` hook capturing file-writing tools while filtering `.git`, `node_modules`, `__pycache__`, `.venv`, `.system_generated`, `.tmp`, and Office lock files.
- **Offline Single-File MCP App UI (`web/` -> `plugin/assets/app.html`)**:
  - Host theme and CSS variable integration (`applyDocumentTheme`, `applyHostStyleVariables`, live `onhostcontextchanged`).
  - Inline delivery card mode with 4 action buttons and same-directory batch Explorer highlight bar.
  - File Shelf mode with real-data auto-suggest search, source & extension filters, active filter chips, top and bottom full pagination controls, back-to-top button, and graceful `toggle-aux-pane` fallback.
  - Strict offline `default-src 'none'` CSP compliance (jitless `zod/v4`, zero external requests, zero dynamic `innerHTML`).
- **Antigravity Skill, Rule, Scripts & CI**:
  - Bundled `plugin/skills/file-delivery/SKILL.md`, `plugin/rules/AGENTS.md`, and `plugin/README.md`.
  - PowerShell 5.1 compatible `scripts/install_plugin.ps1`, `scripts/uninstall_plugin.ps1`, and `scripts/package_release.ps1`.
  - Automated backend/Win32/MCP/hook test suite (`tests/test_backend.py`) and Windows GitHub Actions CI.
