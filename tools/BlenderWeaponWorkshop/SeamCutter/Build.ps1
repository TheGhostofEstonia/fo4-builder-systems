param(
    [string]$Blender = 'C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe',
    [switch]$Install
)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    foreach ($script in 'art.py','mining_art.py','smelter_art.py','jacket_art.py','package.py') {
        & $Blender -b --python-exit-code 1 --python (Join-Path $PWD $script)
        if ($LASTEXITCODE) { throw "Blender failed on $script" }
    }
    $game = (Resolve-Path '../../..').Path
    $source = Join-Path $game 'Data/Scripts/Source'
    $compiled = Join-Path $PWD 'build/Data/Scripts'
    [IO.Directory]::CreateDirectory($compiled) | Out-Null
    $fxRuntime = Join-Path $game 'Tools/BlenderEffectWorkshop/Runtime'
    Copy-Item "$fxRuntime/UPTFXTimedCue.pex" $compiled
    foreach ($script in 'M7Optics.psc','M7ThermalController.psc','M7OreChunk.psc','M7SmelterCue.psc') {
        & "$game/Papyrus Compiler/PapyrusCompiler.exe" $script "-i=$PWD;$fxRuntime;$source;$source/Base;$source/User" "-f=$source/Base/Institute_Papyrus_Flags.flg" "-o=$compiled"
        if ($LASTEXITCODE) { throw "Papyrus failed on $script" }
    }
    [IO.Directory]::CreateDirectory((Join-Path $PWD 'build/Data/F4SE/Plugins')) | Out-Null
    & ./build.cmd
    if ($LASTEXITCODE) { throw 'F4SE controller build failed' }
    if ($Install) {
        if (Get-Process Fallout4 -ErrorAction SilentlyContinue) { throw 'Close Fallout 4 before replacing its loaded controller.' }
        python install.py
        if ($LASTEXITCODE) { throw 'Installation failed' }
    }
} finally {
    Pop-Location
}

