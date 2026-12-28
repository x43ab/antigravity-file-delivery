import { icons } from "./icons.js";

export type ToastKind = "info" | "success" | "warning" | "error";

interface ToastEntry {
  el: HTMLDivElement;
  timer: number;
}

export class ToastManager {
  private container: HTMLDivElement;
  private active: ToastEntry[] = [];
  private readonly maxVisible = 3;

  constructor(root: HTMLElement) {
    this.container = document.createElement("div");
    this.container.className = "toast-stack";
    this.container.setAttribute("role", "status");
    this.container.setAttribute("aria-live", "polite");
    root.appendChild(this.container);
  }

  show(message: string, kind: ToastKind = "info", durationMs?: number): void {
    const clean = message.trim();
    if (!clean) return;

    while (this.active.length >= this.maxVisible) {
      const oldest = this.active.shift();
      if (oldest) {
        window.clearTimeout(oldest.timer);
        oldest.el.remove();
      }
    }

    const toast = document.createElement("div");
    toast.className = `toast toast--${kind}`;

    const iconSpan = document.createElement("span");
    iconSpan.className = "toast__icon";
    iconSpan.innerHTML =
      kind === "success"
        ? icons.check(14)
        : kind === "warning" || kind === "error"
          ? icons.alertTriangle(14)
          : icons.info(14);

    const textSpan = document.createElement("span");
    textSpan.className = "toast__text";
    textSpan.textContent = clean;

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "toast__close";
    closeBtn.setAttribute("aria-label", "关闭提示");
    closeBtn.innerHTML = icons.x(12);

    toast.append(iconSpan, textSpan, closeBtn);
    this.container.appendChild(toast);

    const dismiss = () => {
      const idx = this.active.findIndex((entry) => entry.el === toast);
      if (idx >= 0) {
        const entry = this.active[idx];
        if (entry) window.clearTimeout(entry.timer);
        this.active.splice(idx, 1);
      }
      toast.remove();
    };

    closeBtn.addEventListener("click", dismiss);
    const delay = durationMs ?? (kind === "warning" || kind === "error" ? 4500 : 3000);
    const timer = window.setTimeout(dismiss, delay);
    this.active.push({ el: toast, timer });
  }
}
