param(
    [string]$TargetDir = (Join-Path $env:USERPROFILE ".gemini\config\plugins\file-delivery"),
    [switch]$PurgeData,
    [string]$DataDir = (Join-Path $env:USERPROFILE ".gemini\plugin-data\file-delivery")
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $TargetDir -PathType Container)) {
    Write-Host "[file-delivery] Plugin directory does not exist (already uninstalled): $TargetDir"
}
else {
    $ManifestPath = Join-Path $TargetDir "plugin.json"
    if (-not (Test-Path -LiteralPath $ManifestPath -PathType Leaf)) {
        Write-Error "Refusing to remove '$TargetDir' because plugin.json was not found inside it."
        exit 1
    }

    Remove-Item -LiteralPath $TargetDir -Recurse -Force
    Write-Host "[file-delivery] Removed plugin directory: $TargetDir"
}

if ($PurgeData) {
    if ($DataDir -and (Test-Path -LiteralPath $DataDir -PathType Container)) {
        Remove-Item -LiteralPath $DataDir -Recurse -Force
        Write-Host "[file-delivery] Purged persistent ledger data directory: $DataDir"
    }
    else {
        Write-Host "[file-delivery] No persistent data directory found at: $DataDir"
    }
}
else {
    Write-Host "[file-delivery] Persistent ledger data preserved (pass -PurgeData to also delete '$DataDir')."
}
