import { classifyFileType, formatBytes, formatTimestamp } from "../format.js";
import { icons } from "../icons.js";
import type { FileItem, FileRowCallbacks } from "../types.js";

export interface FileRowOptions {
  item: FileItem;
  mode: "inline" | "shelf";
  callbacks: FileRowCallbacks;
}

function makeActionButton(opts: {
  label: string;
  iconHtml: string;
  title: string;
  variant?: "primary" | "default" | "danger-ghost";
  iconOnly?: boolean;
  disabled?: boolean;
  onClick: (btn: HTMLButtonElement) => Promise<void>;
}): HTMLButtonElement {
  const btn = document.createElement("button");
  btn.type = "button";
  const classes = ["btn", "btn--sm"];
  if (opts.variant === "primary") classes.push("btn--primary");
  else if (opts.variant === "danger-ghost") classes.push("btn--danger-ghost");
  else classes.push("btn--secondary");
  if (opts.iconOnly) classes.push("btn--icon-only");
  btn.className = classes.join(" ");
  btn.title = opts.title;
  btn.setAttribute("aria-label", opts.iconOnly ? opts.title : opts.label);
  btn.disabled = Boolean(opts.disabled);

  const iconSpan = document.createElement("span");
  iconSpan.className = "btn__icon";
  iconSpan.innerHTML = opts.iconHtml;
  btn.appendChild(iconSpan);

  if (!opts.iconOnly) {
    const labelSpan = document.createElement("span");
    labelSpan.className = "btn__label";
    labelSpan.textContent = opts.label;
    btn.appendChild(labelSpan);
  }

  let busy = false;
  btn.addEventListener("click", async () => {
    if (busy || btn.disabled) return;
    busy = true;
    btn.disabled = true;
    btn.classList.add("is-busy");
    try {
      await opts.onClick(btn);
    } finally {
      busy = false;
      btn.classList.remove("is-busy");
      if (!opts.disabled) {
        btn.disabled = false;
      }
    }
  });

  return btn;
}

export function renderFileRow(options: FileRowOptions): HTMLElement {
  const { item, mode, callbacks } = options;
  const visual = classifyFileType(item);
  const isMissing = item.safety_status === "missing" || !item.exists;
  const isBlocked = item.safety_status === "blocked_executable";
  const isInvalid = item.safety_status === "invalid_path";

  const row = document.createElement("article");
  row.className = "file-row";
  if (isMissing) row.classList.add("file-row--missing");
  if (isBlocked || isInvalid) row.classList.add("file-row--blocked");
  row.dataset.itemId = item.id;

  // Top section: icon tile + info
  const main = document.createElement("div");
  main.className = "file-row__main";

  // Type badge tile
  const tile = document.createElement("div");
  tile.className = `file-tile file-tile--${visual.kind}`;
  tile.title = item.is_dir ? "文件夹" : item.ext || "文件";
  if (visual.kind === "dir") {
    tile.innerHTML = icons.folder(16);
  } else if (visual.kind === "blocked") {
    tile.innerHTML = icons.shieldAlert(15);
  } else {
    tile.textContent = visual.shortLabel;
  }

  // Details block
  const info = document.createElement("div");
  info.className = "file-row__info";

  // Primary line: title + optional real filename + badges
  const titleLine = document.createElement("div");
  titleLine.className = "file-row__title-line";

  const displayTitle = item.label?.trim() || item.name || item.path;
  const titleEl = document.createElement("span");
  titleEl.className = "file-row__title";
  titleEl.textContent = displayTitle;
  titleEl.title = item.path || displayTitle;
  titleLine.appendChild(titleEl);

  if (item.label?.trim() && item.name && item.label.trim() !== item.name) {
    const rawName = document.createElement("span");
    rawName.className = "file-row__filename";
    rawName.textContent = item.name;
    rawName.title = item.name;
    titleLine.appendChild(rawName);
  }

  if (mode === "shelf") {
    const sourceBadge = document.createElement("span");
    sourceBadge.className =
      item.source === "delivered"
        ? "badge badge--source-delivered"
        : "badge badge--source-auto";
    sourceBadge.textContent = item.source === "delivered" ? "正式交付" : "自动记录";
    titleLine.appendChild(sourceBadge);
  }

  if (isBlocked) {
    const blockedBadge = document.createElement("span");
    blockedBadge.className = "badge badge--danger";
    blockedBadge.textContent = "高危拦截";
    blockedBadge.title =
      item.block_reason || "高危可执行/脚本文件禁止一键默认打开，可通过「打开目录」自行核验";
    titleLine.appendChild(blockedBadge);
  } else if (isInvalid) {
    const invalidBadge = document.createElement("span");
    invalidBadge.className = "badge badge--danger";
    invalidBadge.textContent = "路径无效";
    invalidBadge.title = item.block_reason || "非法的本地路径";
    titleLine.appendChild(invalidBadge);
  } else if (isMissing) {
    const missingBadge = document.createElement("span");
    missingBadge.className = "badge badge--warning";
    missingBadge.textContent = "已移动或删除";
    missingBadge.title = "本地文件或目录当前不存在，可能已被移动、重命名或删除";
    titleLine.appendChild(missingBadge);
  }

  info.appendChild(titleLine);

  // Secondary line: directory + size + modified time
  const metaLine = document.createElement("div");
  metaLine.className = "file-row__meta";

  const dirSpan = document.createElement("span");
  dirSpan.className = "file-row__dir";
  dirSpan.textContent = item.dir || item.path;
  dirSpan.title = item.path;
  metaLine.appendChild(dirSpan);

  const statsGroup = document.createElement("span");
  statsGroup.className = "file-row__stats";

  if (item.is_dir) {
    const dirKind = document.createElement("span");
    dirKind.className = "file-row__stat";
    dirKind.textContent = "文件夹";
    statsGroup.appendChild(dirKind);
  } else if (!isMissing && Number.isFinite(item.size_bytes) && item.size_bytes >= 0) {
    const sizeSpan = document.createElement("span");
    sizeSpan.className = "file-row__stat";
    sizeSpan.textContent = formatBytes(item.size_bytes);
    statsGroup.appendChild(sizeSpan);
  }

  const timeIso = item.mtime_iso || item.recorded_at;
  const formattedTime = formatTimestamp(timeIso);
  if (formattedTime) {
    const timeSpan = document.createElement("span");
    timeSpan.className = "file-row__stat";
    timeSpan.textContent = formattedTime;
    timeSpan.title = timeIso;
    statsGroup.appendChild(timeSpan);
  }

  if (statsGroup.childElementCount > 0) {
    metaLine.appendChild(statsGroup);
  }

  info.appendChild(metaLine);

  if (item.note?.trim()) {
    const noteEl = document.createElement("div");
    noteEl.className = "file-row__note";
    noteEl.textContent = item.note.trim();
    noteEl.title = item.note.trim();
    info.appendChild(noteEl);
  }

  main.append(tile, info);
  row.appendChild(main);

  // Actions bar: all 4 core buttons + optional shelf remove button
  const actions = document.createElement("div");
  actions.className = "file-row__actions";

  // 1. Default Open
  const openDisabled = isBlocked || isMissing || isInvalid;
  const openLabel = item.is_dir ? "打开文件夹" : "默认打开";
  let openTitle: string;
  if (isBlocked) {
    openTitle =
      item.block_reason ||
      "高危可执行或脚本文件已拦截，禁止直接打开；请使用「打开目录」定位查看";
  } else if (isInvalid) {
    openTitle = item.block_reason || "本地路径无效，无法打开";
  } else if (isMissing) {
    openTitle = "本地文件已移动或删除，无法直接打开";
  } else {
    openTitle = item.is_dir
      ? "在资源管理器中打开该文件夹"
      : "使用系统默认程序打开该文件";
  }

  actions.appendChild(
    makeActionButton({
      label: openLabel,
      iconHtml: icons.openExternal(13),
      title: openTitle,
      variant: openDisabled ? "default" : "primary",
      disabled: openDisabled,
      onClick: async () => {
        await callbacks.onOpenDefault(item);
      },
    }),
  );

  // 2. Reveal in Explorer
  const revealDisabled = isInvalid || (!item.exists && !item.parent_exists);
  let revealLabel = "打开目录";
  if (item.is_dir) {
    revealLabel = "定位上级";
  } else if (!item.exists && item.parent_exists) {
    revealLabel = "打开原目录";
  }

  let revealTitle: string;
  if (isInvalid) {
    revealTitle = item.block_reason || "路径无效，无法定位目录";
  } else if (!item.exists && !item.parent_exists) {
    revealTitle = "目标文件及其上级目录均不存在";
  } else if (item.is_dir) {
    revealTitle = "在资源管理器中打开上级目录并选中该文件夹";
  } else if (!item.exists && item.parent_exists) {
    revealTitle = "原文件已不存在，打开其原所在目录";
  } else {
    revealTitle = "在资源管理器中打开所在目录并高亮选中";
  }

  actions.appendChild(
    makeActionButton({
      label: revealLabel,
      iconHtml: icons.folderOpen(13),
      title: revealTitle,
      disabled: revealDisabled,
      onClick: async () => {
        await callbacks.onReveal(item);
      },
    }),
  );

  // 3. Copy Path (with transient "已复制" feedback)
  const copyDisabled = isInvalid || !item.path;
  let copyTitle: string;
  if (isInvalid) {
    copyTitle = item.block_reason || "本地路径无效，无法复制";
  } else if (!item.path) {
    copyTitle = "无可用路径";
  } else {
    copyTitle = `复制完整路径：${item.path}`;
  }

  let copyFeedbackTimer: number | undefined;
  actions.appendChild(
    makeActionButton({
      label: "复制路径",
      iconHtml: icons.copy(13),
      title: copyTitle,
      disabled: copyDisabled,
      onClick: async (btn) => {
        const ok = await callbacks.onCopyPath(item);
        if (!ok) return;
        const iconSpan = btn.querySelector(".btn__icon");
        const labelSpan = btn.querySelector(".btn__label");
        if (copyFeedbackTimer !== undefined) {
          window.clearTimeout(copyFeedbackTimer);
        }
        btn.classList.add("is-copied");
        if (iconSpan) iconSpan.innerHTML = icons.check(13);
        if (labelSpan) labelSpan.textContent = "已复制";
        copyFeedbackTimer = window.setTimeout(() => {
          btn.classList.remove("is-copied");
          if (iconSpan) iconSpan.innerHTML = icons.copy(13);
          if (labelSpan) labelSpan.textContent = "复制路径";
          copyFeedbackTimer = undefined;
        }, 1800);
      },
    }),
  );

  // 4. Built-in Preview
  const previewDisabled = item.is_dir || isMissing || isInvalid || !item.uri;
  let previewTitle: string;
  if (item.is_dir) {
    previewTitle = "文件夹不支持内置预览，请点击「打开文件夹」";
  } else if (isMissing) {
    previewTitle = "文件已移动或删除，无法预览";
  } else if (isInvalid || !item.uri) {
    previewTitle = "文件路径无效，无法预览";
  } else {
    previewTitle = "在 Antigravity 侧栏中内置预览该文件";
  }

  actions.appendChild(
    makeActionButton({
      label: "内置预览",
      iconHtml: icons.eye(13),
      title: previewTitle,
      disabled: previewDisabled,
      onClick: async () => {
        await callbacks.onPreview(item);
      },
    }),
  );

  // 5. Shelf-only Remove Entry button
  if (mode === "shelf" && callbacks.onRemove) {
    const removeFn = callbacks.onRemove;
    const spacer = document.createElement("span");
    spacer.className = "file-row__actions-spacer";
    actions.appendChild(spacer);

    actions.appendChild(
      makeActionButton({
        label: "移除记录",
        iconHtml: icons.trash(13),
        title: "仅从文件柜移除记录，不删除本地文件",
        variant: "danger-ghost",
        iconOnly: true,
        onClick: async () => {
          await removeFn(item);
        },
      }),
    );
  }

  row.appendChild(actions);
  return row;
}
