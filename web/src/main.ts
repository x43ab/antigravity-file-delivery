import { renderInlineView } from "./components/inline-view.js";
import { renderShelfView } from "./components/shelf-view.js";
import { normalizeExtFilter } from "./format.js";
import { icons } from "./icons.js";
import {
  extractTextFromContent,
  FileDeliveryMcpClient,
} from "./mcp-client.js";
import { ToastManager } from "./toast.js";
import type {
  AppPayload,
  BatchGroup,
  CopyPathResult,
  FileItem,
  FileRowCallbacks,
  InlinePayload,
  ListFilesArgs,
  OpenDefaultResult,
  PageSize,
  RemoveEntryResult,
  RevealInExplorerResult,
  ShelfPayload,
  ShelfQueryState,
} from "./types.js";

type ViewMode =
  | "connecting"
  | "loading"
  | "inline"
  | "shelf"
  | "error"
  | "standalone";

const DEFAULT_SHELF_QUERY: ShelfQueryState = {
  query: "",
  source_filter: "all",
  ext_filter: "",
  hide_missing: false,
  sort_by: "delivered_first",
  page: 1,
  page_size: 20,
};

function normalizePageSize(val: unknown): PageSize {
  if (val === 10 || val === 20 || val === 50) return val;
  return 20;
}

function normalizeSourceFilter(val: unknown): ShelfQueryState["source_filter"] {
  if (val === "delivered" || val === "auto" || val === "all") return val;
  return "all";
}

function normalizeSortBy(val: unknown): ShelfQueryState["sort_by"] {
  if (val === "recent" || val === "name" || val === "delivered_first") return val;
  return "delivered_first";
}

function extractShelfQueryFromArgs(
  args: Record<string, unknown> | undefined,
): ShelfQueryState {
  if (!args) return { ...DEFAULT_SHELF_QUERY };
  return {
    query: typeof args.query === "string" ? args.query.trim() : "",
    source_filter: normalizeSourceFilter(args.source_filter),
    ext_filter: normalizeExtFilter(args.ext_filter),
    hide_missing: Boolean(args.hide_missing),
    sort_by: normalizeSortBy(args.sort_by),
    page:
      typeof args.page === "number" && Number.isFinite(args.page) && args.page >= 1
        ? Math.floor(args.page)
        : 1,
    page_size: normalizePageSize(args.page_size),
  };
}

function isAppPayload(value: unknown): value is AppPayload {
  if (!value || typeof value !== "object") return false;
  const mode = (value as { mode?: unknown }).mode;
  return mode === "inline" || mode === "shelf";
}

function parsePayloadFromResult(
  structuredContent: unknown,
  content: unknown,
): AppPayload | null {
  if (isAppPayload(structuredContent)) {
    return structuredContent;
  }
  const text = extractTextFromContent(content);
  if (text) {
    try {
      const parsed: unknown = JSON.parse(text);
      if (isAppPayload(parsed)) return parsed;
    } catch {
      // ignore non-JSON text
    }
  }
  return null;
}

class FileDeliveryAppController {
  private readonly root: HTMLElement;
  private readonly toast: ToastManager;
  private readonly client: FileDeliveryMcpClient;
  private readonly scrollTopBtn: HTMLButtonElement;

  private mode: ViewMode = "connecting";
  private loadingHint: "inline" | "shelf" = "inline";
  private errorMessage = "";
  private inlinePayload: InlinePayload | null = null;
  private shelfPayload: ShelfPayload | null = null;
  private shelfQuery: ShelfQueryState = { ...DEFAULT_SHELF_QUERY };
  private pendingHostShelfQuery: ShelfQueryState | null = null;
  private shelfLoading = false;
  private openingShelf = false;
  private requestSeq = 0;

  constructor(root: HTMLElement) {
    this.root = root;
    this.toast = new ToastManager(document.body);
    this.scrollTopBtn = this.createScrollTopButton();
    document.body.appendChild(this.scrollTopBtn);

    this.client = new FileDeliveryMcpClient({
      onToolInput: ({ arguments: args }) => {
        const isInlineHint = Boolean(
          args &&
            (typeof args.title === "string" ||
              Array.isArray(args.files) ||
              Array.isArray(args.paths)),
        );
        this.pendingHostShelfQuery = isInlineHint
          ? null
          : extractShelfQueryFromArgs(args);

        if (this.mode === "connecting" || this.mode === "loading") {
          this.loadingHint = isInlineHint ? "inline" : "shelf";
          this.mode = "loading";
          this.render();
        }
      },
      onToolResult: (result) => {
        if (result.isError) {
          this.pendingHostShelfQuery = null;
          const msg = extractTextFromContent(result.content) || "加载交付文件失败";
          this.mode = "error";
          this.errorMessage = msg;
          this.render();
          return;
        }

        const payload = parsePayloadFromResult(
          result.structuredContent,
          result.content,
        );

        if (!payload) {
          // Fallback if host stripped >1 MiB result or returned empty structuredContent
          if (this.client.canCallServerTools()) {
            if (this.pendingHostShelfQuery) {
              this.shelfQuery = this.pendingHostShelfQuery;
              this.pendingHostShelfQuery = null;
            }
            void this.fetchShelfFiles(false);
          } else {
            this.mode = "error";
            this.errorMessage = "未收到有效的文件列表数据";
            this.render();
          }
          return;
        }

        if (payload.mode === "inline") {
          this.pendingHostShelfQuery = null;
          this.inlinePayload = payload;
          this.mode = "inline";
          this.render();
        } else {
          if (this.pendingHostShelfQuery) {
            this.shelfQuery = this.pendingHostShelfQuery;
            this.pendingHostShelfQuery = null;
          }
          this.applyShelfPayload(payload);
        }
      },
      onToolCancelled: () => {
        if (this.mode === "loading" || this.mode === "connecting") {
          this.mode = "error";
          this.errorMessage = "文件加载已被取消";
          this.render();
        }
      },
    });

    this.bindScrollVisibility();
    this.render();
    void this.init();
  }

  private async init(): Promise<void> {
    try {
      const res = await this.client.connect();
      if (res.standalone) {
        this.mode = "standalone";
        this.render();
        return;
      }
      if (this.mode === "connecting") {
        this.mode = "loading";
        this.render();
      }
    } catch (err: unknown) {
      this.mode = "error";
      this.errorMessage =
        err instanceof Error
          ? `与 Antigravity 宿主通信失败：${err.message}`
          : "与 Antigravity 宿主通信失败";
      this.render();
    }
  }

  private createScrollTopButton(): HTMLButtonElement {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "scroll-top-btn";
    btn.setAttribute("aria-label", "回到顶部");
    btn.title = "回到顶部";
    btn.innerHTML = `<span class="btn__icon">${icons.arrowUp(13)}</span><span>回到顶部</span>`;
    btn.addEventListener("click", () => {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
    return btn;
  }

  private bindScrollVisibility(): void {
    const update = () => {
      const scrollY =
        window.scrollY ||
        document.documentElement.scrollTop ||
        document.body.scrollTop ||
        0;
      const shouldShow = this.mode === "shelf" && scrollY > 240;
      this.scrollTopBtn.classList.toggle("is-visible", shouldShow);
    };
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update, { passive: true });
  }

  private applyShelfPayload(payload: ShelfPayload): void {
    this.shelfPayload = payload;
    this.shelfQuery = {
      ...this.shelfQuery,
      page: Math.max(1, payload.page || 1),
      page_size: normalizePageSize(payload.page_size || this.shelfQuery.page_size),
    };
    this.shelfLoading = false;
    this.openingShelf = false;
    this.mode = "shelf";
    this.render();
  }

  private async fetchShelfFiles(scrollToTopAfter = false): Promise<void> {
    const seq = ++this.requestSeq;
    this.shelfLoading = true;
    if (this.mode === "shelf") {
      this.render();
    }

    const args: ListFilesArgs = {
      source_filter: this.shelfQuery.source_filter,
      hide_missing: this.shelfQuery.hide_missing,
      sort_by: this.shelfQuery.sort_by,
      page: this.shelfQuery.page,
      page_size: this.shelfQuery.page_size,
    };
    if (this.shelfQuery.query.trim()) {
      args.query = this.shelfQuery.query.trim();
    }
    if (this.shelfQuery.ext_filter) {
      args.ext_filter = this.shelfQuery.ext_filter;
    }

    try {
      const payload = await this.client.callServerTool<ShelfPayload>(
        "app_list_files",
        args as Record<string, unknown>,
      );
      if (seq !== this.requestSeq) return;
      this.applyShelfPayload(payload);
      if (scrollToTopAfter && window.scrollY > 120) {
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
    } catch (err: unknown) {
      if (seq !== this.requestSeq) return;
      this.shelfLoading = false;
      this.openingShelf = false;
      const msg =
        err instanceof Error ? err.message : "加载交付文件柜列表失败";
      this.toast.show(msg, "error");
      if (!this.shelfPayload && this.mode !== "inline") {
        this.mode = "error";
        this.errorMessage = msg;
      }
      this.render();
    }
  }

  private buildRowCallbacks(allowRemove: boolean): FileRowCallbacks {
    const callbacks: FileRowCallbacks = {
      onOpenDefault: async (item: FileItem) => {
        try {
          const res = await this.client.callServerTool<OpenDefaultResult>(
            "app_open_default",
            { path: item.path },
          );
          if (res.ok) {
            this.toast.show(
              res.message ||
                (item.is_dir
                  ? "已在资源管理器中打开文件夹"
                  : "已调用系统默认程序打开"),
              "success",
              2600,
            );
          } else {
            const isWarning =
              res.error_code === "BLOCKED_EXECUTABLE" ||
              res.error_code === "NOT_FOUND";
            this.toast.show(
              res.message || "无法打开该文件",
              isWarning ? "warning" : "error",
            );
          }
        } catch (err: unknown) {
          this.toast.show(
            err instanceof Error ? err.message : "调用系统默认打开失败",
            "error",
          );
        }
      },

      onReveal: async (item: FileItem) => {
        try {
          const res = await this.client.callServerTool<RevealInExplorerResult>(
            "app_reveal_in_explorer",
            { path: item.path },
          );
          if (res.ok) {
            if (res.fallback_parent) {
              this.toast.show(
                res.message || "原文件已不存在，已为您打开所在原目录",
                "info",
              );
            } else {
              this.toast.show(
                res.message || "已在资源管理器中打开并高亮定位",
                "success",
                2600,
              );
            }
          } else {
            this.toast.show(res.message || "无法打开所在目录", "error");
          }
        } catch (err: unknown) {
          this.toast.show(
            err instanceof Error ? err.message : "打开目录失败",
            "error",
          );
        }
      },

      onCopyPath: async (item: FileItem): Promise<boolean> => {
        try {
          const res = await this.client.callServerTool<CopyPathResult>(
            "app_copy_path",
            { path: item.path },
          );
          if (res.ok) {
            this.toast.show(res.message || "已复制完整路径到剪贴板", "success", 2200);
            return true;
          }
          this.toast.show(res.message || "复制路径失败", "error");
          return false;
        } catch (err: unknown) {
          this.toast.show(
            err instanceof Error ? err.message : "复制路径失败",
            "error",
          );
          return false;
        }
      },

      onPreview: async (item: FileItem) => {
        const res = await this.client.previewInAuxPane(item.uri);
        if (res.ok) {
          this.toast.show(res.message, "info", 2000);
        } else {
          this.toast.show(res.message, "warning", 4500);
        }
      },
    };

    if (allowRemove) {
      callbacks.onRemove = async (item: FileItem) => {
        try {
          const res = await this.client.callServerTool<RemoveEntryResult>(
            "app_remove_entry",
            { path: item.path },
          );
          if (!res.ok) {
            this.toast.show(res.message || "移除记录失败", "error");
            return;
          }
          this.toast.show("已从文件柜移除记录（未删除本地文件）", "info", 2800);
          if (
            this.shelfPayload &&
            this.shelfPayload.items.length <= 1 &&
            this.shelfQuery.page > 1
          ) {
            this.shelfQuery.page -= 1;
          }
          await this.fetchShelfFiles(false);
        } catch (err: unknown) {
          this.toast.show(
            err instanceof Error ? err.message : "移除记录失败",
            "error",
          );
        }
      };
    }

    return callbacks;
  }

  private async handleBatchReveal(group: BatchGroup): Promise<void> {
    try {
      const res = await this.client.callServerTool<RevealInExplorerResult>(
        "app_reveal_in_explorer",
        { paths: group.paths },
      );
      if (res.ok) {
        const count = res.revealed_count || group.paths.length;
        this.toast.show(
          res.message || `已在资源管理器中同时高亮选中 ${count} 个文件`,
          "success",
          3000,
        );
      } else {
        this.toast.show(res.message || "批量定位文件失败", "error");
      }
    } catch (err: unknown) {
      this.toast.show(
        err instanceof Error ? err.message : "批量定位文件失败",
        "error",
      );
    }
  }

  private renderSkeleton(kind: "inline" | "shelf"): HTMLElement {
    const surface = document.createElement("section");
    surface.className =
      kind === "inline" ? "surface surface--inline" : "surface surface--shelf";

    const wrap = document.createElement("div");
    wrap.className = "skeleton-wrap";

    const rows = kind === "inline" ? 2 : 5;
    for (let i = 0; i < rows; i += 1) {
      const row = document.createElement("div");
      row.className = "skeleton-row";
      row.innerHTML =
        '<div class="skeleton-box skeleton-box--tile"></div>' +
        '<div class="skeleton-lines">' +
        '<div class="skeleton-box skeleton-box--line-lg"></div>' +
        '<div class="skeleton-box skeleton-box--line-sm"></div>' +
        "</div>";
      wrap.appendChild(row);
    }

    surface.appendChild(wrap);
    return surface;
  }

  private renderStatusCard(
    titleText: string,
    descText: string,
    showRetry: boolean,
  ): HTMLElement {
    const surface = document.createElement("section");
    surface.className = "surface surface--inline";

    const empty = document.createElement("div");
    empty.className = "empty-state";

    const title = document.createElement("div");
    title.className = "empty-state__title";
    title.textContent = titleText;

    const desc = document.createElement("p");
    desc.className = "empty-state__desc";
    desc.textContent = descText;

    empty.append(title, desc);

    if (showRetry && this.client.isConnected()) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn--secondary btn--sm";
      btn.textContent = "加载交付文件柜";
      btn.addEventListener("click", () => {
        void this.fetchShelfFiles(false);
      });
      empty.appendChild(btn);
    }

    surface.appendChild(empty);
    return surface;
  }

  private render(): void {
    this.root.innerHTML = "";

    if (this.mode !== "shelf") {
      this.scrollTopBtn.classList.remove("is-visible");
    }

    switch (this.mode) {
      case "connecting":
      case "loading": {
        this.root.appendChild(this.renderSkeleton(this.loadingHint));
        return;
      }

      case "standalone": {
        this.root.appendChild(
          this.renderStatusCard(
            "交付文件柜（MCP App）",
            "当前页面未在 Antigravity 宿主环境中打开。请在 Antigravity 对话、侧栏或左侧文件柜入口中使用。",
            false,
          ),
        );
        return;
      }

      case "error": {
        this.root.appendChild(
          this.renderStatusCard(
            "无法加载交付文件视图",
            this.errorMessage || "发生未知错误，请稍后重试。",
            true,
          ),
        );
        return;
      }

      case "inline": {
        if (!this.inlinePayload) {
          this.root.appendChild(this.renderSkeleton("inline"));
          return;
        }
        this.root.appendChild(
          renderInlineView({
            payload: this.inlinePayload,
            openingShelf: this.openingShelf,
            onOpenShelf: async () => {
              this.openingShelf = true;
              this.render();
              this.shelfQuery = { ...DEFAULT_SHELF_QUERY };
              await this.fetchShelfFiles(true);
            },
            onBatchReveal: (group) => this.handleBatchReveal(group),
            rowCallbacks: this.buildRowCallbacks(false),
          }),
        );
        return;
      }

      case "shelf": {
        if (!this.shelfPayload) {
          this.root.appendChild(this.renderSkeleton("shelf"));
          return;
        }
        this.root.appendChild(
          renderShelfView({
            payload: this.shelfPayload,
            queryState: this.shelfQuery,
            loading: this.shelfLoading,
            canReturnToInline: this.inlinePayload !== null,
            callbacks: {
              onQueryChange: (patch, resetPage = false) => {
                const normalizedPatch: Partial<ShelfQueryState> =
                  "ext_filter" in patch
                    ? { ...patch, ext_filter: normalizeExtFilter(patch.ext_filter) }
                    : patch;
                const pageChanged =
                  typeof normalizedPatch.page === "number" &&
                  normalizedPatch.page !== this.shelfQuery.page;
                this.shelfQuery = {
                  ...this.shelfQuery,
                  ...normalizedPatch,
                  page: resetPage
                    ? 1
                    : (normalizedPatch.page ?? this.shelfQuery.page),
                };
                void this.fetchShelfFiles(pageChanged);
              },
              onResetFilters: () => {
                this.shelfQuery = {
                  ...DEFAULT_SHELF_QUERY,
                  page_size: this.shelfQuery.page_size,
                  sort_by: this.shelfQuery.sort_by,
                };
                void this.fetchShelfFiles(true);
              },
              onRefresh: () => {
                void this.fetchShelfFiles(false);
              },
              onBackToInline: this.inlinePayload
                ? () => {
                    this.mode = "inline";
                    this.render();
                  }
                : undefined,
              onInvalidJump: (msg) => {
                this.toast.show(msg, "warning", 2800);
              },
              rowCallbacks: this.buildRowCallbacks(true),
            },
          }),
        );
      }
    }
  }
}

const appRoot = document.getElementById("app");
if (appRoot) {
  new FileDeliveryAppController(appRoot);
}
