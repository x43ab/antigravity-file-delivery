# Contributing to Antigravity File Delivery

Thank you for your interest in improving **Antigravity File Delivery (`file-delivery`)**!

## Development Prerequisites

- Windows 10 / 11 (64-bit)
- Python 3.10+ (`python` on `PATH`; runtime must remain **100% Python stdlib only** with zero third-party `pip` dependencies)
- Node.js 20+ (only required when editing `web/src/` and rebuilding `plugin/assets/app.html`)

## Core Engineering Guardrails

Please preserve these invariants in every pull request:

1. **Zero Console Flashes on Windows**: Never invoke `cmd.exe /c start`, `powershell.exe`, `clip.exe`, or `subprocess(..., shell=True)` for OS file operations. Use direct Win32 APIs via Python stdlib / `ctypes` with explicit 64-bit `argtypes` and `restype`.
2. **Strict Security Boundaries**:
   - Keep all OS-interacting tools restricted to `visibility: ["app"]` so only explicit user clicks in the UI can call them.
   - Maintain ledger path whitelisting, UNC / device path rejection, and the dangerous executable/script extension blocklist.
   - Never interpolate untrusted file paths, names, labels, or notes into `innerHTML`.
3. **Offline CSP Compliance**: `plugin/assets/app.html` must remain a single self-contained HTML file under 10 MiB with zero external network requests, scripts, styles, or fonts.
4. **Encoding & PowerShell 5.1 Hygiene**:
   - Use **UTF-8 without BOM** and **LF** line endings for all source, doc, and manifest files.
   - Keep `scripts/*.ps1` compatible with built-in **Windows PowerShell 5.1** (no PowerShell 7+ operators such as `??`, `&&`, or ternary `?:`, and ASCII-clean source to avoid CP936/UTF-8 parsing issues).
5. **Privacy Hygiene**: Never include personal usernames, local machine paths, private LAN IPs, or credentials in tests, fixtures, docs, or commits.

## Local Verification Checklist

Before opening a pull request, run:

```powershell
# Frontend typecheck, single-file build, and CSP/helper checks
cd web
npm ci
npm run typecheck
npm run build
npm run verify
cd ..

# Backend, Win32 safety, stdio MCP protocol, and hook tests
python -W error::ResourceWarning -m unittest discover -s tests -v

# Verify clean packaging
powershell -ExecutionPolicy Bypass -File .\scripts\package_release.ps1
```

If you edit files under `web/src/`, remember to run `npm run build` and include the updated `plugin/assets/app.html` in your PR so end users can keep installing without Node.js.
