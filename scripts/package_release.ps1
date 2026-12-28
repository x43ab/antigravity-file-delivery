param(
    [string]$OutDir = ""
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$PluginSrc = Join-Path $RepoRoot "plugin"
$ManifestPath = Join-Path $PluginSrc "plugin.json"

if (-not (Test-Path -LiteralPath $ManifestPath -PathType Leaf)) {
    Write-Error "plugin.json not found: $ManifestPath"
    exit 1
}

$Manifest = ConvertFrom-Json -InputObject (Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8)
$Version = if ($Manifest.version) { [string]$Manifest.version } else { "0.1.0" }

if (-not $OutDir) {
    $OutDir = Join-Path $RepoRoot "dist"
}
if (-not (Test-Path -LiteralPath $OutDir)) {
    New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
}

$BundleName = "file-delivery-v$Version-windows"
$StageRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("antigravity-file-delivery-pkg-" + [System.Guid]::NewGuid().ToString("N"))
$StageDir = Join-Path $StageRoot $BundleName
$ZipPath = Join-Path $OutDir ($BundleName + ".zip")
$ShaPath = $ZipPath + ".sha256"

try {
    New-Item -ItemType Directory -Path $StageDir -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $StageDir "scripts") -Force | Out-Null

    # Stage exact runtime plugin files via install_plugin.ps1
    $InstallScript = Join-Path $RepoRoot "scripts\install_plugin.ps1"
    & $InstallScript -TargetDir (Join-Path $StageDir "plugin") | Out-Null

    # Stage helper scripts and top-level docs
    Copy-Item -LiteralPath (Join-Path $RepoRoot "scripts\install_plugin.ps1") -Destination (Join-Path $StageDir "scripts\install_plugin.ps1") -Force
    Copy-Item -LiteralPath (Join-Path $RepoRoot "scripts\uninstall_plugin.ps1") -Destination (Join-Path $StageDir "scripts\uninstall_plugin.ps1") -Force

    foreach ($doc in @("README.md", "README.zh-CN.md", "LICENSE", "CHANGELOG.md")) {
        $docSrc = Join-Path $RepoRoot $doc
        if (Test-Path -LiteralPath $docSrc -PathType Leaf) {
            Copy-Item -LiteralPath $docSrc -Destination (Join-Path $StageDir $doc) -Force
        }
    }

    if (Test-Path -LiteralPath $ZipPath) {
        Remove-Item -LiteralPath $ZipPath -Force
    }
    Compress-Archive -Path $StageDir -DestinationPath $ZipPath -CompressionLevel Optimal

    $Hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $ZipPath).Hash.ToLowerInvariant()
    $ShaLine = "$Hash  $BundleName.zip`n"
    [System.IO.File]::WriteAllText($ShaPath, $ShaLine, (New-Object System.Text.UTF8Encoding($false)))

    Write-Host "[file-delivery] Packaged release archive: $ZipPath"
    Write-Host "[file-delivery] SHA-256: $Hash"
}
finally {
    if (Test-Path -LiteralPath $StageRoot) {
        Remove-Item -LiteralPath $StageRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
