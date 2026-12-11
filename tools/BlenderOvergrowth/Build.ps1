param()
$ErrorActionPreference = 'Stop'
$buildRoot = $PSScriptRoot
$stageRoot = Join-Path $buildRoot ('dist\stage-' + [guid]::NewGuid().ToString('N'))
try {
    $addonStage = Join-Path $stageRoot 'verdant_wrap'
    New-Item -ItemType Directory -Force -Path $addonStage | Out-Null
    Copy-Item -Path (Join-Path $buildRoot 'verdant_wrap\*.py') -Destination $addonStage
    Copy-Item -LiteralPath (Join-Path $buildRoot 'README.md') -Destination $addonStage
    $zipPath = Join-Path $buildRoot 'dist\verdant_wrap-1.3.0.zip'
    Compress-Archive -LiteralPath $addonStage -DestinationPath $zipPath -Force
} finally {
    if (Test-Path -LiteralPath $stageRoot) { Remove-Item -LiteralPath $stageRoot -Recurse -Force }
}
Get-FileHash -LiteralPath $zipPath -Algorithm SHA256 | Format-List Path,Hash
