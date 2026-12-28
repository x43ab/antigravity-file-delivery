import assert from "node:assert/strict";
import { readFile, stat } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const WEB_DIR = path.resolve(__dirname, "..");
const OUT_HTML = path.resolve(WEB_DIR, "..", "plugin", "assets", "app.html");

async function verifyBundleHtml() {
  const info = await stat(OUT_HTML);
  assert.ok(info.isFile(), "app.html must be a regular file");
  assert.ok(info.size > 0, "app.html must be non-empty");
  assert.ok(info.size < 10 * 1024 * 1024, "app.html must be < 10 MiB");

  const buf = await readFile(OUT_HTML);
  const hasBom = buf[0] === 0xef && buf[1] === 0xbb && buf[2] === 0xbf;
  assert.equal(hasBom, false, "app.html must be UTF-8 without BOM");

  const html = buf.toString("utf8");
  assert.equal(html.includes("\r\n"), false, "app.html must use LF line endings");

  const styleMatch = html.match(/<style>([\s\S]*?)<\/style>/);
  const scriptMatch = html.match(/<script>([\s\S]*?)<\/script>/);
  assert.ok(styleMatch?.[1], "app.html must contain inline <style>");
  assert.ok(scriptMatch?.[1], "app.html must contain inline <script>");

  // CSP checks (default-src 'none')
  assert.equal(/<script[^>]+src\s*=/i.test(html), false, "No external <script src>");
  assert.equal(/<link[^>]+href\s*=/i.test(html), false, "No external <link href>");
  assert.equal(/@import\s+url\(/i.test(styleMatch[1]), false, "No CSS @import url()");
  assert.equal(
    /url\(\s*['"]?https?:/i.test(styleMatch[1]),
    false,
    "No external http(s) CSS url()",
  );
  assert.equal(/\bfetch\s*\(/i.test(scriptMatch[1]), false, "No fetch() calls");
  assert.equal(/XMLHttpRequest/.test(scriptMatch[1]), false, "No XMLHttpRequest");

  // Validate JavaScript syntax parses cleanly
  new Function(scriptMatch[1]);

  // Verify protocol & tool names exist in bundle
  const requiredTokens = [
    "ui/initialize",
    "com.google.antigravity/toggle-aux-pane",
    "app_list_files",
    "app_open_default",
    "app_reveal_in_explorer",
    "app_copy_path",
    "app_remove_entry",
    "在资源管理器同时高亮选中本批",
    "仅从文件柜移除记录，不删除本地文件",
    "当前视图或工作区外文件不支持内置预览",
    "回到顶部",
    "重置筛选",
    "隐藏缺失文件",
  ];
  for (const token of requiredTokens) {
    assert.ok(
      scriptMatch[1].includes(token),
      `Expected bundle to include required contract/UI token: ${token}`,
    );
  }

  console.log(
    `[verify] Bundle OK: ${OUT_HTML} (${info.size} bytes / ${(info.size / 1024).toFixed(2)} KiB)`,
  );
}

async function verifyFormatHelpers() {
  const result = await build({
    entryPoints: [path.join(WEB_DIR, "src", "format.ts")],
    bundle: true,
    write: false,
    format: "esm",
    platform: "node",
  });
  const code = result.outputFiles[0].text;
  const dataUrl = `data:text/javascript;base64,${Buffer.from(code).toString("base64")}`;
  const mod = await import(dataUrl);

  // Pagination token tests
  assert.deepEqual(mod.buildPageTokens(1, 1), [1]);
  assert.deepEqual(mod.buildPageTokens(1, 5), [1, 2, 3, 4, 5]);
  assert.deepEqual(mod.buildPageTokens(1, 7), [1, 2, 3, 4, 5, 6, 7]);
  assert.deepEqual(mod.buildPageTokens(1, 12), [1, 2, "ellipsis", 12]);
  assert.deepEqual(mod.buildPageTokens(6, 12), [1, "ellipsis", 5, 6, 7, "ellipsis", 12]);
  assert.deepEqual(mod.buildPageTokens(12, 12), [1, "ellipsis", 11, 12]);

  // File size formatting
  assert.equal(mod.formatBytes(0), "0 B");
  assert.equal(mod.formatBytes(512), "512 B");
  assert.equal(mod.formatBytes(1536), "1.50 KB");
  assert.equal(mod.formatBytes(1024 * 1024 * 12.5), "12.5 MB");

  // File classification
  assert.equal(
    mod.classifyFileType({
      ext: ".xlsx",
      is_dir: false,
      exists: true,
      safety_status: "safe_file",
    }).kind,
    "excel",
  );
  assert.equal(
    mod.classifyFileType({
      ext: ".exe",
      is_dir: false,
      exists: true,
      safety_status: "blocked_executable",
    }).kind,
    "blocked",
  );
  assert.equal(
    mod.classifyFileType({
      ext: "",
      is_dir: true,
      exists: true,
      safety_status: "directory",
    }).kind,
    "dir",
  );
  assert.equal(
    mod.classifyFileType({
      ext: ".pdf",
      is_dir: false,
      exists: false,
      safety_status: "missing",
    }).kind,
    "missing",
  );

  // Directory display helper
  assert.equal(mod.getDirDisplayName("D:\\Work\\Reports\\outputs"), "D:\\…\\outputs");
  assert.equal(mod.getDirDisplayName("D:\\outputs"), "D:\\outputs");

  // Extension filter normalization & labels (must match plugin/ledger.py)
  assert.equal(mod.normalizeExtFilter(""), "");
  assert.equal(mod.normalizeExtFilter("all"), "");
  assert.equal(mod.normalizeExtFilter(" ALL "), "");
  assert.equal(mod.normalizeExtFilter("pdf"), ".pdf");
  assert.equal(mod.normalizeExtFilter(".PDF"), ".pdf");
  assert.equal(mod.normalizeExtFilter("directory"), "__dir__");
  assert.equal(mod.normalizeExtFilter("__dir__"), "__dir__");
  assert.equal(mod.formatExtOptionLabel("__dir__"), "文件夹");
  assert.equal(mod.formatExtOptionLabel(".XLSX"), ".xlsx");

  console.log("[verify] Pure helper unit assertions OK");
}

async function main() {
  await verifyBundleHtml();
  await verifyFormatHelpers();
}

main().catch((err) => {
  console.error("[verify] Failed:", err);
  process.exitCode = 1;
});
