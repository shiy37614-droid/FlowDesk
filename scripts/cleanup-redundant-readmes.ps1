$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$removed = @()

# Keep only the canonical project README in the repository root.
Get-ChildItem -LiteralPath $projectRoot -File -Force |
    Where-Object {
        $_.Name -like "README*" -and $_.Name -ne "README.md"
    } |
    ForEach-Object {
        $removed += $_.FullName
        Remove-Item -LiteralPath $_.FullName -Force
    }

# Remove obsolete starter / generated documentation files.
$legacyPaths = @(
    "frontend/README.md",
    "backend/alembic/README"
)

foreach ($relativePath in $legacyPaths) {
    $target = Join-Path $projectRoot $relativePath
    if (Test-Path -LiteralPath $target -PathType Leaf) {
        $removed += $target
        Remove-Item -LiteralPath $target -Force
    }
}

Write-Host ""
Write-Host "FlowDesk README cleanup completed." -ForegroundColor Green
Write-Host "Kept: README.md"
Write-Host ("Removed {0} obsolete project README file(s)." -f $removed.Count)

if ($removed.Count -gt 0) {
    $removed | ForEach-Object { Write-Host (" - " + $_) }
}

Write-Host ""
Write-Host "Third-party README files inside node_modules are intentionally untouched."
