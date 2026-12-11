param(
    [string]$BlenderPath = 'C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe'
)
$ErrorActionPreference = 'Stop'

# Windows PowerShell 5.1 turns native stderr lines into terminating errors under 'Stop',
# so Blender runs with 'Continue' locally and every record is logged as plain text.
function Invoke-BlenderTest([string]$Script, [string]$LogPath) {
    $ErrorActionPreference = 'Continue'
    $output = & $BlenderPath --background --factory-startup --python-exit-code 1 --python $Script 2>&1 |
        ForEach-Object { "$_" }
    $exitCode = $LASTEXITCODE
    Set-Content -LiteralPath $LogPath -Value $output -Encoding UTF8
    return $exitCode
}

if (-not (Test-Path -LiteralPath $BlenderPath)) { throw "Blender not found: $BlenderPath" }
$dependencyRoot = Join-Path $PSScriptRoot 'reference\pynifly-29.1.0'
if (-not (Test-Path -LiteralPath (Join-Path $dependencyRoot 'io_scene_nifly\__init__.py'))) {
    New-Item -ItemType Directory -Force -Path (Join-Path $PSScriptRoot 'reference') | Out-Null
    $zipPath = Join-Path $PSScriptRoot 'reference\io_scene_nifly-29.1.0.zip'
    Invoke-WebRequest 'https://github.com/BadDogSkyrim/PyNifly/releases/download/V29.1.0/io_scene_nifly.zip' -OutFile $zipPath
    Expand-Archive -LiteralPath $zipPath -DestinationPath $dependencyRoot
}
$testScript = Join-Path $PSScriptRoot 'tests\blender_smoke.py'
$logPath = Join-Path $PSScriptRoot 'test-blender.log'
$testExitCode = Invoke-BlenderTest $testScript $logPath
Get-Content -LiteralPath $logPath -Tail 5
if ($testExitCode -ne 0) { throw "Blender tests failed; see $logPath" }
