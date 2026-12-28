"""PostToolUse hook script: auto-record written local files into ledger.jsonl.

Contract (Antigravity hooks.md):
- Reads camelCase JSON payload from stdin (UTF-8).
- Skips failed tool calls (error non-empty) and noise paths.
- Writes source="auto" entries into PLUGIN_DATA/ledger.jsonl.
- ALWAYS writes {} to stdout and exits 0 so it never blocks a conversation.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

_PLUGIN_DIR = Path(__file__).resolve().parent
if str(_PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_DIR))

from ledger import Ledger, is_noise_path, resolve_data_dir
from win32_shell import validate_path

_READ_ONLY_TOOLS: frozenset[str] = frozenset(
    {
        "read_file",
        "view_file",
        "view_file_outline",
        "view_code_item",
        "list_dir",
        "find_by_name",
        "grep_search",
    }
)

_PATH_ARG_KEYS: tuple[str, ...] = (
    "Path",
    "path",
    "TargetFile",
    "target_file",
    "AbsolutePath",
    "file_path",
    "FilePath",
)


def _extract_paths(args: dict[str, Any]) -> list[str]:
    paths: list[str] = []
    for key in _PATH_ARG_KEYS:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            paths.append(val)
        elif isinstance(val, list):
            for item in val:
                if isinstance(item, str) and item.strip():
                    paths.append(item)
    return paths


def process_hook_payload(payload: dict[str, Any], data_dir: str | Path | None = None) -> int:
    """Process one PostToolUse payload dict; return number of recorded entries."""
    if not isinstance(payload, dict):
        return 0

    # Skip failed tool calls
    err = payload.get("error")
    if err:
        return 0

    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return 0

    tool_name = str(tool_call.get("name") or "").strip().lower()
    if tool_name in _READ_ONLY_TOOLS:
        return 0

    args = tool_call.get("args")
    if not isinstance(args, dict):
        return 0

    raw_paths = _extract_paths(args)
    if not raw_paths:
        return 0

    resolved_dir = resolve_data_dir(str(data_dir) if data_dir is not None else None)
    conv_id = str(payload.get("conversationId") or "").strip()

    to_record: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in raw_paths:
        ok, clean, _ = validate_path(raw)
        if not ok:
            continue
        if is_noise_path(clean, data_dir=resolved_dir):
            continue
        key = clean.lower()
        if key in seen:
            continue
        seen.add(key)
        to_record.append(
            {
                "path": clean,
                "source": "auto",
                "conversation_id": conv_id,
            }
        )

    if not to_record:
        return 0

    recorded = Ledger(resolved_dir).record_entries(to_record)
    return len(recorded)


def _emit_empty_result() -> None:
    sys.stdout.buffer.write(b"{}\n")
    sys.stdout.buffer.flush()


def main() -> int:
    try:
        raw_bytes = sys.stdin.buffer.read()
        raw_text = raw_bytes.decode("utf-8", errors="replace").strip()
        if raw_text:
            payload = json.loads(raw_text)
            if isinstance(payload, dict):
                process_hook_payload(payload)
    except Exception as exc:  # noqa: BLE001
        try:
            sys.stderr.write(f"[file-delivery hook] ignored error: {exc!r}\n")
            sys.stderr.flush()
        except Exception:  # noqa: BLE001
            pass
    finally:
        _emit_empty_result()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
