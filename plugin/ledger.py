"""Persistent file-delivery ledger, deduplication, noise filtering, and query engine."""

from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Iterator, Sequence

from win32_shell import (
    get_effective_extension,
    is_blocked_extension,
    normalize_path_key,
    to_file_uri,
    validate_path,
)

if sys.platform == "win32":
    import msvcrt
else:  # pragma: no cover
    msvcrt = None  # type: ignore[assignment]

NOISE_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".system_generated",
        ".git",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".cache",
        ".next",
        ".nuxt",
        ".parcel-cache",
        ".turbo",
        ".vite",
    }
)

NOISE_FILE_SUFFIXES: tuple[str, ...] = (
    ".tmp",
    ".temp",
    ".bak",
    ".swp",
    ".swo",
    ".part",
    ".crdownload",
    ".lock",
    ".pyc",
    ".pyo",
    ".pyd",
)

NOISE_FILE_NAMES: frozenset[str] = frozenset(
    {
        "desktop.ini",
        "thumbs.db",
        ".ds_store",
        "ledger.jsonl",
        "ledger.lock",
    }
)

COMPACT_LINE_THRESHOLD = 400


def now_iso() -> str:
    """Return local timezone-aware ISO-8601 timestamp string."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def resolve_data_dir(explicit_dir: str | None = None) -> Path:
    """Resolve persistent data directory consistently across server.py and hook_record.py."""
    candidate = (explicit_dir or "").strip()
    if not candidate:
        candidate = (os.environ.get("PLUGIN_DATA") or "").strip()
    if candidate:
        return Path(candidate)
    return Path.home() / ".gemini" / "plugin-data" / "file-delivery"


def is_noise_path(raw_path: str, data_dir: str | Path | None = None) -> bool:
    """Return True if a path should be ignored by the PostToolUse auto-record hook."""
    ok, clean_path, _ = validate_path(raw_path)
    if not ok:
        return True

    # Ignore files inside our own ledger data directory
    if data_dir is not None:
        try:
            data_resolved = os.path.normcase(os.path.abspath(str(data_dir))).rstrip("\\/")
            path_norm = os.path.normcase(clean_path)
            if path_norm == data_resolved or path_norm.startswith(data_resolved + "\\"):
                return True
        except OSError:
            pass

    parts = [p.lower() for p in Path(clean_path).parts]
    for seg in parts:
        if seg in NOISE_DIR_NAMES:
            return True

    filename = os.path.basename(clean_path).lower()
    if not filename:
        return True

    # Office & LibreOffice lock files
    if filename.startswith("~$") or filename.startswith(".~lock."):
        return True

    if filename in NOISE_FILE_NAMES:
        return True

    for suffix in NOISE_FILE_SUFFIXES:
        if filename.endswith(suffix):
            return True

    return False


def make_item_id(key: str) -> str:
    """Create a stable short ID for a canonical lowercase path key."""
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def hydrate_file_item(entry: dict[str, Any]) -> dict[str, Any]:
    """Build the shared FileItem contract dict with live filesystem metadata."""
    raw_path = str(entry.get("path") or "")
    source = "delivered" if entry.get("source") == "delivered" else "auto"
    label = str(entry.get("label") or "")
    note = str(entry.get("note") or "")
    conversation_id = str(entry.get("conversation_id") or "")
    recorded_at = str(entry.get("recorded_at") or now_iso())

    ok, clean_path, reason = validate_path(raw_path)
    if not ok:
        fallback_key = raw_path.lower() or "invalid"
        return {
            "id": make_item_id(fallback_key),
            "path": raw_path,
            "uri": "",
            "name": os.path.basename(raw_path) or raw_path or "(无效路径)",
            "dir": os.path.dirname(raw_path),
            "ext": "",
            "label": label,
            "note": note,
            "source": source,
            "conversation_id": conversation_id,
            "size_bytes": 0,
            "mtime_iso": "",
            "recorded_at": recorded_at,
            "exists": False,
            "parent_exists": False,
            "is_dir": False,
            "safety_status": "invalid_path",
            "block_reason": reason or "非法路径",
        }

    key = clean_path.lower()
    dir_path = os.path.dirname(clean_path)
    name = os.path.basename(clean_path) or clean_path
    exists = os.path.exists(clean_path)
    is_dir = exists and os.path.isdir(clean_path)
    parent_exists = bool(dir_path) and os.path.isdir(dir_path)

    size_bytes = 0
    mtime_iso = ""
    if exists:
        try:
            st = os.stat(clean_path)
            if not is_dir:
                size_bytes = int(st.st_size)
            mtime_iso = datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(
                timespec="seconds"
            )
        except OSError:
            pass

    ext = "" if is_dir else get_effective_extension(clean_path)
    block_reason = ""
    if not exists:
        safety_status = "missing"
        block_reason = "文件已移动或删除"
    elif is_dir:
        safety_status = "directory"
    elif is_blocked_extension(clean_path):
        safety_status = "blocked_executable"
        block_reason = f"安全策略禁止一键运行 {ext} 可执行或脚本文件，请先打开目录核验"
    else:
        safety_status = "safe_file"

    return {
        "id": make_item_id(key),
        "path": clean_path,
        "uri": to_file_uri(clean_path),
        "name": name,
        "dir": dir_path,
        "ext": ext,
        "label": label,
        "note": note,
        "source": source,
        "conversation_id": conversation_id,
        "size_bytes": size_bytes,
        "mtime_iso": mtime_iso,
        "recorded_at": recorded_at,
        "exists": exists,
        "parent_exists": parent_exists,
        "is_dir": is_dir,
        "safety_status": safety_status,
        "block_reason": block_reason,
    }


def compute_batch_groups(items: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group existing items sharing the same parent directory when count >= 2."""
    grouped: dict[str, tuple[str, list[str]]] = {}
    for item in items:
        if not item.get("exists"):
            continue
        dir_path = str(item.get("dir") or "")
        path = str(item.get("path") or "")
        if not dir_path or not path:
            continue
        dir_key = dir_path.lower()
        if dir_key not in grouped:
            grouped[dir_key] = (dir_path, [path])
        else:
            existing_paths = grouped[dir_key][1]
            if path.lower() not in {p.lower() for p in existing_paths}:
                existing_paths.append(path)

    result = [
        {"dir": dir_display, "paths": paths, "count": len(paths)}
        for dir_display, paths in grouped.values()
        if len(paths) >= 2
    ]
    result.sort(key=lambda g: (-g["count"], g["dir"].lower()))
    return result


class Ledger:
    """Concurrency-safe JSONL ledger for delivered and auto-recorded files."""

    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)
        self.ledger_path = self.data_dir / "ledger.jsonl"
        self.lock_path = self.data_dir / "ledger.lock"

    def _ensure_dir(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _locked(self, timeout: float = 3.0) -> Iterator[None]:
        self._ensure_dir()
        f = open(self.lock_path, "a+b")
        locked = False
        try:
            f.seek(0, os.SEEK_END)
            if f.tell() == 0:
                f.write(b"0")
                f.flush()
            deadline = time.monotonic() + timeout
            while True:
                try:
                    f.seek(0)
                    if msvcrt is not None:
                        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    locked = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("获取台账文件锁超时")
                    time.sleep(0.015)
            yield
        finally:
            if locked and msvcrt is not None:
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
            f.close()

    def _load_state_unlocked(self) -> tuple[dict[str, dict[str, Any]], int]:
        """Replay ledger.jsonl into a deduplicated state dict keyed by lowercase path."""
        state: dict[str, dict[str, Any]] = {}
        line_count = 0
        if not self.ledger_path.exists():
            return state, 0

        with open(self.ledger_path, "r", encoding="utf-8", errors="replace") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line:
                    continue
                line_count += 1
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(event, dict):
                    continue
                self._apply_event(state, event)
        return state, line_count

    @staticmethod
    def _apply_event(state: dict[str, dict[str, Any]], event: dict[str, Any]) -> None:
        op = event.get("op", "upsert")
        raw_path = event.get("path")
        raw_key = event.get("key")

        key: str | None = None
        clean_path: str | None = None
        if isinstance(raw_path, str) and raw_path:
            ok, clean, _ = validate_path(raw_path)
            if ok:
                clean_path = clean
                key = clean.lower()
        if key is None and isinstance(raw_key, str) and raw_key:
            key = raw_key.lower()

        if not key:
            return

        if op == "remove":
            state.pop(key, None)
            return

        if clean_path is None:
            return

        incoming_source = "delivered" if event.get("source") == "delivered" else "auto"
        incoming_recorded_at = str(event.get("recorded_at") or now_iso())
        incoming_label = str(event.get("label") or "").strip()
        incoming_note = str(event.get("note") or "").strip()
        incoming_conv = str(event.get("conversation_id") or "").strip()

        existing = state.get(key)
        if existing is None:
            state[key] = {
                "op": "upsert",
                "path": clean_path,
                "source": incoming_source,
                "label": incoming_label,
                "note": incoming_note,
                "conversation_id": incoming_conv,
                "recorded_at": incoming_recorded_at,
            }
            return

        # Anti-downgrade rule: once delivered, subsequent auto edits keep source="delivered"
        merged_source = (
            "delivered"
            if existing.get("source") == "delivered" or incoming_source == "delivered"
            else "auto"
        )
        merged_label = incoming_label if incoming_label else str(existing.get("label") or "")
        merged_note = incoming_note if incoming_note else str(existing.get("note") or "")
        merged_conv = (
            incoming_conv if incoming_conv else str(existing.get("conversation_id") or "")
        )
        prev_time = str(existing.get("recorded_at") or "")
        merged_time = incoming_recorded_at if incoming_recorded_at >= prev_time else prev_time

        state[key] = {
            "op": "upsert",
            "path": clean_path,
            "source": merged_source,
            "label": merged_label,
            "note": merged_note,
            "conversation_id": merged_conv,
            "recorded_at": merged_time,
        }

    def _compact_unlocked(self, state: dict[str, dict[str, Any]]) -> None:
        """Atomically rewrite ledger.jsonl with compacted, deduplicated live entries."""
        tmp_path = self.data_dir / f"ledger.{os.getpid()}.tmp"
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
            for entry in state.values():
                f.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, self.ledger_path)

    def record_entries(self, entries: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        """Append one or more validated entries to the ledger and return hydrated FileItems."""
        events: list[dict[str, Any]] = []
        ts = now_iso()
        for raw in entries:
            raw_path = raw.get("path")
            if not isinstance(raw_path, str):
                continue
            ok, clean_path, _ = validate_path(raw_path)
            if not ok:
                continue
            source = "delivered" if raw.get("source") == "delivered" else "auto"
            event = {
                "op": "upsert",
                "path": clean_path,
                "source": source,
                "label": str(raw.get("label") or "").strip(),
                "note": str(raw.get("note") or "").strip(),
                "conversation_id": str(raw.get("conversation_id") or "").strip(),
                "recorded_at": str(raw.get("recorded_at") or ts),
            }
            events.append(event)

        if not events:
            return []

        with self._locked():
            with open(self.ledger_path, "a", encoding="utf-8", newline="\n") as f:
                for ev in events:
                    f.write(json.dumps(ev, ensure_ascii=False, separators=(",", ":")) + "\n")
                f.flush()
                os.fsync(f.fileno())

            state, line_count = self._load_state_unlocked()
            if line_count > COMPACT_LINE_THRESHOLD and line_count > len(state) * 2:
                self._compact_unlocked(state)

        results: list[dict[str, Any]] = []
        seen: set[str] = set()
        for ev in events:
            key = ev["path"].lower()
            if key in seen:
                continue
            seen.add(key)
            merged = state.get(key, ev)
            results.append(hydrate_file_item(merged))
        return results

    def remove_entry(self, path: str) -> bool:
        """Remove an entry from the ledger ONLY (never touches files on disk)."""
        key = normalize_path_key(path)
        if key is None:
            return False

        with self._locked():
            state, _ = self._load_state_unlocked()
            if key not in state:
                return False
            del state[key]
            self._compact_unlocked(state)
            return True

    def is_whitelisted(self, path: str) -> bool:
        """Return True iff the validated path currently exists in the ledger."""
        key = normalize_path_key(path)
        if key is None:
            return False
        with self._locked():
            state, _ = self._load_state_unlocked()
            return key in state

    def list_all_items(self) -> list[dict[str, Any]]:
        """Return all hydrated FileItems from the ledger."""
        with self._locked():
            state, _ = self._load_state_unlocked()
        return [hydrate_file_item(entry) for entry in state.values()]

    def query_files(
        self,
        *,
        query: str = "",
        source_filter: str = "all",
        ext_filter: str = "",
        hide_missing: bool = False,
        sort_by: str = "delivered_first",
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        """Search, filter, sort, paginate ledger entries and compute shelf facets."""
        all_items = self.list_all_items()

        # Global counts across all ledger items (so source tabs stay accurate when switching)
        delivered_count = sum(1 for it in all_items if it["source"] == "delivered")
        auto_count = len(all_items) - delivered_count
        source_counts = {
            "all": len(all_items),
            "delivered": delivered_count,
            "auto": auto_count,
        }

        # Extensions present in actual data (non-empty ext only)
        ext_counter: Counter[str] = Counter(
            it["ext"] for it in all_items if it.get("ext")
        )
        available_extensions = [
            {"ext": ext, "count": count}
            for ext, count in sorted(ext_counter.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

        # Suggestions strictly derived from actual ledger items (delivered & recent first)
        ordered_for_sugg = sorted(
            all_items,
            key=lambda it: (
                0 if it["source"] == "delivered" else 1,
                it["name"].lower(),
            ),
        )
        ordered_for_sugg.sort(key=lambda it: it["recorded_at"], reverse=True)
        ordered_for_sugg.sort(key=lambda it: 0 if it["source"] == "delivered" else 1)

        suggestions: list[str] = []
        sugg_seen: set[str] = set()

        def _add_sugg(val: str) -> None:
            v = val.strip()
            if not v:
                return
            low = v.lower()
            if low not in sugg_seen and len(suggestions) < 60:
                sugg_seen.add(low)
                suggestions.append(v)

        for it in ordered_for_sugg:
            if it.get("label"):
                _add_sugg(it["label"])
            _add_sugg(it["name"])
            if it.get("ext"):
                _add_sugg(it["ext"])
            dir_base = os.path.basename(it["dir"]) if it.get("dir") else ""
            if dir_base:
                _add_sugg(dir_base)

        # Normalize filter inputs
        norm_source = source_filter if source_filter in ("all", "delivered", "auto") else "all"
        raw_ext = (ext_filter or "").strip().lower()
        if raw_ext in ("", "all"):
            norm_ext = ""
        elif raw_ext in ("__dir__", "directory"):
            norm_ext = "__dir__"
        else:
            norm_ext = raw_ext if raw_ext.startswith(".") else f".{raw_ext}"

        tokens = [t for t in (query or "").strip().lower().split() if t]

        filtered: list[dict[str, Any]] = []
        for it in all_items:
            if norm_source != "all" and it["source"] != norm_source:
                continue
            if hide_missing and not it["exists"]:
                continue
            if norm_ext == "__dir__":
                if not it["is_dir"]:
                    continue
            elif norm_ext:
                if it["is_dir"] or it["ext"] != norm_ext:
                    continue
            if tokens:
                haystack = " ".join(
                    (
                        it["name"],
                        it.get("label", ""),
                        it.get("note", ""),
                        it["path"],
                        it["dir"],
                        it["ext"],
                    )
                ).lower()
                if not all(tok in haystack for tok in tokens):
                    continue
            filtered.append(it)

        # Sorting (Python's Timsort is stable)
        norm_sort = sort_by if sort_by in ("delivered_first", "recent", "name") else "delivered_first"
        if norm_sort == "name":
            filtered.sort(key=lambda it: it["recorded_at"], reverse=True)
            filtered.sort(key=lambda it: (it.get("label") or it["name"]).lower())
        elif norm_sort == "recent":
            filtered.sort(key=lambda it: it["name"].lower())
            filtered.sort(key=lambda it: it["mtime_iso"], reverse=True)
            filtered.sort(key=lambda it: it["recorded_at"], reverse=True)
        else:  # delivered_first
            filtered.sort(key=lambda it: it["name"].lower())
            filtered.sort(key=lambda it: it["recorded_at"], reverse=True)
            filtered.sort(key=lambda it: 0 if it["source"] == "delivered" else 1)

        # Pagination
        try:
            ps = int(page_size)
        except (TypeError, ValueError):
            ps = 20
        ps = max(1, min(100, ps))

        total = len(filtered)
        total_pages = max(1, (total + ps - 1) // ps) if total > 0 else 1

        try:
            pg = int(page)
        except (TypeError, ValueError):
            pg = 1
        pg = max(1, min(total_pages, pg))

        if total == 0:
            page_items: list[dict[str, Any]] = []
            range_start = 0
            range_end = 0
        else:
            start_idx = (pg - 1) * ps
            page_items = filtered[start_idx : start_idx + ps]
            range_start = start_idx + 1
            range_end = start_idx + len(page_items)

        batch_groups = compute_batch_groups(filtered)

        return {
            "mode": "shelf",
            "items": page_items,
            "page": pg,
            "page_size": ps,
            "total": total,
            "total_pages": total_pages,
            "range_start": range_start,
            "range_end": range_end,
            "source_counts": source_counts,
            "available_extensions": available_extensions,
            "suggestions": suggestions,
            "batch_groups": batch_groups,
        }
