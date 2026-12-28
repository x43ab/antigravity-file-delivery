import { formatExtOptionLabel } from "../format.js";
import { icons } from "../icons.js";
import type {
  FileRowCallbacks,
  PageSize,
  ShelfPayload,
  ShelfQueryState,
  SortBy,
  SourceFilter,
} from "../types.js";
import { renderFileRow } from "./file-row.js";
import { renderPagination } from "./pagination.js";

export interface ShelfViewCallbacks {
  onQueryChange: (patch: Partial<ShelfQueryState>, resetPage?: boolean) => void;
  onResetFilters: () => void;
  onRefresh: () => void;
  onBackToInline?: () => void;
  onInvalidJump: (message: string) => void;
  rowCallbacks: FileRowCallbacks;
}

export interface ShelfViewOptions {
  payload: ShelfPayload;
  queryState: ShelfQueryState;
  loading: boolean;
  canReturnToInline: boolean;
  callbacks: ShelfViewCallbacks;
}

function appendHighlightedText(
  parent: HTMLElement,
  text: string,
  needle: string,
): void {
  const q = needle.trim();
  if (!q) {
    parent.textContent = text;
    return;
  }
  const lower = text.toLowerCase();
  const qLower = q.toLowerCase();
  const idx = lower.indexOf(qLower);
  if (idx < 0) {
    parent.textContent = text;
    return;
  }
  if (idx > 0) {
    parent.appendChild(document.createTextNode(text.slice(0, idx)));
  }
  const mark = document.createElement("mark");
  mark.className = "suggest-mark";
  mark.textContent = text.slice(idx, idx + q.length);
  parent.appendChild(mark);
  if (idx + q.length < text.length) {
    parent.appendChild(document.createTextNode(text.slice(idx + q.length)));
  }
}

function filterSuggestions(suggestions: string[], rawInput: string): string[] {
  const unique: string[] = [];
  const seen = new Set<string>();
  for (const s of suggestions) {
    const trimmed = (s || "").trim();
    if (!trimmed) continue;
    const key = trimmed.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    unique.push(trimmed);
  }

  const q = rawInput.trim().toLowerCase();
  if (!q) {
    return unique.slice(0, 8);
  }

  const startsWith: string[] = [];
  const includes: string[] = [];
  for (const item of unique) {
    const low = item.toLowerCase();
    if (low.startsWith(q)) {
      startsWith.push(item);
    } else if (low.includes(q)) {
      includes.push(item);
    }
  }
  return [...startsWith, ...includes].slice(0, 8);
}

export function renderShelfView(options: ShelfViewOptions): HTMLElement {
  const { payload, queryState, loading, canReturnToInline, callbacks } =
    options;

  const container = document.createElement("section");
  container.className = canReturnToInline
    ? "surface surface--shelf surface--framed"
    : "surface surface--shelf";

  // Top progress indicator bar (no layout shift)
  const progressBar = document.createElement("div");
  progressBar.className = loading ? "top-progress is-active" : "top-progress";
  progressBar.setAttribute("aria-hidden", "true");
  container.appendChild(progressBar);

  // Header
  const header = document.createElement("header");
  header.className = "shelf-header";

  const headerLeft = document.createElement("div");
  headerLeft.className = "shelf-header__left";

  if (canReturnToInline && callbacks.onBackToInline) {
    const backBtn = document.createElement("button");
    backBtn.type = "button";
    backBtn.className = "btn btn--ghost btn--xs shelf-header__back";
    backBtn.title = "返回本次对话的交付卡片";
    const backIcon = document.createElement("span");
    backIcon.className = "btn__icon";
    backIcon.innerHTML = icons.arrowLeft(13);
    const backLabel = document.createElement("span");
    backLabel.className = "btn__label";
    backLabel.textContent = "本次交付";
    backBtn.append(backIcon, backLabel);
    const backFn = callbacks.onBackToInline;
    backBtn.addEventListener("click", backFn);
    headerLeft.appendChild(backBtn);
  }

  const title = document.createElement("h1");
  title.className = "shelf-header__title";
  title.textContent = "交付文件柜";
  headerLeft.appendChild(title);

  const refreshBtn = document.createElement("button");
  refreshBtn.type = "button";
  refreshBtn.className = loading
    ? "btn btn--secondary btn--sm is-spinning"
    : "btn btn--secondary btn--sm";
  refreshBtn.disabled = loading;
  refreshBtn.title = "重新检查本地文件状态并刷新列表";
  const refreshIcon = document.createElement("span");
  refreshIcon.className = "btn__icon";
  refreshIcon.innerHTML = icons.refresh(13);
  const refreshLabel = document.createElement("span");
  refreshLabel.className = "btn__label";
  refreshLabel.textContent = loading ? "刷新中…" : "刷新";
  refreshBtn.append(refreshIcon, refreshLabel);
  refreshBtn.addEventListener("click", () => callbacks.onRefresh());

  header.append(headerLeft, refreshBtn);
  container.appendChild(header);

  // Toolbar: Search + Source Tabs + Filter Controls
  const toolbar = document.createElement("div");
  toolbar.className = "shelf-toolbar";

  // 1. Search row with autocomplete
  const searchWrap = document.createElement("div");
  searchWrap.className = "search-box";

  const searchField = document.createElement("div");
  searchField.className = "search-box__field";

  const searchIcon = document.createElement("span");
  searchIcon.className = "search-box__icon";
  searchIcon.innerHTML = icons.search(14);

  const searchInput = document.createElement("input");
  searchInput.type = "text";
  searchInput.className = "search-box__input";
  searchInput.placeholder = "搜索文件名、目录路径、备注或扩展名…";
  searchInput.value = queryState.query;
  searchInput.setAttribute("role", "combobox");
  searchInput.setAttribute("aria-autocomplete", "list");
  searchInput.setAttribute("aria-expanded", "false");
  searchInput.setAttribute("aria-label", "搜索交付文件");

  const clearInputBtn = document.createElement("button");
  clearInputBtn.type = "button";
  clearInputBtn.className = "search-box__clear";
  clearInputBtn.title = "清空搜索词";
  clearInputBtn.setAttribute("aria-label", "清空搜索词");
  clearInputBtn.innerHTML = icons.x(12);
  clearInputBtn.hidden = !queryState.query;

  const submitSearchBtn = document.createElement("button");
  submitSearchBtn.type = "button";
  submitSearchBtn.className = "btn btn--secondary btn--sm search-box__submit";
  submitSearchBtn.textContent = "搜索";
  submitSearchBtn.disabled = loading;

  const dropdown = document.createElement("ul");
  dropdown.className = "suggest-list";
  dropdown.setAttribute("role", "listbox");
  dropdown.hidden = true;

  let currentSuggestions: string[] = [];
  let activeIndex = -1;
  let composing = false;

  const closeDropdown = () => {
    dropdown.hidden = true;
    activeIndex = -1;
    searchInput.setAttribute("aria-expanded", "false");
  };

  const commitSearch = (value: string) => {
    closeDropdown();
    const cleaned = value.trim();
    searchInput.value = cleaned;
    clearInputBtn.hidden = !cleaned;
    callbacks.onQueryChange({ query: cleaned }, true);
  };

  const updateDropdown = (openIfAvailable: boolean) => {
    const matches = filterSuggestions(payload.suggestions || [], searchInput.value);
    currentSuggestions = matches;
    activeIndex = -1;
    dropdown.innerHTML = "";

    if (!openIfAvailable || matches.length === 0) {
      closeDropdown();
      return;
    }

    matches.forEach((suggestion, idx) => {
      const li = document.createElement("li");
      li.className = "suggest-list__item";
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", "false");
      li.dataset.index = String(idx);
      li.title = suggestion;
      appendHighlightedText(li, suggestion, searchInput.value);

      li.addEventListener("mousedown", (ev) => {
        ev.preventDefault();
        commitSearch(suggestion);
      });
      li.addEventListener("mouseenter", () => {
        setHighlight(idx);
      });
      dropdown.appendChild(li);
    });

    dropdown.hidden = false;
    searchInput.setAttribute("aria-expanded", "true");
  };

  const setHighlight = (nextIdx: number) => {
    const items = dropdown.querySelectorAll<HTMLLIElement>(".suggest-list__item");
    if (items.length === 0) {
      activeIndex = -1;
      return;
    }
    if (nextIdx < 0) nextIdx = items.length - 1;
    if (nextIdx >= items.length) nextIdx = 0;
    activeIndex = nextIdx;
    items.forEach((el, i) => {
      const selected = i === activeIndex;
      el.classList.toggle("is-active", selected);
      el.setAttribute("aria-selected", String(selected));
      if (selected) {
        el.scrollIntoView({ block: "nearest" });
      }
    });
  };

  searchInput.addEventListener("compositionstart", () => {
    composing = true;
  });
  searchInput.addEventListener("compositionend", () => {
    composing = false;
    clearInputBtn.hidden = !searchInput.value;
    updateDropdown(true);
  });
  searchInput.addEventListener("focus", () => {
    updateDropdown(true);
  });
  searchInput.addEventListener("input", () => {
    clearInputBtn.hidden = !searchInput.value;
    if (!composing) {
      updateDropdown(true);
    }
  });
  searchInput.addEventListener("blur", () => {
    window.setTimeout(closeDropdown, 120);
  });
  searchInput.addEventListener("keydown", (ev) => {
    if (composing || ev.isComposing) return;

    if (ev.key === "ArrowDown") {
      ev.preventDefault();
      if (dropdown.hidden) {
        updateDropdown(true);
      }
      if (currentSuggestions.length > 0) {
        setHighlight(activeIndex + 1);
      }
      return;
    }

    if (ev.key === "ArrowUp") {
      ev.preventDefault();
      if (dropdown.hidden) {
        updateDropdown(true);
      }
      if (currentSuggestions.length > 0) {
        setHighlight(activeIndex <= 0 ? currentSuggestions.length - 1 : activeIndex - 1);
      }
      return;
    }

    if (ev.key === "Escape") {
      if (!dropdown.hidden) {
        ev.preventDefault();
        closeDropdown();
      }
      return;
    }

    if (ev.key === "Enter") {
      ev.preventDefault();
      const picked =
        !dropdown.hidden && activeIndex >= 0
          ? currentSuggestions[activeIndex]
          : undefined;
      if (picked !== undefined) {
        commitSearch(picked);
      } else {
        commitSearch(searchInput.value);
      }
    }
  });

  clearInputBtn.addEventListener("click", () => {
    searchInput.value = "";
    clearInputBtn.hidden = true;
    closeDropdown();
    if (queryState.query !== "") {
      callbacks.onQueryChange({ query: "" }, true);
    } else {
      searchInput.focus();
    }
  });

  submitSearchBtn.addEventListener("click", () => {
    commitSearch(searchInput.value);
  });

  searchField.append(searchIcon, searchInput, clearInputBtn);
  searchWrap.append(searchField, submitSearchBtn, dropdown);
  toolbar.appendChild(searchWrap);

  // 2. Source tabs + Filters row
  const controlsRow = document.createElement("div");
  controlsRow.className = "shelf-controls";

  // Source tabs
  const tabs = document.createElement("div");
  tabs.className = "segmented-tabs";
  tabs.setAttribute("role", "tablist");
  tabs.setAttribute("aria-label", "文件来源筛选");

  const counts = payload.source_counts || { all: 0, delivered: 0, auto: 0 };
  const tabDefs: { key: SourceFilter; label: string; count: number }[] = [
    { key: "all", label: "全部", count: counts.all },
    { key: "delivered", label: "正式交付", count: counts.delivered },
    { key: "auto", label: "自动记录", count: counts.auto },
  ];

  for (const def of tabDefs) {
    const tabBtn = document.createElement("button");
    tabBtn.type = "button";
    const active = queryState.source_filter === def.key;
    tabBtn.className = active ? "segmented-tabs__btn is-active" : "segmented-tabs__btn";
    tabBtn.setAttribute("role", "tab");
    tabBtn.setAttribute("aria-selected", String(active));
    tabBtn.disabled = loading;

    const labelSpan = document.createElement("span");
    labelSpan.textContent = def.label;
    const countSpan = document.createElement("span");
    countSpan.className = "segmented-tabs__count";
    countSpan.textContent = `(${def.count})`;

    tabBtn.append(labelSpan, countSpan);
    tabBtn.addEventListener("click", () => {
      if (queryState.source_filter === def.key) return;
      callbacks.onQueryChange({ source_filter: def.key }, true);
    });
    tabs.appendChild(tabBtn);
  }

  // Right-side filters: Extension select, Sort select, Hide missing checkbox
  const filters = document.createElement("div");
  filters.className = "shelf-filters";

  // Extension select (only real available extensions)
  const extSelect = document.createElement("select");
  extSelect.className = "select select--sm shelf-filters__ext";
  extSelect.setAttribute("aria-label", "按扩展名筛选");
  extSelect.disabled = loading;

  const allExtOpt = document.createElement("option");
  allExtOpt.value = "";
  allExtOpt.textContent = "全部扩展名";
  extSelect.appendChild(allExtOpt);

  const availableExts = payload.available_extensions || [];
  let hasSelectedExt = queryState.ext_filter === "";
  for (const extEntry of availableExts) {
    if (!extEntry || extEntry.count <= 0) continue;
    const opt = document.createElement("option");
    // Preserve exact ext value from backend (could be ".xlsx" or "")
    // If backend returns empty string for extensionless items, encode sentinel "__NO_EXT__" only if needed,
    // otherwise pass backend value directly. Wait: backend uses ext_filter="" for "all", so skip empty ext if indistinguishable,
    // or display non-empty extensions only.
    if (!extEntry.ext) continue;
    opt.value = extEntry.ext;
    opt.textContent = `${formatExtOptionLabel(extEntry.ext)} (${extEntry.count})`;
    if (extEntry.ext.toLowerCase() === queryState.ext_filter.toLowerCase()) {
      opt.selected = true;
      hasSelectedExt = true;
    }
    extSelect.appendChild(opt);
  }

  if (!hasSelectedExt && queryState.ext_filter) {
    const orphanOpt = document.createElement("option");
    orphanOpt.value = queryState.ext_filter;
    orphanOpt.textContent =
      queryState.ext_filter === "__dir__"
        ? formatExtOptionLabel("__dir__")
        : `${formatExtOptionLabel(queryState.ext_filter)} (0)`;
    orphanOpt.selected = true;
    extSelect.appendChild(orphanOpt);
  }

  extSelect.addEventListener("change", () => {
    callbacks.onQueryChange({ ext_filter: extSelect.value }, true);
  });

  // Sort select
  const sortSelect = document.createElement("select");
  sortSelect.className = "select select--sm shelf-filters__sort";
  sortSelect.setAttribute("aria-label", "排序方式");
  sortSelect.disabled = loading;

  const sortDefs: { value: SortBy; label: string }[] = [
    { value: "delivered_first", label: "正式交付优先" },
    { value: "recent", label: "按最近时间" },
    { value: "name", label: "按文件名称" },
  ];
  for (const def of sortDefs) {
    const opt = document.createElement("option");
    opt.value = def.value;
    opt.textContent = def.label;
    if (def.value === queryState.sort_by) opt.selected = true;
    sortSelect.appendChild(opt);
  }
  sortSelect.addEventListener("change", () => {
    callbacks.onQueryChange({ sort_by: sortSelect.value as SortBy }, true);
  });

  // Hide missing checkbox
  const hideMissingLabel = document.createElement("label");
  hideMissingLabel.className = "checkbox-control";
  hideMissingLabel.title = "隐藏本地已移动或删除的失效记录";

  const hideMissingInput = document.createElement("input");
  hideMissingInput.type = "checkbox";
  hideMissingInput.checked = queryState.hide_missing;
  hideMissingInput.disabled = loading;
  hideMissingInput.addEventListener("change", () => {
    callbacks.onQueryChange({ hide_missing: hideMissingInput.checked }, true);
  });

  const hideMissingText = document.createElement("span");
  hideMissingText.textContent = "隐藏缺失文件";

  hideMissingLabel.append(hideMissingInput, hideMissingText);

  filters.append(extSelect, sortSelect, hideMissingLabel);
  controlsRow.append(tabs, filters);
  toolbar.appendChild(controlsRow);

  container.appendChild(toolbar);

  // 3. Active Filter Chips bar
  const chips: { label: string; onClear: () => void }[] = [];
  if (queryState.query.trim()) {
    chips.push({
      label: `搜索：${queryState.query.trim()}`,
      onClear: () => callbacks.onQueryChange({ query: "" }, true),
    });
  }
  if (queryState.source_filter !== "all") {
    chips.push({
      label: `来源：${queryState.source_filter === "delivered" ? "正式交付" : "自动记录"}`,
      onClear: () => callbacks.onQueryChange({ source_filter: "all" }, true),
    });
  }
  if (queryState.ext_filter) {
    chips.push({
      label: `扩展名：${formatExtOptionLabel(queryState.ext_filter)}`,
      onClear: () => callbacks.onQueryChange({ ext_filter: "" }, true),
    });
  }
  if (queryState.hide_missing) {
    chips.push({
      label: "已隐藏缺失文件",
      onClear: () => callbacks.onQueryChange({ hide_missing: false }, true),
    });
  }

  if (chips.length > 0) {
    const chipBar = document.createElement("div");
    chipBar.className = "filter-chips";
    chipBar.setAttribute("aria-label", "已生效的筛选条件");

    const chipList = document.createElement("div");
    chipList.className = "filter-chips__list";

    for (const chip of chips) {
      const chipEl = document.createElement("span");
      chipEl.className = "filter-chip";

      const chipText = document.createElement("span");
      chipText.className = "filter-chip__text";
      chipText.textContent = chip.label;

      const chipRemove = document.createElement("button");
      chipRemove.type = "button";
      chipRemove.className = "filter-chip__remove";
      chipRemove.setAttribute("aria-label", `清除筛选：${chip.label}`);
      chipRemove.title = "清除此筛选条件";
      chipRemove.innerHTML = icons.x(11);
      chipRemove.disabled = loading;
      chipRemove.addEventListener("click", chip.onClear);

      chipEl.append(chipText, chipRemove);
      chipList.appendChild(chipEl);
    }

    const resetBtn = document.createElement("button");
    resetBtn.type = "button";
    resetBtn.className = "btn btn--ghost btn--xs filter-chips__reset";
    resetBtn.textContent = "重置筛选";
    resetBtn.disabled = loading;
    resetBtn.addEventListener("click", () => callbacks.onResetFilters());

    chipBar.append(chipList, resetBtn);
    container.appendChild(chipBar);
  }

  // Pagination shared props
  const pagerCommon = {
    page: payload.page,
    totalPages: payload.total_pages,
    pageSize: (payload.page_size as PageSize) || queryState.page_size,
    total: payload.total,
    rangeStart: payload.range_start,
    rangeEnd: payload.range_end,
    loading,
    onPageChange: (nextPage: number) =>
      callbacks.onQueryChange({ page: nextPage }, false),
    onPageSizeChange: (nextSize: PageSize) =>
      callbacks.onQueryChange({ page_size: nextSize }, true),
    onInvalidJump: callbacks.onInvalidJump,
  };

  // 4. Top Pagination
  if (payload.total > 0) {
    container.appendChild(
      renderPagination({
        ...pagerCommon,
        position: "top",
      }),
    );
  }

  // 5. File List or Empty State
  const listWrap = document.createElement("div");
  listWrap.className = loading ? "file-list is-loading" : "file-list";

  if (payload.items.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-state";

    const emptyTitle = document.createElement("div");
    emptyTitle.className = "empty-state__title";
    emptyTitle.textContent =
      chips.length > 0 ? "没有找到符合条件的文件记录" : "交付文件柜暂无记录";

    const emptyDesc = document.createElement("p");
    emptyDesc.className = "empty-state__desc";
    emptyDesc.textContent =
      chips.length > 0
        ? "尝试调整搜索关键词，或清除部分筛选条件后再试。"
        : "当 AI 正式交付成果文件，或写入本地文件时，记录会自动汇总到这里。";

    empty.append(emptyTitle, emptyDesc);

    if (chips.length > 0) {
      const resetEmptyBtn = document.createElement("button");
      resetEmptyBtn.type = "button";
      resetEmptyBtn.className = "btn btn--secondary btn--sm";
      resetEmptyBtn.textContent = "重置筛选";
      resetEmptyBtn.addEventListener("click", () => callbacks.onResetFilters());
      empty.appendChild(resetEmptyBtn);
    }

    listWrap.appendChild(empty);
  } else {
    for (const item of payload.items) {
      listWrap.appendChild(
        renderFileRow({
          item,
          mode: "shelf",
          callbacks: callbacks.rowCallbacks,
        }),
      );
    }
  }

  container.appendChild(listWrap);

  // 6. Bottom Pagination (identical full controls)
  if (payload.total > 0) {
    container.appendChild(
      renderPagination({
        ...pagerCommon,
        position: "bottom",
      }),
    );
  }

  return container;
}
