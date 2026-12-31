---
name: file-delivery
description: >-
  Deliver final result files and folders in Google Antigravity (反重力) on Windows
  using an inline interactive card and the persistent File Shelf (交付文件柜),
  enabling one-click OS default app opening (直接用系统默认应用打开), Windows
  Explorer folder/file/batch reveal (直接穿透打开存放目录并高亮选中), clipboard
  path copy, and in-app preview without console window flashes.
---

# File Delivery (`file-delivery`)

Use this skill when delivering final result files or output folders to the user
in Antigravity on Windows, or when the user asks to browse, search, or open
previously delivered or written files.

## When to Call `deliver_files`

Call the `deliver_files` MCP tool **once at the end of a task** when delivering
final user-facing artifacts:

- Spreadsheets and data exports (`.xlsx`, `.xls`, `.csv`, `.tsv`, `.parquet`)
- Documents and reports (`.docx`, `.pdf`, `.md`, `.pptx`, `.txt`)
- Web pages, charts, and media (`.html`, `.svg`, `.png`, `.jpg`, `.mp4`)
- Archives and output directories (`.zip`, result folders)

### Best Practices

1. **Merge into one card**: Pass all final deliverables from the turn in a
   single `deliver_files` call. When two or more delivered files live in the
   same folder, the card automatically shows a one-click batch Explorer
   highlight button.
2. **Use clear labels and notes**: Prefer `files: [{ path, label, note }]` with
   human-readable labels and concise notes, alongside regular Markdown
   `file:///` links in your response.
3. **Avoid noise**: Do **not** call `deliver_files` for intermediate code edits,
   temporary scratch scripts, or routine debugging files. The bundled
   `PostToolUse` hook automatically archives written files under the
   `auto` (自动记录) tab in the File Shelf while filtering `.git`,
   `node_modules`, `__pycache__`, `.system_generated`, and temp files.

## When to Call `open_file_shelf`

Call `open_file_shelf` only when the user explicitly asks to open the File
Shelf, search/filter historical deliverables, or locate files from earlier
turns.

## Built-in Windows Safety Guardrails

- **Zero console flashes**: Powered by Python stdlib Win32 APIs
  (`os.startfile`, STA-thread `SHOpenFolderAndSelectItems`, Win32 Clipboard
  API) with zero `cmd.exe`, `powershell.exe`, or `clip.exe` spawns.
- **Hidden OS action tools**: All OS-interacting tools (`app_open_default`,
  `app_reveal_in_explorer`, `app_copy_path`, `app_list_files`,
  `app_remove_entry`) are scoped to `visibility: ["app"]` so only explicit user
  clicks in the UI can invoke them.
- **Executable & path protection**: High-risk executable/script extensions
  (`.exe`, `.bat`, `.cmd`, `.ps1`, `.vbs`, `.js`, `.msi`, `.lnk`, `.reg`, etc.)
  are blocked from one-click default open (Explorer reveal and path copy remain
  available). UNC network paths (`\\server\share`) and non-whitelisted paths
  are rejected.
