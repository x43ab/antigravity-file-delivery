import type { FileItem } from "./types.js";

export type FileBadgeKind =
  | "excel"
  | "word"
  | "pdf"
  | "ppt"
  | "html"
  | "md"
  | "image"
  | "data"
  | "code"
  | "archive"
  | "dir"
  | "blocked"
  | "missing"
  | "other";

export interface FileTypeVisual {
  kind: FileBadgeKind;
  shortLabel: string;
}

const EXT_VISUALS: Record<string, FileTypeVisual> = {
  // Spreadsheets
  ".xlsx": { kind: "excel", shortLabel: "XLS" },
  ".xls": { kind: "excel", shortLabel: "XLS" },
  ".xlsm": { kind: "excel", shortLabel: "XLS" },
  ".xlsb": { kind: "excel", shortLabel: "XLS" },
  ".csv": { kind: "excel", shortLabel: "CSV" },
  ".tsv": { kind: "excel", shortLabel: "TSV" },
  ".ods": { kind: "excel", shortLabel: "ODS" },
  // Documents
  ".docx": { kind: "word", shortLabel: "DOC" },
  ".doc": { kind: "word", shortLabel: "DOC" },
  ".rtf": { kind: "word", shortLabel: "RTF" },
  ".odt": { kind: "word", shortLabel: "ODT" },
  // PDF
  ".pdf": { kind: "pdf", shortLabel: "PDF" },
  // Presentations
  ".pptx": { kind: "ppt", shortLabel: "PPT" },
  ".ppt": { kind: "ppt", shortLabel: "PPT" },
  ".odp": { kind: "ppt", shortLabel: "ODP" },
  ".key": { kind: "ppt", shortLabel: "KEY" },
  // Web / HTML
  ".html": { kind: "html", shortLabel: "HTM" },
  ".htm": { kind: "html", shortLabel: "HTM" },
  ".mhtml": { kind: "html", shortLabel: "HTM" },
  // Markdown & text
  ".md": { kind: "md", shortLabel: "MD" },
  ".markdown": { kind: "md", shortLabel: "MD" },
  ".txt": { kind: "md", shortLabel: "TXT" },
  ".log": { kind: "md", shortLabel: "LOG" },
  ".rst": { kind: "md", shortLabel: "RST" },
  // Images
  ".png": { kind: "image", shortLabel: "PNG" },
  ".jpg": { kind: "image", shortLabel: "JPG" },
  ".jpeg": { kind: "image", shortLabel: "JPG" },
  ".webp": { kind: "image", shortLabel: "IMG" },
  ".gif": { kind: "image", shortLabel: "GIF" },
  ".svg": { kind: "image", shortLabel: "SVG" },
  ".bmp": { kind: "image", shortLabel: "BMP" },
  ".ico": { kind: "image", shortLabel: "ICO" },
  ".tif": { kind: "image", shortLabel: "TIF" },
  ".tiff": { kind: "image", shortLabel: "TIF" },
  // Data / Config
  ".json": { kind: "data", shortLabel: "JSON" },
  ".jsonl": { kind: "data", shortLabel: "JSON" },
  ".yaml": { kind: "data", shortLabel: "YML" },
  ".yml": { kind: "data", shortLabel: "YML" },
  ".xml": { kind: "data", shortLabel: "XML" },
  ".toml": { kind: "data", shortLabel: "TOML" },
  ".ini": { kind: "data", shortLabel: "INI" },
  ".sql": { kind: "data", shortLabel: "SQL" },
  ".db": { kind: "data", shortLabel: "DB" },
  ".sqlite": { kind: "data", shortLabel: "DB" },
  ".parquet": { kind: "data", shortLabel: "PARQ" },
  // Code & Scripts
  ".py": { kind: "code", shortLabel: "PY" },
  ".ts": { kind: "code", shortLabel: "TS" },
  ".tsx": { kind: "code", shortLabel: "TSX" },
  ".jsx": { kind: "code", shortLabel: "JSX" },
  ".css": { kind: "code", shortLabel: "CSS" },
  ".scss": { kind: "code", shortLabel: "CSS" },
  ".go": { kind: "code", shortLabel: "GO" },
  ".rs": { kind: "code", shortLabel: "RS" },
  ".java": { kind: "code", shortLabel: "JAVA" },
  ".cs": { kind: "code", shortLabel: "CS" },
  ".c": { kind: "code", shortLabel: "C" },
  ".cpp": { kind: "code", shortLabel: "CPP" },
  ".h": { kind: "code", shortLabel: "H" },
  ".sh": { kind: "code", shortLabel: "SH" },
  ".vue": { kind: "code", shortLabel: "VUE" },
  ".ipynb": { kind: "code", shortLabel: "IPY" },
  // Archives
  ".zip": { kind: "archive", shortLabel: "ZIP" },
  ".7z": { kind: "archive", shortLabel: "7Z" },
  ".rar": { kind: "archive", shortLabel: "RAR" },
  ".tar": { kind: "archive", shortLabel: "TAR" },
  ".gz": { kind: "archive", shortLabel: "GZ" },
  ".tgz": { kind: "archive", shortLabel: "TGZ" },
};

export function classifyFileType(item: FileItem): FileTypeVisual {
  if (item.safety_status === "blocked_executable") {
    const ext = item.ext ? item.ext.replace(/^\./, "").toUpperCase().slice(0, 4) : "EXE";
    return { kind: "blocked", shortLabel: ext };
  }
  if (item.safety_status === "missing" || !item.exists) {
    if (item.is_dir) {
      return { kind: "missing", shortLabel: "DIR" };
    }
    const ext = item.ext ? item.ext.replace(/^\./, "").toUpperCase().slice(0, 4) : "FILE";
    return { kind: "missing", shortLabel: ext };
  }
  if (item.is_dir || item.safety_status === "directory") {
    return { kind: "dir", shortLabel: "DIR" };
  }
  const normalizedExt = (item.ext || "").toLowerCase();
  const known = EXT_VISUALS[normalizedExt];
  if (known) {
    return known;
  }
  const fallback = normalizedExt.replace(/^\./, "").toUpperCase().slice(0, 4);
  return { kind: "other", shortLabel: fallback || "FILE" };
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "";
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let unitIdx = 0;
  while (value >= 1024 && unitIdx < units.length - 1) {
    value /= 1024;
    unitIdx += 1;
  }
  const digits = unitIdx === 0 ? 0 : value >= 100 ? 0 : value >= 10 ? 1 : 2;
  return `${value.toFixed(digits)} ${units[unitIdx]}`;
}

export function formatTimestamp(iso: string | undefined): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const now = new Date();
  const sameYear = date.getFullYear() === now.getFullYear();
  const pad = (n: number) => String(n).padStart(2, "0");
  const monthDay = `${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  const hm = `${pad(date.getHours())}:${pad(date.getMinutes())}`;
  return sameYear ? `${monthDay} ${hm}` : `${date.getFullYear()}-${monthDay} ${hm}`;
}

export function getDirDisplayName(dirPath: string): string {
  const cleaned = dirPath.replace(/[\\/]+$/, "");
  if (!cleaned) return dirPath;
  const parts = cleaned.split(/[\\/]/).filter(Boolean);
  if (parts.length <= 2) return cleaned;
  return `${parts[0]}\\…\\${parts[parts.length - 1]}`;
}

export function normalizeExtFilter(raw: unknown): string {
  if (typeof raw !== "string") return "";
  const cleaned = raw.trim().toLowerCase();
  if (!cleaned || cleaned === "all") return "";
  if (cleaned === "__dir__" || cleaned === "directory") return "__dir__";
  return cleaned.startsWith(".") ? cleaned : `.${cleaned}`;
}

export function formatExtOptionLabel(ext: string): string {
  if (!ext) return "无扩展名 / 目录";
  if (ext === "__dir__") return "文件夹";
  return ext.toLowerCase();
}

export type PageToken = number | "ellipsis";

/**
 * Generates a compact, deterministic sequence of page buttons with ellipsis.
 * Example (totalPages=12, current=6): [1, "ellipsis", 5, 6, 7, "ellipsis", 12]
 */
export function buildPageTokens(currentPage: number, totalPages: number): PageToken[] {
  const total = Math.max(1, Math.floor(totalPages));
  const current = Math.min(total, Math.max(1, Math.floor(currentPage)));

  if (total <= 7) {
    return Array.from({ length: total }, (_, idx) => idx + 1);
  }

  const tokens: PageToken[] = [1];

  const windowStart = Math.max(2, current - 1);
  const windowEnd = Math.min(total - 1, current + 1);

  if (windowStart > 2) {
    tokens.push("ellipsis");
  }

  for (let p = windowStart; p <= windowEnd; p += 1) {
    tokens.push(p);
  }

  if (windowEnd < total - 1) {
    tokens.push("ellipsis");
  }

  tokens.push(total);
  return tokens;
}
