param()
$ErrorActionPreference = 'Stop'
$packageRoot = $PSScriptRoot
$stagePath = Join-Path $packageRoot ('dist\stage-' + [guid]::NewGuid().ToString('N'))
try {
    $addonStage = Join-Path $stagePath 'fo4_auto_collision'
    New-Item -ItemType Directory -Force -Path $addonStage | Out-Null
    foreach ($moduleName in @('__init__.py', 'lod.py', 'reduce.py', 'post_export.py')) {
        Copy-Item -LiteralPath (Join-Path $packageRoot ('fo4_auto_collision\' + $moduleName)) -Destination $addonStage
    }
    Copy-Item -LiteralPath (Join-Path $packageRoot 'README.md') -Destination $addonStage
    Copy-Item -LiteralPath (Join-Path $packageRoot 'fo4_auto_collision\native_build_owner.json') -Destination $addonStage
    Copy-Item -LiteralPath (Join-Path $packageRoot 'dependency-fixes') -Destination $addonStage -Recurse
    $archivePath = Join-Path $packageRoot 'dist\fo4_auto_collision-1.2.0.zip'
    Compress-Archive -LiteralPath $addonStage -DestinationPath $archivePath -Force
} finally {
    if (Test-Path -LiteralPath $stagePath) {
        $resolvedStage = [IO.Path]::GetFullPath($stagePath)
        $resolvedDist = [IO.Path]::GetFullPath((Join-Path $packageRoot 'dist')) + [IO.Path]::DirectorySeparatorChar
        if (-not $resolvedStage.StartsWith($resolvedDist, [StringComparison]::OrdinalIgnoreCase)) { throw 'Unsafe package stage cleanup' }
        Remove-Item -LiteralPath $resolvedStage -Recurse -Force
    }
}
Get-FileHash -LiteralPath $archivePath -Algorithm SHA256 | Format-List Path,Hash
