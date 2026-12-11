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
$tests = @(
    @{ Script = 'blender_test.py'; Log = 'test-blender.log'; Tail = 4; Failure = 'Tests failed' },
    @{ Script = 'material_test.py'; Log = 'test-materials.log'; Tail = 3; Failure = 'Material tests failed' },
    @{ Script = 'woody_test.py'; Log = 'test-woody.log'; Tail = 3; Failure = 'Root/branch tests failed' },
    @{ Script = 'game_test.py'; Log = 'test-game.log'; Tail = 3; Failure = 'Fallout 4 output tests failed' }
)
foreach ($test in $tests) {
    $logPath = Join-Path $PSScriptRoot $test.Log
    $exitCode = Invoke-BlenderTest (Join-Path $PSScriptRoot ('tests\' + $test.Script)) $logPath
    Get-Content -LiteralPath $logPath -Tail $test.Tail
    if ($exitCode -ne 0) { throw "$($test.Failure); see $logPath" }
}
