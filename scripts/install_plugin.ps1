param(
    [string]$TargetDir = (Join-Path $env:USERPROFILE ".gemini\config\plugins\file-delivery"),
    [switch]$SkipHtmlCheck
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$PluginSrc = Join-Path $RepoRoot "plugin"

if (-not (Test-Path -LiteralPath $PluginSrc -PathType Container)) {
    Write-Error "Plugin source directory not found: $PluginSrc"
    exit 1
}

$RequiredFiles = @(
    "plugin.json",
    "README.md",
    "mcp_config.json",
    "hooks.json",
    "server.py",
    "ledger.py",
    "win32_shell.py",
    "hook_record.py",
    "rules\AGENTS.md",
    "skills\file-delivery\SKILL.md",
    "assets\logo.svg"
)

foreach ($rel in $RequiredFiles) {
    $srcPath = Join-Path $PluginSrc $rel
    if (-not (Test-Path -LiteralPath $srcPath -PathType Leaf)) {
        Write-Error "Missing required plugin file: $srcPath"
        exit 1
    }
}

$HtmlRel = "assets\app.html"
$HtmlSrc = Join-Path $PluginSrc $HtmlRel
$HasHtml = Test-Path -LiteralPath $HtmlSrc -PathType Leaf

if (-not $SkipHtmlCheck) {
    if (-not $HasHtml) {
        Write-Error "Built MCP App HTML not found: $HtmlSrc. Please run 'npm run build' in '$RepoRoot\web' first (or pass -SkipHtmlCheck for backend-only staging)."
        exit 1
    }
    $htmlInfo = Get-Item -LiteralPath $HtmlSrc
    if ($htmlInfo.Length -le 0) {
        Write-Error "Built MCP App HTML is empty: $HtmlSrc"
        exit 1
    }
    if ($htmlInfo.Length -gt 10485760) {
        Write-Error "Built MCP App HTML exceeds 10 MiB limit: $($htmlInfo.Length) bytes"
        exit 1
    }
}

# Validate JSON configuration files parse cleanly
foreach ($jsonRel in @("plugin.json", "mcp_config.json", "hooks.json")) {
    $jsonPath = Join-Path $PluginSrc $jsonRel
    try {
        $raw = Get-Content -LiteralPath $jsonPath -Raw -Encoding UTF8
        $null = ConvertFrom-Json -InputObject $raw
    }
    catch {
        Write-Error "Invalid JSON in $jsonPath : $_"
        exit 1
    }
}

# Prepare clean target directory structure (strict whitelist copy; no node_modules / __pycache__)
if (-not (Test-Path -LiteralPath $TargetDir)) {
    New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
}
New-Item -ItemType Directory -Path (Join-Path $TargetDir "rules") -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $TargetDir "skills\file-delivery") -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $TargetDir "assets") -Force | Out-Null

# Remove stale __pycache__ in target if present from previous runs
$TargetPyCache = Join-Path $TargetDir "__pycache__"
if (Test-Path -LiteralPath $TargetPyCache) {
    Remove-Item -LiteralPath $TargetPyCache -Recurse -Force
}

$FilesToCopy = @($RequiredFiles)
if ($HasHtml) {
    $FilesToCopy += $HtmlRel
}

foreach ($rel in $FilesToCopy) {
    $srcPath = Join-Path $PluginSrc $rel
    $dstPath = Join-Path $TargetDir $rel
    Copy-Item -LiteralPath $srcPath -Destination $dstPath -Force
}

Write-Host "[file-delivery] Installed $($FilesToCopy.Count) runtime files to: $TargetDir"
foreach ($rel in $FilesToCopy) {
    Write-Host "  - $rel"
}
if (-not $HasHtml) {
    Write-Warning "assets\app.html was not copied (-SkipHtmlCheck). Build frontend before enabling in Antigravity."
}
