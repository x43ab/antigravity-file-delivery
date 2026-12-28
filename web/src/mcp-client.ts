import {
  App,
  applyDocumentTheme,
  applyHostFonts,
  applyHostStyleVariables,
  type McpUiHostCapabilities,
  type McpUiHostContext,
  type McpUiToolCancelledNotification,
  type McpUiToolInputNotification,
  type McpUiToolResultNotification,
} from "@modelcontextprotocol/ext-apps";
import { z } from "zod/v4";

const ToggleAuxPaneResultSchema = z
  .object({
    isError: z.boolean().optional(),
  })
  .passthrough();

export interface McpAppCallbacks {
  onToolInput: (params: McpUiToolInputNotification["params"]) => void;
  onToolResult: (params: McpUiToolResultNotification["params"]) => void;
  onToolCancelled: (params: McpUiToolCancelledNotification["params"]) => void;
  onHostContextChanged?: (ctx: McpUiHostContext) => void;
}

export interface PreviewResult {
  ok: boolean;
  message: string;
}

const PREVIEW_UNSUPPORTED_MSG =
  "当前视图或工作区外文件不支持内置预览，请点击「默认打开」";

function applyHostContext(ctx: McpUiHostContext | undefined): void {
  if (!ctx) return;
  if (ctx.theme) {
    applyDocumentTheme(ctx.theme);
  }
  if (ctx.styles?.variables) {
    applyHostStyleVariables(ctx.styles.variables);
  }
  if (ctx.styles?.css?.fonts) {
    applyHostFonts(ctx.styles.css.fonts);
  }
}

export function extractTextFromContent(content: unknown): string {
  if (!Array.isArray(content)) return "";
  const parts: string[] = [];
  for (const block of content) {
    if (
      block &&
      typeof block === "object" &&
      "type" in block &&
      (block as { type?: unknown }).type === "text" &&
      "text" in block &&
      typeof (block as { text?: unknown }).text === "string"
    ) {
      parts.push((block as { text: string }).text);
    }
  }
  return parts.join("\n").trim();
}

export class FileDeliveryMcpClient {
  private readonly app: App;
  private connected = false;

  constructor(callbacks: McpAppCallbacks) {
    this.app = new App(
      { name: "file-delivery", version: "1.0.0" },
      {},
      { autoResize: true },
    );

    // Strictly register all handlers BEFORE app.connect() so no notification is missed
    this.app.ontoolinput = (params) => {
      callbacks.onToolInput(params);
    };

    this.app.ontoolresult = (params) => {
      callbacks.onToolResult(params);
    };

    this.app.ontoolcancelled = (params) => {
      callbacks.onToolCancelled(params);
    };

    this.app.onhostcontextchanged = (ctx) => {
      applyHostContext(ctx);
      callbacks.onHostContextChanged?.(ctx);
    };
  }

  async connect(): Promise<{
    connected: boolean;
    standalone: boolean;
    capabilities?: McpUiHostCapabilities;
    context?: McpUiHostContext;
  }> {
    if (window.parent === window) {
      return { connected: false, standalone: true };
    }

    await this.app.connect();
    this.connected = true;

    const context = this.app.getHostContext();
    applyHostContext(context);

    return {
      connected: true,
      standalone: false,
      capabilities: this.app.getHostCapabilities(),
      context,
    };
  }

  isConnected(): boolean {
    return this.connected;
  }

  canCallServerTools(): boolean {
    if (!this.connected) return false;
    const caps = this.app.getHostCapabilities();
    // If hostCapabilities omits serverTools explicitly as falsy, check gracefully
    return caps ? Boolean(caps.serverTools) : true;
  }

  async callServerTool<T>(
    name: string,
    args: Record<string, unknown>,
  ): Promise<T> {
    if (!this.connected) {
      throw new Error("尚未连接到 Antigravity 宿主服务");
    }

    const result = await this.app.callServerTool({
      name,
      arguments: args,
    });

    if (result.structuredContent && typeof result.structuredContent === "object") {
      return result.structuredContent as T;
    }

    const text = extractTextFromContent(result.content);
    if (result.isError) {
      throw new Error(text || `调用工具 ${name} 失败`);
    }

    if (text) {
      try {
        return JSON.parse(text) as T;
      } catch {
        // Fall through to error
      }
    }

    throw new Error(`工具 ${name} 未返回结构化数据`);
  }

  async previewInAuxPane(uri: string): Promise<PreviewResult> {
    if (!this.connected) {
      return { ok: false, message: PREVIEW_UNSUPPORTED_MSG };
    }
    if (!uri || !uri.startsWith("file://")) {
      return { ok: false, message: PREVIEW_UNSUPPORTED_MSG };
    }

    try {
      const req = {
        method: "com.google.antigravity/toggle-aux-pane",
        params: {
          tabType: "fileView",
          uri,
        },
      } as unknown as Parameters<App["request"]>[0];

      const response = await this.app.request(req, ToggleAuxPaneResultSchema);
      if (response && response.isError === true) {
        return { ok: false, message: PREVIEW_UNSUPPORTED_MSG };
      }
      return { ok: true, message: "已在侧栏打开内置预览" };
    } catch (err: unknown) {
      // Handle JSON-RPC -32601 (method not found) or any host rejection gracefully
      const code =
        err && typeof err === "object" && "code" in err
          ? (err as { code?: unknown }).code
          : undefined;
      if (code === -32601) {
        return { ok: false, message: PREVIEW_UNSUPPORTED_MSG };
      }
      return { ok: false, message: PREVIEW_UNSUPPORTED_MSG };
    }
  }
}
