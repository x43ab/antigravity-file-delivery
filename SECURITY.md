# Security Policy

## Security Architecture Overview

Because **Antigravity File Delivery** bridges an AI desktop UI to local Windows Shell operations, the following guardrails are enforced by design:

- **App-Only Visibility (`visibility: ["app"]`)**: Every OS-interacting tool (`app_open_default`, `app_reveal_in_explorer`, `app_copy_path`, `app_list_files`, `app_remove_entry`) is hidden from the language model and can only be invoked from user interactions inside the MCP App iframe.
- **Ledger Whitelist**: Local actions reject any path not recorded in `${PLUGIN_DATA}/ledger.jsonl`.
- **Dangerous Extension Blocklist**: 23 executable and script extensions (`.exe`, `.bat`, `.cmd`, `.ps1`, `.vbs`, `.vbe`, `.js`, `.jse`, `.wsf`, `.wsh`, `.msi`, `.msp`, `.hta`, `.scr`, `.com`, `.pif`, `.lnk`, `.url`, `.reg`, `.cpl`, `.inf`, `.msc`, `.jar`), along with trailing dots/spaces and NTFS Alternate Data Streams (`:`), are blocked from `os.startfile` execution.
- **UNC / Device Path Rejection**: `\\server\share`, `\\?\UNC\...`, `\\.\...`, relative paths, and null bytes are rejected to prevent SMB/Net-NTLM leaks and path traversal.
- **Zero Dynamic `innerHTML` & Offline CSP**: The single-file MCP App renders all dynamic values through `textContent` / DOM APIs and ships with zero external origins.

## Supported Versions

| Version | Supported |
| :--- | :---: |
| `0.1.x` | Yes |

## Reporting a Vulnerability

If you discover a security vulnerability (such as a path validation bypass, executable blocklist bypass, XSS inside `app.html`, or unsafe Win32 call), please **do not** disclose exploit details in a public issue before a fix is available.

Instead, report it privately via **GitHub Security Advisories** ("Report a vulnerability" under the repository's **Security** tab), including:
- Affected file(s) and version
- Step-by-step reproduction details
- Expected vs. actual behavior

We aim to acknowledge reports promptly and release a patched version with credit (unless you prefer to remain anonymous).
