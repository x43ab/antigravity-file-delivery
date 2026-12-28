"""Comprehensive automated tests for Antigravity File Delivery backend.

Covers:
- Win32 path validation, high-risk extension blocking, directory handling,
  missing-file parent fallback, 64-bit ctypes signatures, STA Explorer mock,
  and real Win32 clipboard roundtrip (with original clipboard restoration).
- Ledger JSONL persistence, deduplication, anti-downgrade, noise filtering,
  search/filter/sort/pagination/suggestions/batch_groups, and safe removal.
- MCP stdio JSON-RPC 2.0 protocol end-to-end tests.
- PostToolUse hook_record.py subprocess tests (fail-open & filtering).
- Plugin manifest/config/rule/encoding compliance checks.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "plugin"
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))

import hook_record
from ledger import Ledger, is_noise_path
from server import APP_MIME, APP_URI, FileDeliveryServer
import win32_shell


class Win32ShellSecurityTests(unittest.TestCase):
    """Security guardrails, path validation, mocked Shell calls, and ctypes signatures."""

    def test_validate_path_accepts_local_and_mapped_drives(self) -> None:
        cases = [
            (r"C:\Users\Example\report.xlsx", r"C:\Users\Example\report.xlsx"),
            (r"d:/Work/Reports/季度报表 2026.pdf", r"D:\Work\Reports\季度报表 2026.pdf"),
            (r"z:\shared\data\output.csv", r"Z:\shared\data\output.csv"),
            (r"\\?\D:\Work\超长路径\测试.docx", r"D:\Work\超长路径\测试.docx"),
            (r"D:\a\b\..\c.txt", r"D:\a\c.txt"),
            (r"C:\\", r"C:\\"[:3]),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                ok, clean, reason = win32_shell.validate_path(raw)
                self.assertTrue(ok, msg=f"Expected valid for {raw!r}, got reason={reason!r}")
                self.assertEqual(clean, expected)

    def test_validate_path_rejects_unc_relative_null_and_illegal(self) -> None:
        bad_paths = [
            "",
            "   ",
            r"\\server\share\secret.xlsx",
            "//server/share/secret.xlsx",
            r"\\?\UNC\server\share\secret.xlsx",
            r"\\.\UNC\server\share\secret.xlsx",
            r"\\.\COM1",
            r"\\?\Volume{1234}\a.txt",
            "relative.txt",
            r".\relative.txt",
            r"..\escape.txt",
            r"C:drive_relative.txt",
            "D:\\null\x00byte.txt",
            "D:\\ctrl\nchar.txt",
            'D:\\quote"bad.txt',
            "D:\\ads.txt:evil.exe",
            "D:\\wild*.txt",
        ]
        for raw in bad_paths:
            with self.subTest(raw=raw):
                ok, _, reason = win32_shell.validate_path(raw)
                self.assertFalse(ok, msg=f"Expected rejection for {raw!r}")
                self.assertTrue(reason)

    def test_open_default_blocks_all_dangerous_extensions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for ext in sorted(win32_shell.BLOCKED_EXTENSIONS):
                fpath = Path(tmp) / f"payload{ext}"
                fpath.write_text("dummy", encoding="utf-8")
                with mock.patch.object(win32_shell, "_shell_startfile") as mocked_open:
                    res = win32_shell.open_default(str(fpath))
                    self.assertFalse(res["ok"], msg=f"{ext} should be blocked")
                    self.assertEqual(res["error_code"], "BLOCKED_EXECUTABLE")
                    mocked_open.assert_not_called()

            # Uppercase and trailing dot bypass attempts
            tricky = Path(tmp) / "SCRIPT.PS1"
            tricky.write_text("echo 1", encoding="utf-8")
            with mock.patch.object(win32_shell, "_shell_startfile") as mocked_open:
                res = win32_shell.open_default(str(tricky))
                self.assertFalse(res["ok"])
                self.assertEqual(res["error_code"], "BLOCKED_EXECUTABLE")
                mocked_open.assert_not_called()

            with mock.patch.object(win32_shell, "_shell_startfile") as mocked_open:
                res = win32_shell.open_default(str(Path(tmp) / "fake.exe."))
                self.assertFalse(res["ok"])
                self.assertEqual(res["error_code"], "BLOCKED_EXECUTABLE")
                mocked_open.assert_not_called()

    def test_open_default_allows_safe_file_and_directory_even_with_js_dir_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            safe_file = Path(tmp) / "财务报表.xlsx"
            safe_file.write_bytes(b"PK\x03\x04")
            dir_js = Path(tmp) / "export.js"
            dir_js.mkdir()
            missing = Path(tmp) / "missing.pdf"

            with mock.patch.object(win32_shell, "_shell_startfile") as mocked_open:
                res_file = win32_shell.open_default(str(safe_file))
                self.assertTrue(res_file["ok"])
                mocked_open.assert_called_once_with(str(safe_file))

            with mock.patch.object(win32_shell, "_shell_startfile") as mocked_open:
                res_dir = win32_shell.open_default(str(dir_js))
                self.assertTrue(res_dir["ok"])
                mocked_open.assert_called_once_with(str(dir_js))

            with mock.patch.object(win32_shell, "_shell_startfile") as mocked_open:
                res_missing = win32_shell.open_default(str(missing))
                self.assertFalse(res_missing["ok"])
                self.assertEqual(res_missing["error_code"], "NOT_FOUND")
                mocked_open.assert_not_called()

    def test_reveal_in_explorer_missing_file_falls_back_to_parent_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_file = Path(tmp) / "已删除报告.docx"
            with mock.patch.object(win32_shell, "_shell_startfile") as mocked_start:
                res = win32_shell.reveal_in_explorer(str(missing_file))
                self.assertTrue(res["ok"])
                self.assertTrue(res["fallback_parent"])
                self.assertEqual(res["revealed_count"], 0)
                mocked_start.assert_called_once_with(os.path.normpath(tmp))

    def test_reveal_in_explorer_single_and_multi_sta_pidl_lifecycle(self) -> None:
        """Verify STA COM init/uninit, PIDL creation, liveness during SHOpenFolderAndSelectItems, and ILFree."""
        with tempfile.TemporaryDirectory() as tmp:
            f1 = Path(tmp) / "报告A.xlsx"
            f2 = Path(tmp) / "报告B.pdf"
            f1.write_text("a", encoding="utf-8")
            f2.write_text("b", encoding="utf-8")

            events: list[tuple[str, object]] = []
            next_ptr = [0x1_0000_0000]  # >32-bit pointer to ensure 64-bit values flow cleanly
            live_pidls: set[int] = set()

            class FakeOle32:
                def CoInitializeEx(self, reserved: object, coinit: int) -> int:
                    events.append(("CoInitializeEx", coinit))
                    return 0

                def CoUninitialize(self) -> None:
                    events.append(("CoUninitialize", None))

            class FakeShell32:
                def ILCreateFromPathW(self, path: str) -> int:
                    ptr = next_ptr[0]
                    next_ptr[0] += 0x100
                    live_pidls.add(ptr)
                    events.append(("ILCreateFromPathW", path))
                    return ptr

                def ILFindLastID(self, pidl: int) -> int:
                    assert pidl in live_pidls, "ILFindLastID called on freed PIDL"
                    events.append(("ILFindLastID", pidl))
                    return pidl + 0x10

                def ILFree(self, pidl: int) -> None:
                    assert pidl in live_pidls, "Double free or invalid PIDL"
                    live_pidls.remove(pidl)
                    events.append(("ILFree", pidl))

                def SHOpenFolderAndSelectItems(
                    self, folder_pidl: int, cidl: int, apidl: object, flags: int
                ) -> int:
                    assert folder_pidl in live_pidls, "folder_pidl freed early!"
                    if cidl > 0:
                        # All full_pidls must still be alive!
                        assert len(live_pidls) == 1 + cidl
                        child_vals = [apidl[i] for i in range(cidl)]  # type: ignore[index]
                        events.append(("SHOpenFolderAndSelectItems", (cidl, len(child_vals))))
                    else:
                        events.append(("SHOpenFolderAndSelectItems", (0, None)))
                    return 0

            fake_apis = {"ole32": FakeOle32(), "shell32": FakeShell32()}
            with mock.patch.object(win32_shell, "_get_win32_apis", return_value=fake_apis):
                res_multi = win32_shell.reveal_in_explorer([str(f1), str(f2)])
                self.assertTrue(res_multi["ok"])
                self.assertEqual(res_multi["revealed_count"], 2)
                self.assertFalse(res_multi["fallback_parent"])
                self.assertEqual(len(live_pidls), 0, "All PIDLs must be freed")

            self.assertEqual(events[0], ("CoInitializeEx", 2))
            self.assertIn(("SHOpenFolderAndSelectItems", (2, 2)), events)
            self.assertEqual(events[-1], ("CoUninitialize", None))

    def test_reveal_in_explorer_rejects_different_directories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d1 = Path(tmp) / "dir1"
            d2 = Path(tmp) / "dir2"
            d1.mkdir()
            d2.mkdir()
            f1 = d1 / "a.txt"
            f2 = d2 / "b.txt"
            f1.write_text("1", encoding="utf-8")
            f2.write_text("2", encoding="utf-8")
            res = win32_shell.reveal_in_explorer([str(f1), str(f2)])
            self.assertFalse(res["ok"])
            self.assertEqual(res["error_code"], "DIFFERENT_DIRECTORIES")

    def test_reveal_in_explorer_fallback_uses_no_window_and_shell_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f1 = Path(tmp) / "demo file.txt"
            f1.write_text("ok", encoding="utf-8")
            with (
                mock.patch.object(
                    win32_shell, "_shell_open_folder_and_select", side_effect=OSError("IL failed")
                ),
                mock.patch.object(subprocess, "Popen") as mocked_popen,
            ):
                res = win32_shell.reveal_in_explorer(str(f1))
                self.assertTrue(res["ok"])
                mocked_popen.assert_called_once()
                call_args, call_kwargs = mocked_popen.call_args
                self.assertEqual(call_args[0], f'explorer.exe /select,"{f1}"')
                self.assertFalse(call_kwargs["shell"])
                self.assertEqual(call_kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)

    @unittest.skipUnless(sys.platform == "win32", "Windows-only ctypes check")
    def test_win32_ctypes_64bit_signatures(self) -> None:
        apis = win32_shell._get_win32_apis()
        shell32 = apis["shell32"]
        kernel32 = apis["kernel32"]
        user32 = apis["user32"]

        self.assertIs(shell32.ILCreateFromPathW.restype, ctypes.c_void_p)
        self.assertIs(shell32.ILFindLastID.restype, ctypes.c_void_p)
        self.assertIs(shell32.ILFree.restype, None)
        self.assertIs(shell32.SHOpenFolderAndSelectItems.restype, ctypes.c_long)

        self.assertIs(kernel32.GlobalAlloc.restype, wintypes.HGLOBAL)
        self.assertIs(kernel32.GlobalLock.restype, ctypes.c_void_p)
        self.assertIs(user32.SetClipboardData.restype, wintypes.HANDLE)
        self.assertIs(user32.GetClipboardData.restype, wintypes.HANDLE)

    @unittest.skipUnless(sys.platform == "win32", "Windows-only clipboard test")
    def test_win32_clipboard_roundtrip_and_restore(self) -> None:
        original = win32_shell.read_clipboard_text()
        sample = r"D:\Work\Reports\交付测试 文件 2026.xlsx"
        try:
            res = win32_shell.copy_to_clipboard(sample)
            self.assertTrue(res["ok"], msg=res.get("message"))
            self.assertEqual(win32_shell.read_clipboard_text(), sample)
        finally:
            if original is not None:
                win32_shell.copy_to_clipboard(original)


class LedgerTests(unittest.TestCase):
    """Ledger persistence, deduplication, anti-downgrade, noise filtering, and query engine."""

    def test_noise_path_filter(self) -> None:
        data_dir = r"C:\Users\Example\.gemini\plugin-data\file-delivery"
        noisy = [
            r"D:\repo\.git\HEAD",
            r"D:\repo\node_modules\pkg\index.js",
            r"D:\repo\__pycache__\a.cpython-314.pyc",
            r"D:\repo\.venv\Lib\site.py",
            r"D:\work\.system_generated\logs\out.txt",
            r"D:\work\~$财务报表.xlsx",
            r"D:\work\.~lock.report.docx#",
            r"D:\work\draft.tmp",
            r"D:\work\Thumbs.db",
            rf"{data_dir}\ledger.jsonl",
        ]
        for p in noisy:
            with self.subTest(path=p):
                self.assertTrue(is_noise_path(p, data_dir=data_dir))

        clean = [
            r"D:\work\季度汇总.xlsx",
            r"D:\work\exports\summary.pdf",
            r"C:\Users\Example\Documents\结果页.html",
        ]
        for p in clean:
            with self.subTest(path=p):
                self.assertFalse(is_noise_path(p, data_dir=data_dir))

    def test_dedup_and_anti_downgrade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            f1 = Path(tmp) / "交付报告.xlsx"
            f1.write_bytes(b"123456")

            ledger = Ledger(data_dir)
            ledger.record_entries(
                [
                    {
                        "path": str(f1),
                        "source": "delivered",
                        "label": "Q4 经营报表",
                        "note": "含透视表",
                        "recorded_at": "2026-12-28T10:00:00+08:00",
                    }
                ]
            )
            # Subsequent auto edit with different casing must NOT downgrade source or erase label/note
            ledger.record_entries(
                [
                    {
                        "path": str(f1).lower(),
                        "source": "auto",
                        "recorded_at": "2026-12-28T10:05:00+08:00",
                    }
                ]
            )
            items = ledger.list_all_items()
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["source"], "delivered")
            self.assertEqual(items[0]["label"], "Q4 经营报表")
            self.assertEqual(items[0]["note"], "含透视表")
            self.assertEqual(items[0]["recorded_at"], "2026-12-28T10:05:00+08:00")

    def test_query_filter_sort_pagination_suggestions_and_remove(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            out_dir = Path(tmp) / "deliverables"
            out_dir.mkdir()

            f_xlsx = out_dir / "销售报表.xlsx"
            f_pdf = out_dir / "项目总结.pdf"
            f_md = out_dir / "草稿笔记.md"
            f_missing = out_dir / "已移除文档.docx"
            f_xlsx.write_bytes(b"excel-data")
            f_pdf.write_bytes(b"pdf-data")
            f_md.write_text("# draft", encoding="utf-8")

            ledger = Ledger(data_dir)
            ledger.record_entries(
                [
                    {
                        "path": str(f_xlsx),
                        "source": "delivered",
                        "label": "华东销售报表",
                        "recorded_at": "2026-12-28T09:00:00+08:00",
                    },
                    {
                        "path": str(f_pdf),
                        "source": "delivered",
                        "recorded_at": "2026-12-28T10:00:00+08:00",
                    },
                    {
                        "path": str(f_md),
                        "source": "auto",
                        "recorded_at": "2026-12-28T11:00:00+08:00",
                    },
                    {
                        "path": str(f_missing),
                        "source": "auto",
                        "recorded_at": "2026-12-28T12:00:00+08:00",
                    },
                ]
            )

            # Default delivered_first sort + page_size=2
            page1 = ledger.query_files(page=1, page_size=2)
            self.assertEqual(page1["mode"], "shelf")
            self.assertEqual(page1["total"], 4)
            self.assertEqual(page1["total_pages"], 2)
            self.assertEqual(page1["range_start"], 1)
            self.assertEqual(page1["range_end"], 2)
            self.assertEqual(page1["source_counts"], {"all": 4, "delivered": 2, "auto": 2})
            self.assertEqual([it["name"] for it in page1["items"]], ["项目总结.pdf", "销售报表.xlsx"])

            # available_extensions only contains real extensions
            ext_map = {e["ext"]: e["count"] for e in page1["available_extensions"]}
            self.assertEqual(ext_map, {".xlsx": 1, ".pdf": 1, ".md": 1, ".docx": 1})
            self.assertNotIn(".pptx", ext_map)

            # Suggestions contain real labels/names/dirs/extensions
            self.assertIn("华东销售报表", page1["suggestions"])
            self.assertIn("deliverables", page1["suggestions"])
            self.assertIn(".xlsx", page1["suggestions"])

            # Batch groups contains the 3 existing files in deliverables/ (not the missing one)
            self.assertEqual(len(page1["batch_groups"]), 1)
            self.assertEqual(page1["batch_groups"][0]["count"], 3)

            # Search + hide_missing + ext_filter
            res_q = ledger.query_files(query="华东 xlsx", hide_missing=True)
            self.assertEqual(res_q["total"], 1)
            self.assertEqual(res_q["items"][0]["name"], "销售报表.xlsx")

            res_ext = ledger.query_files(ext_filter="pdf")
            self.assertEqual(res_ext["total"], 1)
            self.assertEqual(res_ext["items"][0]["ext"], ".pdf")

            res_hide = ledger.query_files(hide_missing=True, sort_by="recent")
            self.assertEqual(res_hide["total"], 3)
            self.assertEqual(res_hide["items"][0]["name"], "草稿笔记.md")

            # Remove entry must NOT delete the file on disk
            self.assertTrue(ledger.is_whitelisted(str(f_md)))
            self.assertTrue(ledger.remove_entry(str(f_md)))
            self.assertFalse(ledger.is_whitelisted(str(f_md)))
            self.assertTrue(f_md.exists(), "remove_entry must NEVER delete files on disk!")

    def test_corrupted_jsonl_recovery_compaction_and_empty_pagination(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            data_dir.mkdir()
            f1 = Path(tmp) / "恢复测试.xlsx"
            f1.write_text("ok", encoding="utf-8")

            ledger = Ledger(data_dir)
            # Empty shelf contract
            empty = ledger.query_files(page=99, page_size=20)
            self.assertEqual(empty["total"], 0)
            self.assertEqual(empty["total_pages"], 1)
            self.assertEqual(empty["page"], 1)
            self.assertEqual(empty["range_start"], 0)
            self.assertEqual(empty["range_end"], 0)
            self.assertEqual(empty["items"], [])

            # Inject corrupted JSON lines alongside valid line
            ledger.ledger_path.write_text(
                "{broken json line\n"
                + json.dumps({"op": "upsert", "path": str(f1), "source": "delivered"}, ensure_ascii=False)
                + "\n"
                + "not-an-object\n",
                encoding="utf-8",
            )
            items = ledger.list_all_items()
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["name"], "恢复测试.xlsx")

            # Verify out-of-range page clamps to total_pages and None args do not crash
            clamped = ledger.query_files(page=50, page_size=10)
            self.assertEqual(clamped["page"], 1)
            self.assertEqual(clamped["total_pages"], 1)


class McpServerProtocolTests(unittest.TestCase):
    """End-to-end stdio JSON-RPC 2.0 tests and tool contract verification."""

    def test_stdio_end_to_end_protocol_and_security(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "ledger_data"
            html_file = Path(tmp) / "app.html"
            html_file.write_text("<!doctype html><html><body>交付文件柜测试</body></html>", encoding="utf-8")

            f1 = Path(tmp) / "周报.docx"
            f2 = Path(tmp) / "指标表.xlsx"
            f_exe = Path(tmp) / "setup.exe"
            f_unlisted = Path(tmp) / "unlisted.txt"
            f1.write_text("docx", encoding="utf-8")
            f2.write_text("xlsx", encoding="utf-8")
            f_exe.write_bytes(b"MZ")
            f_unlisted.write_text("secret", encoding="utf-8")

            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-u",
                    str(PLUGIN_DIR / "server.py"),
                    "--data-dir",
                    str(data_dir),
                    "--html-path",
                    str(html_file),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env={**os.environ, "PYTHONUTF8": "1"},
            )
            assert proc.stdin is not None and proc.stdout is not None

            def rpc(msg: dict[str, object]) -> dict[str, object]:
                line = json.dumps(msg, ensure_ascii=False).encode("utf-8") + b"\n"
                proc.stdin.write(line)
                proc.stdin.flush()
                raw = proc.stdout.readline()
                self.assertTrue(raw, "Server unexpectedly closed stdout")
                return json.loads(raw.decode("utf-8"))

            try:
                # 1. initialize
                init_resp = rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18", "capabilities": {}},
                    }
                )
                init_res = init_resp["result"]
                self.assertEqual(init_res["protocolVersion"], "2025-06-18")
                self.assertIn("resources", init_res["capabilities"])
                self.assertIn("tools", init_res["capabilities"])

                # Notification (must not emit a response)
                proc.stdin.write(
                    json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode("utf-8")
                    + b"\n"
                )
                proc.stdin.flush()

                # 2. ping
                ping_resp = rpc({"jsonrpc": "2.0", "id": 2, "method": "ping"})
                self.assertEqual(ping_resp["result"], {})

                # 3. tools/list and _meta verification
                tools_resp = rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
                tools = {t["name"]: t for t in tools_resp["result"]["tools"]}
                self.assertEqual(
                    set(tools.keys()),
                    {
                        "deliver_files",
                        "open_file_shelf",
                        "app_list_files",
                        "app_open_default",
                        "app_reveal_in_explorer",
                        "app_copy_path",
                        "app_remove_entry",
                    },
                )
                self.assertEqual(tools["deliver_files"]["_meta"]["ui"]["resourceUri"], APP_URI)
                shelf_meta = tools["open_file_shelf"]["_meta"]
                self.assertEqual(shelf_meta["ui"]["resourceUri"], APP_URI)
                self.assertEqual(
                    shelf_meta["com.google.antigravity/ui"]["entrypoints"],
                    [
                        {"type": "aux_pane", "title": "交付文件柜", "hideFloatingComposer": True},
                        {"type": "global", "title": "交付文件柜"},
                    ],
                )
                for app_tool in (
                    "app_list_files",
                    "app_open_default",
                    "app_reveal_in_explorer",
                    "app_copy_path",
                    "app_remove_entry",
                ):
                    self.assertEqual(tools[app_tool]["_meta"]["ui"]["visibility"], ["app"])

                # Ensure every tool inputSchema avoids Gemini-incompatible JSON Schema combinators
                forbidden_schema_keys = {"oneOf", "anyOf", "allOf", "$ref"}

                def _assert_flat_schema(node: object, path_label: str) -> None:
                    if isinstance(node, dict):
                        bad = forbidden_schema_keys.intersection(node.keys())
                        self.assertFalse(bad, msg=f"{path_label} contains forbidden schema keys: {bad}")
                        for k, v in node.items():
                            _assert_flat_schema(v, f"{path_label}.{k}")
                    elif isinstance(node, list):
                        for idx, elem in enumerate(node):
                            _assert_flat_schema(elem, f"{path_label}[{idx}]")

                for t_name, t_def in tools.items():
                    _assert_flat_schema(t_def["inputSchema"], f"{t_name}.inputSchema")

                files_items_schema = tools["deliver_files"]["inputSchema"]["properties"]["files"]["items"]
                self.assertEqual(files_items_schema["type"], "object")
                self.assertEqual(files_items_schema["required"], ["path"])

                # 4. resources/list & resources/read
                res_list = rpc({"jsonrpc": "2.0", "id": 4, "method": "resources/list"})
                res_entry = res_list["result"]["resources"][0]
                self.assertEqual(res_entry["uri"], APP_URI)
                self.assertEqual(res_entry["mimeType"], APP_MIME)
                self.assertFalse(res_entry["_meta"]["ui"]["prefersBorder"])
                self.assertFalse(res_entry["_meta"]["com.google.antigravity/ui"]["scrollable"])

                res_read = rpc(
                    {"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {"uri": APP_URI}}
                )
                content0 = res_read["result"]["contents"][0]
                self.assertEqual(content0["mimeType"], APP_MIME)
                self.assertIn("交付文件柜测试", content0["text"])

                # 5. deliver_files (with object item, string item, exe, and UNC invalid item)
                deliv_resp = rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": 6,
                        "method": "tools/call",
                        "params": {
                            "name": "deliver_files",
                            "arguments": {
                                "title": "本周成果交付",
                                "summary": "共 3 个有效文件",
                                "files": [
                                    {"path": str(f1), "label": "本周工作周报", "note": "已校对"},
                                    str(f2),
                                ],
                                "paths": [str(f_exe), r"\\evil\share\payload.xlsx"],
                            },
                        },
                    }
                )
                sc = deliv_resp["result"]["structuredContent"]
                self.assertEqual(sc["mode"], "inline")
                self.assertEqual(sc["title"], "本周成果交付")
                self.assertEqual(sc["total_count"], 4)
                self.assertEqual(len(sc["batch_groups"]), 1)
                self.assertEqual(sc["batch_groups"][0]["count"], 3)

                by_name = {it["name"]: it for it in sc["items"]}
                self.assertEqual(by_name["周报.docx"]["safety_status"], "safe_file")
                self.assertTrue(by_name["周报.docx"]["uri"].startswith("file:///"))
                self.assertEqual(by_name["setup.exe"]["safety_status"], "blocked_executable")
                self.assertTrue(by_name["setup.exe"]["block_reason"])
                self.assertEqual(by_name["payload.xlsx"]["safety_status"], "invalid_path")

                # Verify all 18 FileItem contract fields exist
                required_fields = {
                    "id",
                    "path",
                    "uri",
                    "name",
                    "dir",
                    "ext",
                    "label",
                    "note",
                    "source",
                    "conversation_id",
                    "size_bytes",
                    "mtime_iso",
                    "recorded_at",
                    "exists",
                    "parent_exists",
                    "is_dir",
                    "safety_status",
                    "block_reason",
                }
                for item in sc["items"]:
                    self.assertTrue(required_fields.issubset(item.keys()))

                # 6. open_file_shelf with empty {} arguments (entrypoint contract!)
                shelf_resp = rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": 7,
                        "method": "tools/call",
                        "params": {"name": "open_file_shelf", "arguments": {}},
                    }
                )
                shelf_sc = shelf_resp["result"]["structuredContent"]
                self.assertEqual(shelf_sc["mode"], "shelf")
                self.assertEqual(shelf_sc["total"], 3)  # invalid UNC was NOT added to ledger
                self.assertEqual(shelf_sc["source_counts"]["delivered"], 3)

                # 7. Whitelist & executable guardrails on app_* tools
                open_unlisted = rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": 8,
                        "method": "tools/call",
                        "params": {"name": "app_open_default", "arguments": {"path": str(f_unlisted)}},
                    }
                )
                self.assertFalse(open_unlisted["result"]["structuredContent"]["ok"])
                self.assertEqual(
                    open_unlisted["result"]["structuredContent"]["error_code"], "NOT_WHITELISTED"
                )

                open_exe = rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": 9,
                        "method": "tools/call",
                        "params": {"name": "app_open_default", "arguments": {"path": str(f_exe)}},
                    }
                )
                self.assertFalse(open_exe["result"]["structuredContent"]["ok"])
                self.assertEqual(
                    open_exe["result"]["structuredContent"]["error_code"], "BLOCKED_EXECUTABLE"
                )

                reveal_unlisted = rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": 10,
                        "method": "tools/call",
                        "params": {
                            "name": "app_reveal_in_explorer",
                            "arguments": {"paths": [str(f1), str(f_unlisted)]},
                        },
                    }
                )
                self.assertFalse(reveal_unlisted["result"]["structuredContent"]["ok"])
                self.assertEqual(
                    reveal_unlisted["result"]["structuredContent"]["error_code"], "NOT_WHITELISTED"
                )

                copy_unlisted = rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": 11,
                        "method": "tools/call",
                        "params": {"name": "app_copy_path", "arguments": {"path": str(f_unlisted)}},
                    }
                )
                self.assertFalse(copy_unlisted["result"]["structuredContent"]["ok"])
                self.assertEqual(
                    copy_unlisted["result"]["structuredContent"]["error_code"], "NOT_WHITELISTED"
                )

                # 8. Remove entry deletes only from ledger, never from disk
                rm_resp = rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": 12,
                        "method": "tools/call",
                        "params": {"name": "app_remove_entry", "arguments": {"path": str(f2)}},
                    }
                )
                self.assertTrue(rm_resp["result"]["structuredContent"]["ok"])
                self.assertTrue(f2.exists())

                list_after = rpc(
                    {
                        "jsonrpc": "2.0",
                        "id": 13,
                        "method": "tools/call",
                        "params": {"name": "app_list_files", "arguments": {}},
                    }
                )
                self.assertEqual(list_after["result"]["structuredContent"]["total"], 2)
            finally:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
                proc.wait(timeout=5)
                stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
                if proc.stdout:
                    proc.stdout.close()
                if proc.stderr:
                    proc.stderr.close()
                self.assertEqual(proc.returncode, 0, msg=f"stderr: {stderr_out}")

    def test_in_process_whitelisted_action_dispatch_mocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data"
            f1 = Path(tmp) / "成果.pdf"
            f1.write_text("pdf", encoding="utf-8")
            env_html = Path(tmp) / "env_app.html"
            env_html.write_text("<html>env-override</html>", encoding="utf-8")

            srv = FileDeliveryServer(data_dir=data_dir, html_path=Path(tmp) / "missing.html")
            # Missing HTML yields -32002
            err_resp = srv.handle_message(
                {"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": APP_URI}}
            )
            assert err_resp is not None
            self.assertEqual(err_resp["error"]["code"], -32002)

            # FILE_DELIVERY_APP_HTML env override
            with mock.patch.dict(os.environ, {"FILE_DELIVERY_APP_HTML": str(env_html)}):
                srv_env = FileDeliveryServer(data_dir=data_dir)
                read_resp = srv_env.handle_message(
                    {"jsonrpc": "2.0", "id": 10, "method": "resources/read", "params": {"uri": APP_URI}}
                )
                assert read_resp is not None
                self.assertIn("env-override", read_resp["result"]["contents"][0]["text"])

            srv.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "deliver_files", "arguments": {"paths": [str(f1)]}},
                }
            )
            with mock.patch.object(
                win32_shell,
                "open_default",
                return_value={"ok": True, "path": str(f1), "message": "ok"},
            ) as mocked_open:
                resp = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "app_open_default", "arguments": {"path": str(f1)}},
                    }
                )
                assert resp is not None
                self.assertTrue(resp["result"]["structuredContent"]["ok"])
                mocked_open.assert_called_once_with(str(f1))

            with mock.patch.object(
                win32_shell,
                "reveal_in_explorer",
                return_value={"ok": True, "revealed_count": 1, "fallback_parent": False, "message": "ok"},
            ) as mocked_reveal:
                resp = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 4,
                        "method": "tools/call",
                        "params": {"name": "app_reveal_in_explorer", "arguments": {"path": str(f1)}},
                    }
                )
                assert resp is not None
                self.assertTrue(resp["result"]["structuredContent"]["ok"])
                mocked_reveal.assert_called_once_with([str(f1)])

            with mock.patch.object(
                win32_shell,
                "copy_to_clipboard",
                return_value={"ok": True, "path": str(f1), "message": "ok"},
            ) as mocked_copy:
                resp = srv.handle_message(
                    {
                        "jsonrpc": "2.0",
                        "id": 5,
                        "method": "tools/call",
                        "params": {"name": "app_copy_path", "arguments": {"path": str(f1)}},
                    }
                )
                assert resp is not None
                self.assertTrue(resp["result"]["structuredContent"]["ok"])
                mocked_copy.assert_called_once_with(str(f1))


class HookRecordTests(unittest.TestCase):
    """PostToolUse hook_record.py subprocess integration tests."""

    def _run_hook(self, raw_stdin: bytes, data_dir: Path) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [sys.executable, "-X", "utf8", str(PLUGIN_DIR / "hook_record.py")],
            input=raw_stdin,
            capture_output=True,
            cwd=str(PLUGIN_DIR),
            env={**os.environ, "PLUGIN_DATA": str(data_dir)},
            timeout=10,
            check=False,
        )

    def test_hook_records_write_tools_and_skips_errors_noise_and_reads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "plugin_data"
            f_ok1 = Path(tmp) / "分析结果.md"
            f_ok2 = Path(tmp) / "导出表.csv"
            f_err = Path(tmp) / "failed.md"
            f_read = Path(tmp) / "read_only.md"
            f_noise = Path(tmp) / "node_modules" / "pkg" / "index.js"
            f_ok1.write_text("ok1", encoding="utf-8")
            f_ok2.write_text("ok2", encoding="utf-8")

            # 1. Valid write_file with Path
            p1 = self._run_hook(
                json.dumps(
                    {
                        "conversationId": "conv-1",
                        "hookEventName": "PostToolUse",
                        "toolCall": {"name": "write_file", "args": {"Path": str(f_ok1)}},
                    },
                    ensure_ascii=False,
                ).encode("utf-8"),
                data_dir,
            )
            self.assertEqual(p1.returncode, 0)
            self.assertEqual(p1.stdout.decode("utf-8").strip(), "{}")

            # 2. Valid replace_file_content with TargetFile
            p2 = self._run_hook(
                json.dumps(
                    {
                        "conversationId": "conv-1",
                        "hookEventName": "PostToolUse",
                        "toolCall": {"name": "replace_file_content", "args": {"TargetFile": str(f_ok2)}},
                    },
                    ensure_ascii=False,
                ).encode("utf-8"),
                data_dir,
            )
            self.assertEqual(p2.returncode, 0)
            self.assertEqual(p2.stdout.decode("utf-8").strip(), "{}")

            # 3. Tool with non-empty error must be skipped
            p3 = self._run_hook(
                json.dumps(
                    {
                        "error": "permission denied",
                        "toolCall": {"name": "write_file", "args": {"Path": str(f_err)}},
                    }
                ).encode("utf-8"),
                data_dir,
            )
            self.assertEqual(p3.returncode, 0)
            self.assertEqual(p3.stdout.decode("utf-8").strip(), "{}")

            # 4. Noise path must be skipped
            p4 = self._run_hook(
                json.dumps(
                    {
                        "toolCall": {"name": "write_file", "args": {"Path": str(f_noise)}},
                    }
                ).encode("utf-8"),
                data_dir,
            )
            self.assertEqual(p4.returncode, 0)
            self.assertEqual(p4.stdout.decode("utf-8").strip(), "{}")

            # 5. Read tool must be skipped
            p5 = self._run_hook(
                json.dumps(
                    {
                        "toolCall": {"name": "read_file", "args": {"Path": str(f_read)}},
                    }
                ).encode("utf-8"),
                data_dir,
            )
            self.assertEqual(p5.returncode, 0)
            self.assertEqual(p5.stdout.decode("utf-8").strip(), "{}")

            # 6. Malformed JSON must fail open with {} and exit 0
            p6 = self._run_hook(b"{not-valid-json", data_dir)
            self.assertEqual(p6.returncode, 0)
            self.assertEqual(p6.stdout.decode("utf-8").strip(), "{}")

            ledger = Ledger(data_dir)
            names = sorted(it["name"] for it in ledger.list_all_items())
            self.assertEqual(names, ["分析结果.md", "导出表.csv"])
            self.assertTrue(all(it["source"] == "auto" for it in ledger.list_all_items()))

    def test_hook_does_not_downgrade_delivered_item(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "plugin_data"
            f1 = Path(tmp) / "终稿.md"
            f1.write_text("v1", encoding="utf-8")

            ledger = Ledger(data_dir)
            ledger.record_entries([{"path": str(f1), "source": "delivered", "label": "正式终稿"}])
            count = hook_record.process_hook_payload(
                {"toolCall": {"name": "edit_file", "args": {"path": str(f1)}}},
                data_dir=data_dir,
            )
            self.assertEqual(count, 1)
            items = ledger.list_all_items()
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["source"], "delivered")
            self.assertEqual(items[0]["label"], "正式终稿")


class PluginManifestAndEncodingTests(unittest.TestCase):
    """Static validation for Antigravity plugin specs, Windows commands, and UTF-8 LF hygiene."""

    def test_plugin_json_valid_fields_only(self) -> None:
        allowed = {
            "name",
            "description",
            "logo",
            "suggestedPrompts",
            "displayName",
            "version",
            "author",
            "homepage",
            "repository",
            "disabled",
        }
        data = json.loads((PLUGIN_DIR / "plugin.json").read_text(encoding="utf-8"))
        self.assertTrue(set(data.keys()).issubset(allowed))
        self.assertEqual(data["name"], "file-delivery")
        self.assertEqual(data["logo"], "assets/logo.svg")
        self.assertLessEqual(len(data.get("suggestedPrompts", [])), 3)

    def test_mcp_config_and_hooks_windows_python_constraints(self) -> None:
        mcp_cfg = json.loads((PLUGIN_DIR / "mcp_config.json").read_text(encoding="utf-8"))
        srv = mcp_cfg["mcpServers"]["file-delivery"]
        self.assertEqual(srv["command"], "python")
        self.assertEqual(srv["env"]["PYTHONUTF8"], "1")
        self.assertIn("${PLUGIN_ROOT}/server.py", srv["args"])
        self.assertIn("${PLUGIN_DATA}", srv["args"])

        hooks_cfg = json.loads((PLUGIN_DIR / "hooks.json").read_text(encoding="utf-8"))
        hook_entry = hooks_cfg["file-delivery-auto-record"]
        post_group = hook_entry["PostToolUse"][0]
        self.assertIn("write_file", post_group["matcher"])
        self.assertNotIn("read_file", post_group["matcher"])
        cmd = post_group["hooks"][0]["command"]
        self.assertTrue(cmd.startswith("python "))
        for forbidden in ("python3", "bash", "pythonw.exe"):
            self.assertNotIn(forbidden, cmd)
            self.assertNotIn(forbidden, json.dumps(mcp_cfg))

    def test_agents_rule_size_and_utf8_no_bom_lf(self) -> None:
        agents_md = PLUGIN_DIR / "rules" / "AGENTS.md"
        raw_agents = agents_md.read_bytes()
        self.assertLess(len(raw_agents), 1500)

        owned_files = [
            REPO_ROOT / "README.md",
            REPO_ROOT / "README.zh-CN.md",
            REPO_ROOT / "LICENSE",
            REPO_ROOT / "CHANGELOG.md",
            REPO_ROOT / "CONTRIBUTING.md",
            REPO_ROOT / "SECURITY.md",
            REPO_ROOT / ".gitattributes",
            REPO_ROOT / ".gitignore",
            REPO_ROOT / ".github" / "workflows" / "ci.yml",
            REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml",
            REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "feature_request.yml",
            REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "config.yml",
            REPO_ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md",
            PLUGIN_DIR / "plugin.json",
            PLUGIN_DIR / "README.md",
            PLUGIN_DIR / "mcp_config.json",
            PLUGIN_DIR / "hooks.json",
            PLUGIN_DIR / "rules" / "AGENTS.md",
            PLUGIN_DIR / "skills" / "file-delivery" / "SKILL.md",
            PLUGIN_DIR / "assets" / "logo.svg",
            PLUGIN_DIR / "win32_shell.py",
            PLUGIN_DIR / "ledger.py",
            PLUGIN_DIR / "server.py",
            PLUGIN_DIR / "hook_record.py",
            REPO_ROOT / "scripts" / "install_plugin.ps1",
            REPO_ROOT / "scripts" / "uninstall_plugin.ps1",
            REPO_ROOT / "scripts" / "package_release.ps1",
            REPO_ROOT / "tests" / "test_backend.py",
        ]
        for fpath in owned_files:
            with self.subTest(file=str(fpath)):
                raw = fpath.read_bytes()
                self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "Must not have UTF-8 BOM")
                self.assertNotIn(b"\r\n", raw, "Must use LF line endings")
                raw.decode("utf-8")  # Valid UTF-8


if __name__ == "__main__":
    unittest.main(verbosity=2)
