import { getDirDisplayName } from "../format.js";
import { icons } from "../icons.js";
import type { BatchGroup, FileRowCallbacks, InlinePayload } from "../types.js";
import { renderFileRow } from "./file-row.js";

export interface InlineViewOptions {
  payload: InlinePayload;
  openingShelf: boolean;
  onOpenShelf: () => Promise<void>;
  onBatchReveal: (group: BatchGroup) => Promise<void>;
  rowCallbacks: FileRowCallbacks;
}

export function renderInlineView(options: InlineViewOptions): HTMLElement {
  const { payload, openingShelf, onOpenShelf, onBatchReveal, rowCallbacks } =
    options;

  const container = document.createElement("section");
  container.className = "surface surface--inline";

  // Compact header bar
  const header = document.createElement("header");
  header.className = "inline-header";

  const headerLeft = document.createElement("div");
  headerLeft.className = "inline-header__left";

  const titleRow = document.createElement("div");
  titleRow.className = "inline-header__title-row";

  const title = document.createElement("h1");
  title.className = "inline-header__title";
  title.textContent = payload.title?.trim() || "结果文件交付";

  const totalCount =
    typeof payload.total_count === "number"
      ? payload.total_count
      : payload.items.length;
  const countBadge = document.createElement("span");
  countBadge.className = "count-badge";
  countBadge.textContent = `${totalCount} 项`;

  titleRow.append(title, countBadge);
  headerLeft.appendChild(titleRow);

  if (payload.summary?.trim()) {
    const summary = document.createElement("p");
    summary.className = "inline-header__summary";
    summary.textContent = payload.summary.trim();
    headerLeft.appendChild(summary);
  }

  const shelfBtn = document.createElement("button");
  shelfBtn.type = "button";
  shelfBtn.className = "btn btn--secondary btn--sm inline-header__shelf-btn";
  shelfBtn.disabled = openingShelf;
  shelfBtn.title = "切换到交付文件柜，搜索与管理历史交付文件";

  const shelfIcon = document.createElement("span");
  shelfIcon.className = "btn__icon";
  shelfIcon.innerHTML = icons.shelf(13);

  const shelfLabel = document.createElement("span");
  shelfLabel.className = "btn__label";
  shelfLabel.textContent = openingShelf ? "打开中…" : "打开文件柜";

  shelfBtn.append(shelfIcon, shelfLabel);
  shelfBtn.addEventListener("click", () => {
    void onOpenShelf();
  });

  header.append(headerLeft, shelfBtn);
  container.appendChild(header);

  // Batch reveal bars (when >=2 files share the same directory)
  const validGroups = (payload.batch_groups || []).filter(
    (g) => g && Array.isArray(g.paths) && g.paths.length >= 2,
  );
  if (validGroups.length > 0) {
    const batchStack = document.createElement("div");
    batchStack.className = "batch-stack";

    const multiGroups = validGroups.length > 1;
    for (const group of validGroups) {
      const bar = document.createElement("div");
      bar.className = "batch-bar";

      const barInfo = document.createElement("div");
      barInfo.className = "batch-bar__info";

      const barIcon = document.createElement("span");
      barIcon.className = "batch-bar__icon";
      barIcon.innerHTML = icons.layers(14);

      const barText = document.createElement("span");
      barText.className = "batch-bar__text";
      const count =
        typeof group.count === "number" &&
        Number.isFinite(group.count) &&
        group.count > 0
          ? Math.floor(group.count)
          : group.paths.length;
      barText.textContent = multiGroups
        ? `${getDirDisplayName(group.dir)}（${count} 个文件）`
        : `同一目录共交付 ${count} 个文件`;
      barText.title = group.dir;

      barInfo.append(barIcon, barText);

      const barBtn = document.createElement("button");
      barBtn.type = "button";
      barBtn.className = "btn btn--accent-soft btn--sm batch-bar__btn";
      barBtn.title = `在 Windows 资源管理器中打开 ${group.dir} 并同时高亮选中这 ${count} 个文件`;

      const barBtnIcon = document.createElement("span");
      barBtnIcon.className = "btn__icon";
      barBtnIcon.innerHTML = icons.folderOpen(13);

      const barBtnLabel = document.createElement("span");
      barBtnLabel.className = "btn__label";
      barBtnLabel.textContent = `在资源管理器同时高亮选中本批 ${count} 个文件`;

      barBtn.append(barBtnIcon, barBtnLabel);

      let busy = false;
      barBtn.addEventListener("click", async () => {
        if (busy) return;
        busy = true;
        barBtn.disabled = true;
        barBtn.classList.add("is-busy");
        try {
          await onBatchReveal(group);
        } finally {
          busy = false;
          barBtn.disabled = false;
          barBtn.classList.remove("is-busy");
        }
      });

      bar.append(barInfo, barBtn);
      batchStack.appendChild(bar);
    }

    container.appendChild(batchStack);
  }

  // File items list
  const list = document.createElement("div");
  list.className = "file-list";

  if (payload.items.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-state empty-state--compact";
    empty.textContent = "本次交付列表为空";
    list.appendChild(empty);
  } else {
    for (const item of payload.items) {
      list.appendChild(
        renderFileRow({
          item,
          mode: "inline",
          callbacks: rowCallbacks,
        }),
      );
    }
  }

  container.appendChild(list);
  return container;
}
