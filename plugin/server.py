"""Stdio MCP JSON-RPC 2.0 Server for Antigravity File Delivery (交付文件柜).

Zero third-party dependencies (Python 3.14 stdlib only).
Strictly newline-delimited UTF-8 JSON-RPC 2.0 over stdin/stdout; logs go to stderr only.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any

# Ensure sibling modules are importable regardless of current working directory
_PLUGIN_DIR = Path(__file__).resolve().parent
if str(_PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_DIR))

from ledger import Ledger, compute_batch_groups, hydrate_file_item, now_iso, resolve_data_dir
import win32_shell

APP_URI = "ui://file-delivery/app.html"
APP_MIME = "text/html;profile=mcp-app"
MAX_APP_HTML_BYTES = 10 * 1024 * 1024  # 10 MiB MCP App limit

RESOURCE_META: dict[str, Any] = {
    "ui": {
        "prefersBorder": False,
    },
    "com.google.antigravity/ui": {
        "scrollable": False,
    },
}

DEFAULT_PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {
    "name": "file-delivery",
    "version": "0.1.0",
}


def _build_tools_manifest() -> list[dict[str, Any]]:
    """Return MCP tool definitions with SEP-1865 & Antigravity _meta."""
    shelf_query_props: dict[str, Any] = {
        "query": {
            "type": "string",
            "description": "按文件名、目录、备注或扩展名搜索",
        },
        "source_filter": {
            "type": "string",
            "enum": ["all", "delivered", "auto"],
            "description": "来源筛选：all=全部，delivered=正式交付，auto=自动记录",
        },
        "ext_filter": {
            "type": "string",
            "description": "扩展名筛选（如 .xlsx、.pdf，或 __dir__ 表示目录）",
        },
        "hide_missing": {
            "type": "boolean",
            "description": "是否隐藏已移动或删除的缺失文件",
        },
        "sort_by": {
            "type": "string",
            "enum": ["delivered_first", "recent", "name"],
            "description": "排序方式：delivered_first=正式交付置顶，recent=最新优先，name=按名称",
        },
        "page": {
            "type": "integer",
            "minimum": 1,
            "description": "页码（从 1 开始）",
        },
        "page_size": {
            "type": "integer",
            "minimum": 1,
            "maximum": 100,
            "description": "每页显示条数（默认 20）",
        },
    }

    return [
        {
            "name": "deliver_files",
            "title": "交付成果文件卡片",
            "description": (
                "将本轮正式交付的成果文件或文件夹收录进交付文件柜，并在对话中渲染一张内联交付卡片，"
                "支持默认程序打开、资源管理器高亮定位（含同目录批量高亮）、复制路径与内置预览。"
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "files": {
                        "type": "array",
                        "description": "待交付文件对象列表（每项包含 path，可选 label 与 note）；若仅传纯路径数组请使用 paths",
                        "items": {
                            "type": "object",
                            "properties": {
                                "path": {"type": "string", "description": "本地文件或目录绝对路径"},
                                "label": {"type": "string", "description": "可选中文展示名称"},
                                "note": {"type": "string", "description": "可选交付备注"},
                            },
                            "required": ["path"],
                        },
                    },
                    "paths": {
                        "type": "array",
                        "description": "待交付绝对路径字符串列表（可与 files 配合或单独使用）",
                        "items": {"type": "string"},
                    },
                    "title": {
                        "type": "string",
                        "description": "内联交付卡片标题（默认：结果文件交付）",
                    },
                    "summary": {
                        "type": "string",
                        "description": "本批交付文件的简短说明",
                    },
                    "conversation_id": {
                        "type": "string",
                        "description": "可选对话 ID",
                    },
                },
            },
            "_meta": {
                "ui": {
                    "resourceUri": APP_URI,
                }
            },
        },
        {
            "name": "open_file_shelf",
            "title": "交付文件柜",
            "description": (
                "打开交付文件柜视图，集中浏览、搜索、筛选与操作所有正式交付和自动记录的本地文件。"
            ),
            "inputSchema": {
                "type": "object",
                "properties": shelf_query_props,
            },
            "_meta": {
                "ui": {
                    "resourceUri": APP_URI,
                },
                "com.google.antigravity/ui": {
                    "entrypoints": [
                        {
                            "type": "aux_pane",
                            "title": "交付文件柜",
                            "hideFloatingComposer": True,
                        },
                        {
                            "type": "global",
                            "title": "交付文件柜",
                        },
                    ]
                },
            },
        },
        {
            "name": "app_list_files",
            "title": "查询交付文件柜列表",
            "description": "仅供 MCP App 界面调用：查询、筛选、排序与分页获取交付文件柜记录。",
            "inputSchema": {
                "type": "object",
                "properties": shelf_query_props,
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
        {
            "name": "app_open_default",
            "title": "默认程序打开文件",
            "description": "仅供 MCP App 界面调用：用系统默认程序打开白名单内的本地文件或文件夹。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件或目录绝对路径"},
                },
                "required": ["path"],
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
        {
            "name": "app_reveal_in_explorer",
            "title": "在资源管理器高亮定位",
            "description": "仅供 MCP App 界面调用：在资源管理器中定位单个文件或同时高亮选中同目录多个文件。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "单个绝对路径"},
                    "paths": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "同目录多个绝对路径列表",
                    },
                },
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
        {
            "name": "app_copy_path",
            "title": "复制文件路径",
            "description": "仅供 MCP App 界面调用：将白名单内文件路径直接写入系统剪贴板。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "绝对路径"},
                },
                "required": ["path"],
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
        {
            "name": "app_remove_entry",
            "title": "移除台账记录",
            "description": "仅供 MCP App 界面调用：仅从交付文件柜移除记录，绝不删除本地文件。",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "要移除记录的路径"},
                },
                "required": ["path"],
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
    ]


class FileDeliveryServer:
    """Core JSON-RPC 2.0 request handler for the File Delivery MCP server."""

    def __init__(self, data_dir: str | Path, html_path: str | Path | None = None) -> None:
        self.ledger = Ledger(data_dir)
        self.html_path = self._resolve_html_path(html_path)
        self.tools = _build_tools_manifest()
        self._tool_names = {t["name"] for t in self.tools}

    @staticmethod
    def _resolve_html_path(explicit: str | Path | None) -> Path:
        if explicit:
            return Path(explicit)
        env_path = (os.environ.get("FILE_DELIVERY_APP_HTML") or "").strip()
        if env_path:
            return Path(env_path)
        return _PLUGIN_DIR / "assets" / "app.html"

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        """Process one JSON-RPC 2.0 message; return response dict or None for notifications."""
        if not isinstance(msg, dict):
            return self._error_response(None, -32600, "Invalid Request")

        req_id = msg.get("id")
        is_notification = "id" not in msg
        method = msg.get("method")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        if not isinstance(method, str):
            if is_notification:
                return None
            return self._error_response(req_id, -32600, "Invalid Request: missing method")

        # Notifications require no response
        if method.startswith("notifications/"):
            return None

        try:
            if method == "initialize":
                result = self._handle_initialize(params)
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.tools}
            elif method == "tools/call":
                result = self._handle_tools_call(params)
            elif method == "resources/list":
                result = self._handle_resources_list()
            elif method == "resources/templates/list":
                result = {"resourceTemplates": []}
            elif method == "resources/read":
                result = self._handle_resources_read(params)
            else:
                if is_notification:
                    return None
                return self._error_response(req_id, -32601, f"Method not found: {method}")
        except _JsonRpcError as rpc_err:
            if is_notification:
                return None
            return self._error_response(req_id, rpc_err.code, rpc_err.message)
        except Exception as exc:  # noqa: BLE001
            self._log(f"Unhandled error in {method}: {exc!r}")
            if is_notification:
                return None
            return self._error_response(req_id, -32603, f"Internal error: {exc}")

        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _error_response(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        }

    @staticmethod
    def _log(text: str) -> None:
        try:
            sys.stderr.write(f"[file-delivery] {text}\n")
            sys.stderr.flush()
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _handle_initialize(params: dict[str, Any]) -> dict[str, Any]:
        client_ver = params.get("protocolVersion")
        negotiated = client_ver if isinstance(client_ver, str) and client_ver else DEFAULT_PROTOCOL_VERSION
        return {
            "protocolVersion": negotiated,
            "capabilities": {
                "tools": {"listChanged": False},
                "resources": {"subscribe": False, "listChanged": False},
            },
            "serverInfo": SERVER_INFO,
        }

    @staticmethod
    def _handle_resources_list() -> dict[str, Any]:
        return {
            "resources": [
                {
                    "uri": APP_URI,
                    "name": "file-delivery-app",
                    "title": "交付文件柜",
                    "description": "交付文件柜与内联成果文件交付卡片界面",
                    "mimeType": APP_MIME,
                    "_meta": RESOURCE_META,
                }
            ]
        }

    def _handle_resources_read(self, params: dict[str, Any]) -> dict[str, Any]:
        uri = params.get("uri")
        if uri != APP_URI:
            raise _JsonRpcError(-32002, f"Resource not found: {uri}")

        html_path = self.html_path
        if not html_path.is_file():
            raise _JsonRpcError(-32002, f"MCP App HTML not found at: {html_path}")

        raw_bytes = html_path.read_bytes()
        if not raw_bytes:
            raise _JsonRpcError(-32603, f"MCP App HTML is empty: {html_path}")
        if len(raw_bytes) > MAX_APP_HTML_BYTES:
            raise _JsonRpcError(-32603, "MCP App HTML exceeds 10 MiB limit")

        html_text = raw_bytes.decode("utf-8")
        return {
            "contents": [
                {
                    "uri": APP_URI,
                    "mimeType": APP_MIME,
                    "text": html_text,
                    "_meta": RESOURCE_META,
                }
            ]
        }

    def _handle_tools_call(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments")
        if not isinstance(name, str) or name not in self._tool_names:
            raise _JsonRpcError(-32601, f"Unknown tool: {name}")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise _JsonRpcError(-32602, "Tool arguments must be an object")

        if name == "deliver_files":
            return self._tool_deliver_files(arguments)
        if name in ("open_file_shelf", "app_list_files"):
            return self._tool_list_shelf(arguments, is_app_only=(name == "app_list_files"))
        if name == "app_open_default":
            return self._tool_app_open_default(arguments)
        if name == "app_reveal_in_explorer":
            return self._tool_app_reveal_in_explorer(arguments)
        if name == "app_copy_path":
            return self._tool_app_copy_path(arguments)
        if name == "app_remove_entry":
            return self._tool_app_remove_entry(arguments)

        raise _JsonRpcError(-32601, f"Unknown tool: {name}")

    @staticmethod
    def _tool_result(text: str, structured: dict[str, Any], is_error: bool = False) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": text}],
            "structuredContent": structured,
            "isError": is_error,
        }

    def _tool_deliver_files(self, args: dict[str, Any]) -> dict[str, Any]:
        title = str(args.get("title") or "").strip() or "结果文件交付"
        summary = str(args.get("summary") or "").strip()
        conversation_id = str(args.get("conversation_id") or "").strip()

        raw_specs: list[dict[str, str]] = []
        files_arg = args.get("files")
        if isinstance(files_arg, list):
            for entry in files_arg:
                if isinstance(entry, str):
                    raw_specs.append({"path": entry, "label": "", "note": ""})
                elif isinstance(entry, dict) and isinstance(entry.get("path"), str):
                    raw_specs.append(
                        {
                            "path": entry["path"],
                            "label": str(entry.get("label") or "").strip(),
                            "note": str(entry.get("note") or "").strip(),
                        }
                    )

        paths_arg = args.get("paths")
        if isinstance(paths_arg, list):
            for p in paths_arg:
                if isinstance(p, str):
                    raw_specs.append({"path": p, "label": "", "note": ""})

        # Deduplicate while preserving input order
        ordered_specs: list[tuple[str | None, dict[str, str]]] = []
        valid_index_by_key: dict[str, int] = {}
        ts = now_iso()

        for spec in raw_specs:
            raw_path = spec["path"]
            ok, clean_path, _ = win32_shell.validate_path(raw_path)
            if ok:
                key = clean_path.lower()
                if key in valid_index_by_key:
                    prev = ordered_specs[valid_index_by_key[key]][1]
                    if spec["label"] and not prev["label"]:
                        prev["label"] = spec["label"]
                    if spec["note"] and not prev["note"]:
                        prev["note"] = spec["note"]
                else:
                    valid_index_by_key[key] = len(ordered_specs)
                    ordered_specs.append(
                        (
                            key,
                            {
                                "path": clean_path,
                                "label": spec["label"],
                                "note": spec["note"],
                                "source": "delivered",
                                "conversation_id": conversation_id,
                                "recorded_at": ts,
                            },
                        )
                    )
            else:
                ordered_specs.append(
                    (
                        None,
                        {
                            "path": raw_path,
                            "label": spec["label"],
                            "note": spec["note"],
                            "source": "delivered",
                            "conversation_id": conversation_id,
                            "recorded_at": ts,
                        },
                    )
                )

        valid_entries = [spec for key, spec in ordered_specs if key is not None]
        recorded_items = self.ledger.record_entries(valid_entries)
        recorded_by_key = {it["path"].lower(): it for it in recorded_items}

        final_items: list[dict[str, Any]] = []
        for key, spec in ordered_specs:
            if key is not None and key in recorded_by_key:
                final_items.append(recorded_by_key[key])
            else:
                final_items.append(hydrate_file_item(spec))

        batch_groups = compute_batch_groups(final_items)
        structured = {
            "mode": "inline",
            "title": title,
            "summary": summary,
            "items": final_items,
            "batch_groups": batch_groups,
            "total_count": len(final_items),
        }

        if not final_items:
            text = f"「{title}」未包含可展示的文件路径。"
        else:
            valid_count = sum(1 for it in final_items if it["safety_status"] != "invalid_path")
            names_preview = "、".join(
                (it.get("label") or it["name"]) for it in final_items[:5]
            )
            more = f" 等共 {len(final_items)} 项" if len(final_items) > 5 else f"（共 {len(final_items)} 项）"
            text = f"已生成「{title}」交付卡片：{names_preview}{more}，已收录 {valid_count} 条有效记录至交付文件柜。"

        return self._tool_result(text, structured)

    def _tool_list_shelf(self, args: dict[str, Any], *, is_app_only: bool) -> dict[str, Any]:
        structured = self.ledger.query_files(
            query=str(args.get("query") or ""),
            source_filter=str(args.get("source_filter") or "all"),
            ext_filter=str(args.get("ext_filter") or ""),
            hide_missing=bool(args.get("hide_missing", False)),
            sort_by=str(args.get("sort_by") or "delivered_first"),
            page=args.get("page", 1),
            page_size=args.get("page_size", 20),
        )
        total = structured["total"]
        if is_app_only:
            text = f"交付文件柜共匹配 {total} 条记录（第 {structured['page']}/{structured['total_pages']} 页）。"
        else:
            text = (
                f"已打开交付文件柜：当前共 {structured['source_counts']['all']} 条记录"
                f"（正式交付 {structured['source_counts']['delivered']} 条，"
                f"自动记录 {structured['source_counts']['auto']} 条）。"
            )
        return self._tool_result(text, structured)

    def _tool_app_open_default(self, args: dict[str, Any]) -> dict[str, Any]:
        raw_path = args.get("path")
        ok, clean_path, reason = win32_shell.validate_path(raw_path)
        if not ok:
            res = {
                "ok": False,
                "error_code": "INVALID_PATH",
                "path": raw_path if isinstance(raw_path, str) else "",
                "message": reason,
            }
            return self._tool_result(res["message"], res)

        if not self.ledger.is_whitelisted(clean_path):
            res = {
                "ok": False,
                "error_code": "NOT_WHITELISTED",
                "path": clean_path,
                "message": "该路径不在交付文件柜记录中，拒绝执行打开操作",
            }
            return self._tool_result(res["message"], res)

        res = win32_shell.open_default(clean_path)
        return self._tool_result(res["message"], res)

    def _tool_app_reveal_in_explorer(self, args: dict[str, Any]) -> dict[str, Any]:
        targets: list[str] = []
        raw_paths = args.get("paths")
        if isinstance(raw_paths, list):
            for p in raw_paths:
                if isinstance(p, str):
                    targets.append(p)
        raw_single = args.get("path")
        if isinstance(raw_single, str) and raw_single:
            targets.append(raw_single)

        if not targets:
            res = {
                "ok": False,
                "error_code": "INVALID_PATH",
                "revealed_count": 0,
                "fallback_parent": False,
                "message": "未提供要定位的路径",
            }
            return self._tool_result(res["message"], res)

        clean_targets: list[str] = []
        for raw in targets:
            ok, clean, reason = win32_shell.validate_path(raw)
            if not ok:
                res = {
                    "ok": False,
                    "error_code": "INVALID_PATH",
                    "revealed_count": 0,
                    "fallback_parent": False,
                    "message": reason,
                }
                return self._tool_result(res["message"], res)
            if not self.ledger.is_whitelisted(clean):
                res = {
                    "ok": False,
                    "error_code": "NOT_WHITELISTED",
                    "revealed_count": 0,
                    "fallback_parent": False,
                    "message": f"路径不在交付文件柜白名单内：{clean}",
                }
                return self._tool_result(res["message"], res)
            clean_targets.append(clean)

        res = win32_shell.reveal_in_explorer(clean_targets)
        return self._tool_result(res["message"], res)

    def _tool_app_copy_path(self, args: dict[str, Any]) -> dict[str, Any]:
        raw_path = args.get("path")
        ok, clean_path, reason = win32_shell.validate_path(raw_path)
        if not ok:
            res = {
                "ok": False,
                "error_code": "INVALID_PATH",
                "path": raw_path if isinstance(raw_path, str) else "",
                "message": reason,
            }
            return self._tool_result(res["message"], res)

        if not self.ledger.is_whitelisted(clean_path):
            res = {
                "ok": False,
                "error_code": "NOT_WHITELISTED",
                "path": clean_path,
                "message": "该路径不在交付文件柜记录中，拒绝复制",
            }
            return self._tool_result(res["message"], res)

        res = win32_shell.copy_to_clipboard(clean_path)
        return self._tool_result(res["message"], res)

    def _tool_app_remove_entry(self, args: dict[str, Any]) -> dict[str, Any]:
        raw_path = args.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            res = {"ok": False, "message": "路径参数不能为空"}
            return self._tool_result(res["message"], res)

        removed = self.ledger.remove_entry(raw_path)
        if removed:
            res = {"ok": True, "message": "已从交付文件柜移除记录（未删除本地文件）"}
        else:
            res = {"ok": False, "message": "交付文件柜中未找到该记录"}
        return self._tool_result(res["message"], res)


class _JsonRpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _write_json_line(payload: dict[str, Any]) -> None:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
    sys.stdout.buffer.write(raw)
    sys.stdout.buffer.flush()


def run_stdio_loop(server: FileDeliveryServer) -> None:
    """Read newline-delimited UTF-8 JSON-RPC 2.0 requests from stdin and emit responses to stdout."""
    stdin_buf = sys.stdin.buffer
    while True:
        raw_line = stdin_buf.readline()
        if not raw_line:
            break
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            _write_json_line(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
            )
            continue

        response = server.handle_message(msg)
        if response is not None:
            _write_json_line(response)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Antigravity File Delivery MCP Server")
    parser.add_argument("--data-dir", dest="data_dir", default=None, help="Ledger data directory")
    parser.add_argument("--html-path", dest="html_path", default=None, help="Override MCP App HTML path")
    parsed = parser.parse_args(argv)

    data_dir = resolve_data_dir(parsed.data_dir)
    server = FileDeliveryServer(data_dir=data_dir, html_path=parsed.html_path)
    run_stdio_loop(server)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
