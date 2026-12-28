export type SafetyStatus =
  | "safe_file"
  | "directory"
  | "blocked_executable"
  | "missing"
  | "invalid_path";

export type FileSource = "delivered" | "auto";
export type SourceFilter = "all" | "delivered" | "auto";
export type SortBy = "delivered_first" | "recent" | "name";
export type PageSize = 10 | 20 | 50;

export interface FileItem {
  id: string;
  path: string;
  uri: string;
  name: string;
  dir: string;
  ext: string;
  label?: string;
  note?: string;
  source: FileSource;
  conversation_id?: string;
  size_bytes: number;
  mtime_iso: string;
  recorded_at: string;
  exists: boolean;
  parent_exists: boolean;
  is_dir: boolean;
  safety_status: SafetyStatus;
  block_reason?: string;
}

export interface BatchGroup {
  dir: string;
  paths: string[];
  count: number;
}

export interface InlinePayload {
  mode: "inline";
  title: string;
  summary?: string;
  items: FileItem[];
  batch_groups: BatchGroup[];
  total_count: number;
}

export interface ExtensionCount {
  ext: string;
  count: number;
}

export interface SourceCounts {
  all: number;
  delivered: number;
  auto: number;
}

export interface ShelfPayload {
  mode: "shelf";
  items: FileItem[];
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
  range_start: number;
  range_end: number;
  source_counts: SourceCounts;
  available_extensions: ExtensionCount[];
  suggestions: string[];
  batch_groups: BatchGroup[];
}

export type AppPayload = InlinePayload | ShelfPayload;

export interface ListFilesArgs {
  query?: string;
  source_filter?: SourceFilter;
  ext_filter?: string;
  hide_missing?: boolean;
  sort_by?: SortBy;
  page?: number;
  page_size?: PageSize;
}

export interface OpenDefaultResult {
  ok: boolean;
  message: string;
  path: string;
  error_code?: string;
}

export interface RevealInExplorerResult {
  ok: boolean;
  message: string;
  revealed_count: number;
  fallback_parent?: boolean;
  error_code?: string;
}

export interface CopyPathResult {
  ok: boolean;
  message: string;
  path: string;
}

export interface RemoveEntryResult {
  ok: boolean;
  message: string;
}

export interface ShelfQueryState {
  query: string;
  source_filter: SourceFilter;
  ext_filter: string;
  hide_missing: boolean;
  sort_by: SortBy;
  page: number;
  page_size: PageSize;
}

export type ActionKey = "open" | "reveal" | "copy" | "preview" | "remove";

export interface FileRowCallbacks {
  onOpenDefault: (item: FileItem) => Promise<void>;
  onReveal: (item: FileItem) => Promise<void>;
  onCopyPath: (item: FileItem) => Promise<boolean>;
  onPreview: (item: FileItem) => Promise<void>;
  onRemove?: (item: FileItem) => Promise<void>;
}
