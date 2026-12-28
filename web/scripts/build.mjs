import { build } from "esbuild";
import { mkdir, readFile, stat, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const WEB_DIR = path.resolve(__dirname, "..");
const ENTRY_TS = path.join(WEB_DIR, "src", "main.ts");
const CSS_PATH = path.join(WEB_DIR, "src", "styles.css");
const OUT_HTML = path.resolve(WEB_DIR, "..", "plugin", "assets", "app.html");

const MAX_BYTES = 10 * 1024 * 1024; // 10 MiB Antigravity MCP App limit

function escapeInlineScript(js) {
  // Prevent premature </script> closing tags inside string literals
  return js.replace(/<\/script/gi, "<\\/script");
}

function escapeInlineStyle(css) {
  return css.replace(/<\/style/gi, "<\\/style");
}

async function run() {
  const [jsResult, rawCss] = await Promise.all([
    build({
      entryPoints: [ENTRY_TS],
      bundle: true,
      write: false,
      format: "iife",
      target: ["es2022"],
      platform: "browser",
      charset: "utf8",
      minify: true,
      legalComments: "none",
      define: {
        "process.env.NODE_ENV": '"production"',
      },
    }),
    readFile(CSS_PATH, "utf8"),
  ]);

  const jsFile = jsResult.outputFiles?.[0];
  if (!jsFile) {
    throw new Error("esbuild produced no JavaScript output");
  }

  const cssResult = await build({
    stdin: {
      contents: rawCss,
      loader: "css",
      resolveDir: path.dirname(CSS_PATH),
    },
    bundle: false,
    write: false,
    minify: true,
  });

  const cssFile = cssResult.outputFiles?.[0];
  if (!cssFile) {
    throw new Error("esbuild produced no CSS output");
  }

  const inlinedCss = escapeInlineStyle(cssFile.text.trim());
  const inlinedJs = escapeInlineScript(jsFile.text.trim());

  const html = [
    "<!doctype html>",
    '<html lang="zh-CN">',
    "<head>",
    '  <meta charset="utf-8">',
    '  <meta name="viewport" content="width=device-width, initial-scale=1">',
    "  <title>交付文件柜</title>",
    `  <style>${inlinedCss}</style>`,
    "</head>",
    "<body>",
    '  <div id="app" class="app-root"></div>',
    `  <script>${inlinedJs}</script>`,
    "</body>",
    "</html>",
    "",
  ].join("\n");

  await mkdir(path.dirname(OUT_HTML), { recursive: true });
  await writeFile(OUT_HTML, html, { encoding: "utf8" });

  // Post-build CSP & artifact integrity checks
  const info = await stat(OUT_HTML);
  const written = await readFile(OUT_HTML, "utf8");

  if (info.size === 0) {
    throw new Error("Built app.html is empty");
  }
  if (info.size >= MAX_BYTES) {
    throw new Error(`Built app.html exceeds 10 MiB limit (${info.size} bytes)`);
  }

  const forbiddenPatterns = [
    /<script[^>]+src\s*=/i,
    /<link[^>]+href\s*=/i,
    /@import\s+url\(/i,
    /https?:\/\/fonts\.googleapis\.com/i,
    /https?:\/\/cdn\./i,
  ];
  for (const pattern of forbiddenPatterns) {
    if (pattern.test(written)) {
      throw new Error(`CSP violation detected in app.html matching ${pattern}`);
    }
  }

  const kb = (info.size / 1024).toFixed(2);
  console.log(`[build] Wrote ${OUT_HTML} (${info.size} bytes / ${kb} KiB)`);
}

run().catch((err) => {
  console.error("[build] Failed:", err);
  process.exitCode = 1;
});
