# Antigravity File Delivery (`file-delivery` / 反重力交付文件柜)

A lightweight, zero-dependency Windows plugin for **Google Antigravity（反重力）**
that solves two everyday file delivery gaps:

1. **Open with OS default app（直接用系统默认应用打开）** directly from chat
   cards or the File Shelf (e.g., `.xlsx` in Excel, `.docx` in Word, `.pdf` in
   your default viewer).
2. **Reveal in Windows Explorer（直接穿透打开存放目录）** with exact file
   highlighting (including multi-file same-directory batch selection) and zero
   console window flashes.

## Components Included

- **MCP App Server** (`server.py`, `ledger.py`, `win32_shell.py`): Pure Python
  stdlib Stdio JSON-RPC 2.0 server serving `ui://file-delivery/app.html`.
- **Single-file Offline UI** (`assets/app.html`): Inline delivery card +
  `aux_pane` / `global` File Shelf (**交付文件柜**).
- **Auto-Record Hook** (`hooks.json`, `hook_record.py`): Captures `write_file`
  and `edit_file` outputs into the shared ledger while filtering build/temp
  noise.
- **Skill & Rule** (`skills/file-delivery/SKILL.md`, `rules/AGENTS.md`):
  Guides agents to emit one merged inline delivery card for final deliverables.

## Documentation & Source

Full documentation (English & Simplified Chinese), tests, and updates:
<https://github.com/x43ab/antigravity-file-delivery>
