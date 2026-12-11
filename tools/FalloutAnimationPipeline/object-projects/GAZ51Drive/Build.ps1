param(
    [string]$Blender = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Blender\blender.exe"
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$game = (Resolve-Path "$root\..\..\..\..").Path
& $Blender -b --factory-startup --python-exit-code 1 --python "$root\build_mesh.py" -- --qa-course
if ($LASTEXITCODE) { throw 'Vehicle mesh export failed' }
& $Blender -b --factory-startup --python-exit-code 1 --python "$root\author_driver.py"
if ($LASTEXITCODE) { throw 'Driver pose authoring failed' }
python "$root\pack_driver.py"
if ($LASTEXITCODE) { throw 'Driver animation compilation failed' }
& $Blender -b --factory-startup --python-exit-code 1 --python "$root\verify_driver.py"
if ($LASTEXITCODE) { throw 'Driver clip or steering contacts failed verification' }
python "$root\build_plugin.py"
if ($LASTEXITCODE) { throw 'Vehicle plugin build failed' }
$base = "$game\Data\Scripts\Source\Base"
$source = "$root\Data\Scripts\Source\User"
Push-Location $source
try {
    foreach ($file in 'UPTGAZ51Entry.psc','UPTGAZ51Board.psc','UPTGAZ51Seat.psc') {
        & "$game\Papyrus Compiler\PapyrusCompiler.exe" $file "-f=$base\Institute_Papyrus_Flags.flg" "-i=$source;$base" "-o=$root\Data\Scripts"
        if ($LASTEXITCODE) { throw "Papyrus compilation failed for $file" }
    }
} finally { Pop-Location }
& "$root\build.cmd"
if ($LASTEXITCODE) { throw 'F4SE controller build failed' }
