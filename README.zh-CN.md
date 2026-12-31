# Antigravity（反重力）交付文件柜（`file-delivery`）

> **Google Antigravity（反重力）Windows 本地交付增强插件** — 让 AI 交付的结果文件支持一键**直接用系统默认应用打开**（Excel / Word / PDF / 图片 / 浏览器），一键**直接穿透打开文件存放目录并在资源管理器高亮选中**，全程无黑框。

<p align="left">
  <a href="README.md">English</a> | <strong>简体中文</strong>
</p>

[![CI](https://github.com/x43ab/antigravity-file-delivery/actions/workflows/ci.yml/badge.svg)](https://github.com/x43ab/antigravity-file-delivery/actions/workflows/ci.yml)
[![Platform](https://img.shields.io/badge/platform-Windows-0078D6)](#环境要求)
[![Python](https://img.shields.io/badge/python-3.10%2B%20(纯标准库)-3776AB)](#环境要求)
[![MCP Apps](https://img.shields.io/badge/MCP%20Apps-SEP--1865-6E56CF)](#架构原理)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

面向 **Windows 平台 Google Antigravity**（桌面 App 与 IDE 通用）的轻量零依赖本地插件，一站式解决 AI 交付本地结果文件时的两大高频痛点：

1. **一键用系统默认程序打开**：在聊天气泡内联卡片或侧栏文件柜直接调用 Windows 默认关联程序查看文件内容（`.xlsx` 直开 Excel、`.docx` 直开 Word、`.pdf` 直开默认阅读器、`.html` 直开浏览器、文件夹直接打开）。
2. **一键穿透打开所在目录并高亮选中**：直接调用 Windows 资源管理器并精准高亮定位文件——同目录交付多个文件时还支持**一键批量高亮选中**，全程 **100% 物理无黑框闪烁**。

---

## 为什么做这个插件（解决哪些核心痛点）

在 Windows 上使用 **Google Antigravity（反重力）** 交付本地结果文件时，原生聊天界面长期存在两个高频痛点：
- **痛点 1 — 无法直接用系统默认应用打开文件内容**：点击对话里的 `file:///` 链接会固定进入内置文件查看器，无法直接调用系统默认关联程序；尤其是 `.xlsx` / `.docx` / `.pptx` 等 Office 文件直接落入「不可预览」占位页，不能一键用 Excel / Word / PowerPoint 或默认 PDF 阅读器打开。
- **痛点 2 — 无法直接穿透打开文件的存放目录**：想在 Windows 资源管理器中打开文件所在文件夹，必须经历「点链接 → 进占位页/预览器 → 点 Reveal → 再双击打开」3–4 步繁琐操作，更无法一键同时选中同目录下的多份交付文件。

**交付文件柜（`file-delivery`）** 将 **SEP-1865 MCP App**、精准 **`PostToolUse` 自动记账 Hook**、**标准 Skill** 与**极简全局 Rule** 整合为单一零依赖插件包，彻底补齐「**反重力直接用默认应用打开**」与「**反重力直接打开目录/资源管理器定位**」两项刚需能力：

| 核心能力 | 实际体验 |
| :--- | :--- |
| **聊天内联交付卡片（`deliver_files`）** | 当 AI 正式交付最终成果（报表、文档、图表、网页、压缩包或输出目录）时，自动合并渲染为一张清爽的交互卡片，普通代码微调不刷屏。 |
| **侧栏 / 左侧栏「交付文件柜」（`open_file_shelf`）** | 同时注册右侧边栏（`aux_pane`）与左侧主导航栏（`global`）入口，支持真实数据搜索自动建议、来源切换（`全部 / 正式交付 / 自动记录`）、实数据扩展名筛选、已生效筛选标签条、顶底双完整分页与回到顶部按钮。 |
| **完整四键 + 同目录批量高亮** | 单行标配 **「默认打开」「打开目录」「复制路径」「内置预览」** 四键；同目录交付 ≥2 个文件时自动出现 **「资源管理器同时选中本批文件」** 快捷条。 |
| **后台自动记账 Hook（`PostToolUse`）** | 仅监听写入工具（`write_file` / `edit_file` 等），自动过滤 `.git`、`node_modules`、`__pycache__`、`.venv`、`.system_generated`、`.tmp` 及 Office 锁文件 `~$*`，按路径去重且绝不把「正式交付」降级为「自动记录」。 |
| **100% 无黑框 Win32 原生调用** | 运行期仅用 Python 标准库直调 Win32 API（`os.startfile`、STA 线程 `SHOpenFolderAndSelectItems`、Win32 剪贴板 API），绝不拉起 `cmd.exe` / `powershell.exe` / `clip.exe`。 |

---

## 架构原理

```mermaid
flowchart LR
    Agent["Antigravity Agent"] -->|"deliver_files / open_file_shelf"| MCP["Stdio MCP Server (server.py)"]
    Agent -.->|"write_file / edit_file"| Hook["PostToolUse Hook (hook_record.py)"]
    Hook -->|"并发锁追加 (source=auto)"| Ledger[("PLUGIN_DATA/ledger.jsonl")]
    MCP <-->|"读写与查询 (source=delivered)"| Ledger
    MCP -->|"ui://file-delivery/app.html"| UI["离线单文件 MCP App (内联卡片 / 侧栏 / 全局)"]
    UI -->|"app.callServerTool (visibility: app)"| MCP
    MCP -->|"纯 Win32 API (零黑框)"| Win32["win32_shell.py: os.startfile / SHOpenFolderAndSelectItems / Clipboard"]
    UI -->|"toggle-aux-pane RPC"| Host["Antigravity 内置预览"]
```

---

## 环境要求

- **操作系统**：Windows 10 / 11（64 位）
- **宿主**：Google Antigravity 桌面端或 IDE（自动发现 `%USERPROFILE%\.gemini\config\plugins\`）
- **运行依赖**：本机 `PATH` 可用 **Python 3.10+**（命令为 `python`，已在 Python 3.14 实测通过；**零第三方 `pip` 依赖**）
- **源码二次开发（可选）**：仅在修改 `web/src/` 前端源码时需要 Node.js 20+；普通用户安装**无需 Node.js**（仓库与 Release 均自带预构建离线 `plugin/assets/app.html`）

---

## 快速安装（免 Node.js，30 秒上手）

### 方式一：下载 GitHub Release 压缩包安装（推荐）

1. 前往 [Releases](https://github.com/x43ab/antigravity-file-delivery/releases) 下载 `file-delivery-v0.1.0-windows.zip`。
2. 解压后在目录内运行安装脚本：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_plugin.ps1
```

### 方式二：克隆仓库一键安装

```powershell
git clone https://github.com/x43ab/antigravity-file-delivery.git
cd antigravity-file-delivery
powershell -ExecutionPolicy Bypass -File .\scripts\install_plugin.ps1
```

`install_plugin.ps1` 采用严格白名单，仅拷贝 12 个精简运行时文件（不含 `node_modules` 或 `__pycache__`）到：

```text
%USERPROFILE%\.gemini\config\plugins\file-delivery\
```

Antigravity 会自动发现并热加载插件，无需手工修改配置。*(若当前已打开窗口的左侧主导航栏尚未刷出全局入口，重启一次 Antigravity 即可常驻显示；内联卡片与右侧边栏可立即使用。)*

---

## 日常使用

- **自动弹出交付卡片**：正常对话即可。每当 AI 交付最终报表、文档、网页、图表或导出目录时，内置的 `rules/AGENTS.md` 与 `skills/file-delivery/SKILL.md` 会自动引导其调用一次 `deliver_files`，把本批文件合并成一张卡片。
- **随时打开历史文件柜**：
  - 点击右侧边栏 `+` 菜单或左侧主导航栏里的 **「交付文件柜」**；或
  - 点击任意内联交付卡片右上角的 **「打开文件柜」**；或
  - 直接在对话里说：「打开交付文件柜，查看最近生成的成果文件」。
- **安全清理记录**：文件柜每行的「移除记录」按钮**只删台账记录，绝不删除磁盘上的原始文件**。

---

## 安全防线设计

| 安全机制 | 实现细节 |
| :--- | :--- |
| **工具对模型不可见** | 全部 5 个本地 OS / 台账工具（`app_open_default`、`app_reveal_in_explorer`、`app_copy_path`、`app_list_files`、`app_remove_entry`）均声明 `visibility: ["app"]`，对 LLM 完全隐藏，仅允许用户在 UI 主动点击触发。 |
| **台账路径白名单** | 仅允许操作已记录在 `${PLUGIN_DATA}/ledger.jsonl` 中的规范化本地绝对路径，拒绝任意路径穿越（`NOT_WHITELISTED`）。 |
| **高危可执行后缀拦截** | 禁止一键「默认打开」23 种可执行与脚本后缀（`.exe`、`.bat`、`.cmd`、`.ps1`、`.vbs`、`.vbe`、`.js`、`.jse`、`.wsf`、`.wsh`、`.msi`、`.msp`、`.hta`、`.scr`、`.com`、`.pif`、`.lnk`、`.url`、`.reg`、`.cpl`、`.inf`、`.msc`、`.jar`）并防范尾部点/空格与 ADS `:` 绕过；此类文件仍保留「打开目录」「复制路径」「内置预览」便于人工核验。 |
| **拒绝 UNC 与设备路径** | 严格拦截 `\\server\share`、`\\?\UNC\...`、`\\.\...`、相对路径与空字节，防止意外触发 SMB/Net-NTLM 凭据外泄；正常支持本地盘符与映射盘符（`C:\`、`D:\`、`Z:\`）。 |
| **离线零外链 CSP & 零动态 `innerHTML`** | `assets/app.html` 为单文件完全离线包，零外部脚本/样式/字体/网络请求，已在禁 `Function` 构造器的严格 CSP 条件下实测通过，全仓零动态 `innerHTML` 拼接。 |

安全问题反馈流程见 [SECURITY.md](SECURITY.md)。

---

## 仓库目录结构

```text
antigravity-file-delivery/
├── plugin/                             # 精简运行时目录（部署至 ~/.gemini/config/plugins/file-delivery/）
│   ├── plugin.json                     # Antigravity 插件清单
│   ├── README.md                       # 插件包内置简明说明
│   ├── mcp_config.json                 # Stdio MCP Server 配置（Python 标准库 + PYTHONUTF8=1）
│   ├── hooks.json                      # PostToolUse 自动记账 Hook（仅匹配写入工具）
│   ├── server.py                       # Stdio MCP JSON-RPC 2.0 服务端
│   ├── ledger.py                       # 并发安全 JSONL 台账、去重防降级、噪音过滤与查询分页引擎
│   ├── win32_shell.py                  # 纯 Win32 API 壳层（64 位安全 ctypes，零子进程、零黑框）
│   ├── hook_record.py                  # Fail-open PostToolUse 记录脚本（<100ms）
│   ├── rules/AGENTS.md                 # 交付收尾规范 Rule
│   ├── skills/file-delivery/SKILL.md   # 标准 Antigravity Skill 说明
│   └── assets/
│       ├── logo.svg                    # 插件图标
│       └── app.html                    # 预构建单文件离线 MCP App 前端（约 337 KiB）
├── web/                                # 前端源码（TypeScript + esbuild）
├── scripts/
│   ├── install_plugin.ps1              # 白名单部署脚本（PowerShell 5.1+）
│   ├── uninstall_plugin.ps1            # 安全卸载脚本（默认保留台账数据）
│   └── package_release.ps1             # 打包 Windows Release 压缩包与 SHA-256 校验值
├── tests/
│   └── test_backend.py                 # 后端、Win32 安全防线、台账、MCP 协议与 Hook 自动化测试
└── .github/workflows/ci.yml            # Windows GitHub Actions 持续集成
```

---

## 本地开发、测试与打包

```powershell
# 1. 构建并校验前端离线单文件 HTML
cd web
npm ci
npm run typecheck
npm run build
npm run verify
cd ..

# 2. 运行全套后端、安全防线、MCP Stdio 与 Hook 自动化测试
python -W error::ResourceWarning -m unittest discover -s tests -v

# 3. 同步部署到本机 Antigravity 插件目录
powershell -ExecutionPolicy Bypass -File .\scripts\install_plugin.ps1

# 4. （可选）在 dist/ 下生成可分发的 Windows Release 压缩包与 SHA-256
powershell -ExecutionPolicy Bypass -File .\scripts\package_release.ps1
```

---

## 卸载方式

```powershell
# 卸载插件但保留历史台账记录：
powershell -ExecutionPolicy Bypass -File .\scripts\uninstall_plugin.ps1

# 卸载插件并一并清空持久化台账数据：
powershell -ExecutionPolicy Bypass -File .\scripts\uninstall_plugin.ps1 -PurgeData
```

---

## 常见问题

- **点击按钮会闪黑框吗？**
  不会。「默认打开」直调 `os.startfile`，「打开目录」在独立 STA 线程直调 `SHOpenFolderAndSelectItems`，「复制路径」直调 Win32 剪贴板 API，零控制台子进程。
- **文件交付后被移动或删除了怎么办？**
  卡片与文件柜会自动标出「文件已移动/删除」，禁用「默认打开」与「内置预览」；若上级目录仍存在，「打开目录」会自动降级为打开原目录，同时保留「复制路径」与「移除记录」。
- **为什么左侧主导航栏全页视图里点「内置预览」会提示不支持？**
  Antigravity 的 `toggle-aux-pane` 扩展依赖会话侧栏，全页全局视图下无侧栏；此时界面会自动给出轻提示，引导你点「默认打开」或切回会话侧栏预览。

---

## 参与贡献与开源协议

欢迎提交 Issue 与 Pull Request，请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [CHANGELOG.md](CHANGELOG.md)。

本项目基于 [MIT License](LICENSE) 开源。
