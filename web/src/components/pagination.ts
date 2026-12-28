import { buildPageTokens } from "../format.js";
import type { PageSize } from "../types.js";

export interface PaginationOptions {
  position: "top" | "bottom";
  page: number;
  totalPages: number;
  pageSize: PageSize;
  total: number;
  rangeStart: number;
  rangeEnd: number;
  loading: boolean;
  onPageChange: (page: number) => void;
  onPageSizeChange: (pageSize: PageSize) => void;
  onInvalidJump: (message: string) => void;
}

const PAGE_SIZE_OPTIONS: PageSize[] = [10, 20, 50];

export function renderPagination(options: PaginationOptions): HTMLElement {
  const {
    position,
    page,
    totalPages,
    pageSize,
    total,
    rangeStart,
    rangeEnd,
    loading,
    onPageChange,
    onPageSizeChange,
    onInvalidJump,
  } = options;

  const safeTotalPages = Math.max(1, totalPages);
  const safePage = Math.min(safeTotalPages, Math.max(1, page));

  const nav = document.createElement("nav");
  nav.className = `pager pager--${position}`;
  nav.setAttribute(
    "aria-label",
    position === "top" ? "顶部分页导航" : "底部分页导航",
  );

  // Left: Range summary + page size selector
  const left = document.createElement("div");
  left.className = "pager__left";

  const summary = document.createElement("span");
  summary.className = "pager__summary";
  summary.textContent =
    total > 0
      ? `第 ${rangeStart}–${rangeEnd} 条 / 共 ${total} 条`
      : "共 0 条";
  left.appendChild(summary);

  const sizeWrap = document.createElement("label");
  sizeWrap.className = "pager__size";

  const sizePrefix = document.createElement("span");
  sizePrefix.textContent = "每页";

  const sizeSelect = document.createElement("select");
  sizeSelect.className = "select select--xs pager__size-select";
  sizeSelect.disabled = loading;
  sizeSelect.setAttribute("aria-label", "每页显示条数");
  for (const sizeOpt of PAGE_SIZE_OPTIONS) {
    const opt = document.createElement("option");
    opt.value = String(sizeOpt);
    opt.textContent = `${sizeOpt}`;
    if (sizeOpt === pageSize) opt.selected = true;
    sizeSelect.appendChild(opt);
  }
  sizeSelect.addEventListener("change", () => {
    const parsed = Number(sizeSelect.value) as PageSize;
    if (PAGE_SIZE_OPTIONS.includes(parsed) && parsed !== pageSize) {
      onPageSizeChange(parsed);
    }
  });

  const sizeSuffix = document.createElement("span");
  sizeSuffix.textContent = "条";

  sizeWrap.append(sizePrefix, sizeSelect, sizeSuffix);
  left.appendChild(sizeWrap);

  // Right: Navigation buttons + page numbers + jump-to-page
  const right = document.createElement("div");
  right.className = "pager__right";

  const controls = document.createElement("div");
  controls.className = "pager__buttons";

  const makeNavBtn = (
    text: string,
    targetPage: number,
    disabled: boolean,
    isActive = false,
  ): HTMLButtonElement => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = isActive ? "pager__btn is-active" : "pager__btn";
    btn.textContent = text;
    btn.disabled = loading || disabled;
    if (isActive) {
      btn.setAttribute("aria-current", "page");
    }
    btn.addEventListener("click", () => {
      if (loading || disabled || targetPage === safePage) return;
      onPageChange(targetPage);
    });
    return btn;
  };

  controls.appendChild(makeNavBtn("首页", 1, safePage <= 1));
  controls.appendChild(makeNavBtn("上一页", safePage - 1, safePage <= 1));

  const tokens = buildPageTokens(safePage, safeTotalPages);
  for (const token of tokens) {
    if (token === "ellipsis") {
      const dots = document.createElement("span");
      dots.className = "pager__ellipsis";
      dots.setAttribute("aria-hidden", "true");
      dots.textContent = "…";
      controls.appendChild(dots);
    } else {
      controls.appendChild(
        makeNavBtn(String(token), token, false, token === safePage),
      );
    }
  }

  controls.appendChild(
    makeNavBtn("下一页", safePage + 1, safePage >= safeTotalPages),
  );
  controls.appendChild(
    makeNavBtn("末页", safeTotalPages, safePage >= safeTotalPages),
  );

  // Jump-to-page input + button
  const jump = document.createElement("div");
  jump.className = "pager__jump";

  const jumpPrefix = document.createElement("span");
  jumpPrefix.textContent = "跳至";

  const jumpInput = document.createElement("input");
  jumpInput.type = "text";
  jumpInput.inputMode = "numeric";
  jumpInput.className = "input input--xs pager__jump-input";
  jumpInput.placeholder = String(safePage);
  jumpInput.value = "";
  jumpInput.disabled = loading || safeTotalPages <= 1;
  jumpInput.setAttribute(
    "aria-label",
    `输入页码（1 至 ${safeTotalPages}）`,
  );

  const jumpSuffix = document.createElement("span");
  jumpSuffix.textContent = "页";

  const jumpBtn = document.createElement("button");
  jumpBtn.type = "button";
  jumpBtn.className = "pager__btn pager__jump-btn";
  jumpBtn.textContent = "跳转";
  jumpBtn.disabled = loading || safeTotalPages <= 1;

  const submitJump = () => {
    if (loading || safeTotalPages <= 1) return;
    const raw = jumpInput.value.trim();
    if (!raw) {
      jumpInput.focus();
      return;
    }
    if (!/^\d+$/.test(raw)) {
      onInvalidJump(`请输入 1 至 ${safeTotalPages} 之间的有效整数页码`);
      jumpInput.select();
      return;
    }
    const target = Number.parseInt(raw, 10);
    if (target < 1 || target > safeTotalPages) {
      onInvalidJump(`页码超出范围，请输入 1 至 ${safeTotalPages} 之间的页码`);
      jumpInput.select();
      return;
    }
    jumpInput.value = "";
    if (target !== safePage) {
      onPageChange(target);
    }
  };

  jumpInput.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") {
      ev.preventDefault();
      submitJump();
    }
  });
  jumpBtn.addEventListener("click", submitJump);

  jump.append(jumpPrefix, jumpInput, jumpSuffix, jumpBtn);
  right.append(controls, jump);

  nav.append(left, right);
  return nav;
}
