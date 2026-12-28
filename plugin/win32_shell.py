"""Windows native shell and clipboard operations via Win32 API (zero console window).

All OS actions execute strictly in-process through ctypes / os.startfile without
spawning cmd.exe, powershell.exe, or clip.exe.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import Any, Sequence

# High-risk executable / script / shortcut / registry extensions blocked from one-click open
BLOCKED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".exe",
        ".bat",
        ".cmd",
        ".ps1",
        ".vbs",
        ".vbe",
        ".js",
        ".jse",
        ".wsf",
        ".wsh",
        ".msi",
        ".msp",
        ".hta",
        ".scr",
        ".com",
        ".pif",
        ".lnk",
        ".url",
        ".reg",
        ".cpl",
        ".inf",
        ".msc",
        ".jar",
    }
)

_DRIVE_ABS_RE = re.compile(r"^[A-Za-z]:[\\/]")
_EXTENDED_DRIVE_RE = re.compile(r"^\\\\\?\\([A-Za-z]:[\\/].*)$")
_ILLEGAL_WIN_CHARS = frozenset('<>:"|?*')

COINIT_APARTMENTTHREADED = 0x2
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
_RPC_E_CHANGED_MODE = -2147417850  # 0x80010106 as signed 32-bit HRESULT

_WIN32_APIS: dict[str, Any] | None = None


def _get_win32_apis() -> dict[str, Any]:
    """Lazily initialize and configure 64-bit-safe ctypes signatures for Win32 DLLs."""
    global _WIN32_APIS
    if _WIN32_APIS is not None:
        return _WIN32_APIS

    if sys.platform != "win32":
        raise OSError("Win32 APIs are only available on Windows")

    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    # COM initialization
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    ole32.CoInitializeEx.restype = ctypes.c_long

    ole32.CoUninitialize.argtypes = []
    ole32.CoUninitialize.restype = None

    # Shell PIDL & Explorer selection (strictly 64-bit pointer safe)
    shell32.ILCreateFromPathW.argtypes = [wintypes.LPCWSTR]
    shell32.ILCreateFromPathW.restype = ctypes.c_void_p

    shell32.ILFindLastID.argtypes = [ctypes.c_void_p]
    shell32.ILFindLastID.restype = ctypes.c_void_p

    shell32.ILFree.argtypes = [ctypes.c_void_p]
    shell32.ILFree.restype = None

    shell32.SHOpenFolderAndSelectItems.argtypes = [
        ctypes.c_void_p,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.DWORD,
    ]
    shell32.SHOpenFolderAndSelectItems.restype = ctypes.c_long

    # Clipboard APIs (64-bit handle/pointer safe)
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL

    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL

    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL

    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE

    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE

    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL

    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL

    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p

    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL

    _WIN32_APIS = {
        "ole32": ole32,
        "shell32": shell32,
        "user32": user32,
        "kernel32": kernel32,
    }
    return _WIN32_APIS


def validate_path(raw_path: Any) -> tuple[bool, str, str]:
    """Validate and normalize a local/mapped Windows drive path.

    Returns (is_valid, clean_path_or_raw, error_reason).
    Rejects UNC paths (including \\\\?\\UNC\\...), device paths, relative paths,
    null bytes, control characters, and illegal Windows path characters.
    Strips \\\\?\\ extended-length prefix for Shell API compatibility.
    """
    if not isinstance(raw_path, str):
        return False, "", "路径必须为字符串"

    if not raw_path or not raw_path.strip():
        return False, "", "路径不能为空"

    if "\x00" in raw_path:
        return False, "", "路径包含非法空字节"

    if any(ord(ch) < 32 for ch in raw_path):
        return False, "", "路径包含非法控制字符"

    candidate = raw_path
    lower_cand = candidate.lower()

    # Explicitly reject UNC network paths and extended UNC paths
    if lower_cand.startswith("\\\\?\\unc\\") or lower_cand.startswith("\\\\.\\unc\\"):
        return False, raw_path, "安全策略拒绝 UNC 网络路径"

    # Strip \\?\ prefix ONLY when followed by a local/mapped drive letter (e.g. \\?\D:\...)
    ext_match = _EXTENDED_DRIVE_RE.match(candidate)
    if ext_match:
        candidate = ext_match.group(1)
    elif candidate.startswith("\\\\") or candidate.startswith("//"):
        return False, raw_path, "安全策略拒绝 UNC 网络路径或设备路径"

    # Require absolute drive path (rejects relative paths and drive-relative C:foo)
    if not _DRIVE_ABS_RE.match(candidate):
        return False, raw_path, "仅允许本地盘符或映射盘符绝对路径（如 D:\\...）"

    # Reject illegal Windows filename characters after drive prefix (also blocks ADS ':' and '"')
    tail = candidate[2:]
    if any(ch in _ILLEGAL_WIN_CHARS for ch in tail):
        return False, raw_path, "路径包含非法字符"

    # Normalize separators and collapse '.' / '..'
    replaced = candidate.replace("/", "\\")
    normalized = os.path.normpath(replaced)

    # Ensure drive root preserves trailing backslash (e.g., D:\)
    if len(normalized) == 2 and normalized[1] == ":":
        normalized += "\\"

    # Re-verify after normalization
    if not _DRIVE_ABS_RE.match(normalized) or normalized.startswith("\\\\"):
        return False, raw_path, "规范化后路径不合法"

    normalized = normalized[0].upper() + normalized[1:]
    return True, normalized, ""


def normalize_path_key(raw_path: str) -> str | None:
    """Return canonical lowercase key for deduplication/whitelist checks, or None if invalid."""
    ok, clean, _ = validate_path(raw_path)
    if not ok:
        return None
    return clean.lower()


def get_effective_extension(path: str) -> str:
    """Return lowercase extension, stripping trailing dots/spaces that Windows ignores."""
    base = os.path.basename(path).rstrip(". ")
    if not base:
        return ""
    _, ext = os.path.splitext(base)
    return ext.lower()


def is_blocked_extension(path: str) -> bool:
    """Return True if the path ends with a high-risk executable or script extension."""
    return get_effective_extension(path) in BLOCKED_EXTENSIONS


def to_file_uri(clean_path: str) -> str:
    """Convert a validated Windows absolute path to an RFC 8089 file:/// URI."""
    ok, normalized, _ = validate_path(clean_path)
    if not ok:
        return ""
    try:
        return Path(normalized).as_uri()
    except ValueError:
        return ""


def _shell_startfile(path: str) -> None:
    """Thin wrapper around os.startfile for testability."""
    os.startfile(path)  # type: ignore[attr-defined]


def _shell_open_folder_and_select(paths: Sequence[str]) -> None:
    """Open Explorer and highlight one or multiple same-directory items in a dedicated STA thread."""
    error_holder: list[BaseException] = []

    def _worker() -> None:
        apis = _get_win32_apis()
        ole32 = apis["ole32"]
        shell32 = apis["shell32"]

        hr_init = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
        need_uninit = hr_init in (0, 1)  # S_OK or S_FALSE
        if hr_init < 0 and hr_init != _RPC_E_CHANGED_MODE:
            error_holder.append(OSError(f"CoInitializeEx failed: 0x{hr_init & 0xFFFFFFFF:08X}"))
            return

        try:
            if len(paths) == 1:
                target = paths[0]
                pidl = shell32.ILCreateFromPathW(target)
                if not pidl:
                    raise OSError(f"ILCreateFromPathW returned NULL for: {target}")
                try:
                    hr = shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0)
                    if hr < 0:
                        raise OSError(
                            f"SHOpenFolderAndSelectItems failed: 0x{hr & 0xFFFFFFFF:08X}"
                        )
                finally:
                    shell32.ILFree(pidl)
            else:
                parent_dir = os.path.dirname(paths[0])
                folder_pidl = shell32.ILCreateFromPathW(parent_dir)
                if not folder_pidl:
                    raise OSError(f"ILCreateFromPathW returned NULL for parent: {parent_dir}")
                full_pidls: list[int] = []
                try:
                    child_pidls: list[int] = []
                    for item_path in paths:
                        full_pidl = shell32.ILCreateFromPathW(item_path)
                        if not full_pidl:
                            raise OSError(f"ILCreateFromPathW returned NULL for: {item_path}")
                        full_pidls.append(full_pidl)
                        child_pidl = shell32.ILFindLastID(full_pidl)
                        if not child_pidl:
                            raise OSError(f"ILFindLastID returned NULL for: {item_path}")
                        child_pidls.append(child_pidl)

                    apidl_type = ctypes.c_void_p * len(child_pidls)
                    apidl = apidl_type(*child_pidls)
                    hr = shell32.SHOpenFolderAndSelectItems(
                        folder_pidl,
                        len(child_pidls),
                        apidl,
                        0,
                    )
                    if hr < 0:
                        raise OSError(
                            f"SHOpenFolderAndSelectItems failed: 0x{hr & 0xFFFFFFFF:08X}"
                        )
                finally:
                    # Keep every full_pidl alive until SHOpenFolderAndSelectItems completes
                    for full_pidl in full_pidls:
                        shell32.ILFree(full_pidl)
                    shell32.ILFree(folder_pidl)
        except BaseException as exc:  # noqa: BLE001
            error_holder.append(exc)
        finally:
            if need_uninit:
                ole32.CoUninitialize()

    thread = threading.Thread(target=_worker, name="win32-sta-reveal", daemon=True)
    thread.start()
    thread.join(timeout=15.0)
    if thread.is_alive():
        raise TimeoutError("调用资源管理器超时")
    if error_holder:
        raise error_holder[0]


def _fallback_explorer_select(clean_path: str) -> None:
    """Last-resort fallback when ILCreateFromPathW fails for a single validated path."""
    if '"' in clean_path or any(ord(ch) < 32 for ch in clean_path):
        raise ValueError("路径包含不安全字符，拒绝回退调用 explorer.exe")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        f'explorer.exe /select,"{clean_path}"',
        shell=False,
        creationflags=creationflags,
    )


def open_default(path: str) -> dict[str, Any]:
    """Open a file with its default associated app or open a folder in Explorer."""
    ok, clean_path, reason = validate_path(path)
    if not ok:
        return {
            "ok": False,
            "error_code": "INVALID_PATH",
            "path": path if isinstance(path, str) else "",
            "message": reason,
        }

    is_dir = os.path.isdir(clean_path)
    if not is_dir and is_blocked_extension(clean_path):
        ext = get_effective_extension(clean_path)
        return {
            "ok": False,
            "error_code": "BLOCKED_EXECUTABLE",
            "path": clean_path,
            "message": f"安全策略禁止一键运行 {ext} 可执行或脚本文件，请先打开目录核验",
        }

    if not os.path.exists(clean_path):
        return {
            "ok": False,
            "error_code": "NOT_FOUND",
            "path": clean_path,
            "message": f"目标路径不存在：{clean_path}",
        }

    try:
        _shell_startfile(clean_path)
    except OSError as exc:
        return {
            "ok": False,
            "error_code": "OPEN_FAILED",
            "path": clean_path,
            "message": f"默认程序打开失败：{exc}",
        }

    display_name = os.path.basename(clean_path) or clean_path
    verb = "已打开文件夹" if is_dir else "已用默认程序打开"
    return {
        "ok": True,
        "path": clean_path,
        "message": f"{verb}：{display_name}",
    }


def reveal_in_explorer(paths: str | Sequence[str]) -> dict[str, Any]:
    """Highlight one path or multiple same-directory paths in Windows Explorer.

    If a single target path no longer exists but its parent directory exists,
    opens the parent directory and sets fallback_parent=True.
    """
    raw_list: list[str]
    if isinstance(paths, str):
        raw_list = [paths]
    elif isinstance(paths, Sequence):
        raw_list = list(paths)
    else:
        return {
            "ok": False,
            "error_code": "INVALID_PATH",
            "revealed_count": 0,
            "fallback_parent": False,
            "message": "paths 参数格式不正确",
        }

    if not raw_list:
        return {
            "ok": False,
            "error_code": "INVALID_PATH",
            "revealed_count": 0,
            "fallback_parent": False,
            "message": "未提供要定位的路径",
        }

    clean_paths: list[str] = []
    seen_keys: set[str] = set()
    for raw in raw_list:
        ok, clean, reason = validate_path(raw)
        if not ok:
            return {
                "ok": False,
                "error_code": "INVALID_PATH",
                "revealed_count": 0,
                "fallback_parent": False,
                "message": reason,
            }
        key = clean.lower()
        if key not in seen_keys:
            seen_keys.add(key)
            clean_paths.append(clean)

    # Single path handling (with parent-folder fallback when target is missing)
    if len(clean_paths) == 1:
        target = clean_paths[0]
        if os.path.exists(target):
            try:
                _shell_open_folder_and_select([target])
            except Exception:  # noqa: BLE001
                try:
                    _fallback_explorer_select(target)
                except Exception as fb_exc:  # noqa: BLE001
                    return {
                        "ok": False,
                        "error_code": "EXPLORER_FAILED",
                        "revealed_count": 0,
                        "fallback_parent": False,
                        "message": f"打开资源管理器失败：{fb_exc}",
                    }
            return {
                "ok": True,
                "revealed_count": 1,
                "fallback_parent": False,
                "message": f"已在资源管理器高亮定位：{os.path.basename(target) or target}",
            }

        parent_dir = os.path.dirname(target)
        if parent_dir and os.path.isdir(parent_dir):
            try:
                _shell_startfile(parent_dir)
            except OSError as exc:
                return {
                    "ok": False,
                    "error_code": "EXPLORER_FAILED",
                    "revealed_count": 0,
                    "fallback_parent": False,
                    "message": f"打开原目录失败：{exc}",
                }
            return {
                "ok": True,
                "revealed_count": 0,
                "fallback_parent": True,
                "message": f"文件已移动或删除，已打开原目录：{parent_dir}",
            }

        return {
            "ok": False,
            "error_code": "NOT_FOUND",
            "revealed_count": 0,
            "fallback_parent": False,
            "message": f"文件及其父目录均不存在：{target}",
        }

    # Multiple paths handling
    existing = [p for p in clean_paths if os.path.exists(p)]
    if not existing:
        parent_candidates = {os.path.dirname(p).lower(): os.path.dirname(p) for p in clean_paths}
        if len(parent_candidates) == 1:
            only_parent = next(iter(parent_candidates.values()))
            if only_parent and os.path.isdir(only_parent):
                try:
                    _shell_startfile(only_parent)
                except OSError as exc:
                    return {
                        "ok": False,
                        "error_code": "EXPLORER_FAILED",
                        "revealed_count": 0,
                        "fallback_parent": False,
                        "message": f"打开原目录失败：{exc}",
                    }
                return {
                    "ok": True,
                    "revealed_count": 0,
                    "fallback_parent": True,
                    "message": f"本批文件均已不存在，已打开原目录：{only_parent}",
                }
        return {
            "ok": False,
            "error_code": "NOT_FOUND",
            "revealed_count": 0,
            "fallback_parent": False,
            "message": "所选文件均不存在",
        }

    if len(existing) == 1:
        return reveal_in_explorer(existing[0])

    parent_dirs = {os.path.dirname(p).lower(): os.path.dirname(p) for p in existing}
    if len(parent_dirs) > 1:
        return {
            "ok": False,
            "error_code": "DIFFERENT_DIRECTORIES",
            "revealed_count": 0,
            "fallback_parent": False,
            "message": "批量高亮仅支持同一目录下的文件",
        }

    try:
        _shell_open_folder_and_select(existing)
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "error_code": "EXPLORER_FAILED",
            "revealed_count": 0,
            "fallback_parent": False,
            "message": f"批量高亮选中失败：{exc}",
        }

    parent_dir = next(iter(parent_dirs.values()))
    return {
        "ok": True,
        "revealed_count": len(existing),
        "fallback_parent": False,
        "message": f"已在资源管理器高亮选中 {len(existing)} 个文件（{parent_dir}）",
    }


def _open_clipboard_with_retry(user32: Any, retries: int = 12, delay_sec: float = 0.02) -> bool:
    for attempt in range(retries):
        if user32.OpenClipboard(None):
            return True
        if attempt + 1 < retries:
            time.sleep(delay_sec)
    return False


def copy_to_clipboard(text: str) -> dict[str, Any]:
    """Copy Unicode text directly to the Windows clipboard via Win32 API."""
    if not isinstance(text, str):
        return {
            "ok": False,
            "error_code": "INVALID_TEXT",
            "path": "",
            "message": "待复制内容必须为字符串",
        }

    try:
        apis = _get_win32_apis()
        user32 = apis["user32"]
        kernel32 = apis["kernel32"]

        if not _open_clipboard_with_retry(user32):
            return {
                "ok": False,
                "error_code": "CLIPBOARD_BUSY",
                "path": text,
                "message": "系统剪贴板正被其他程序占用，请稍后重试",
            }

        try:
            if not user32.EmptyClipboard():
                err = ctypes.get_last_error()
                raise OSError(f"EmptyClipboard failed (WinError {err})")

            payload = text.encode("utf-16-le") + b"\x00\x00"
            hglobal = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(payload))
            if not hglobal:
                err = ctypes.get_last_error()
                raise OSError(f"GlobalAlloc failed (WinError {err})")

            ptr = kernel32.GlobalLock(hglobal)
            if not ptr:
                err = ctypes.get_last_error()
                kernel32.GlobalFree(hglobal)
                raise OSError(f"GlobalLock failed (WinError {err})")

            try:
                ctypes.memmove(ptr, payload, len(payload))
            finally:
                kernel32.GlobalUnlock(hglobal)

            if not user32.SetClipboardData(CF_UNICODETEXT, hglobal):
                err = ctypes.get_last_error()
                kernel32.GlobalFree(hglobal)
                raise OSError(f"SetClipboardData failed (WinError {err})")
        finally:
            user32.CloseClipboard()
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "error_code": "CLIPBOARD_FAILED",
            "path": text,
            "message": f"写入剪贴板失败：{exc}",
        }

    return {
        "ok": True,
        "path": text,
        "message": "已复制路径到剪贴板",
    }


def read_clipboard_text() -> str | None:
    """Read CF_UNICODETEXT from the Windows clipboard, or None if unavailable."""
    apis = _get_win32_apis()
    user32 = apis["user32"]
    kernel32 = apis["kernel32"]

    if not _open_clipboard_with_retry(user32):
        raise OSError("Unable to open clipboard")

    try:
        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return None
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()
