param([string]$Blender = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Blender\blender.exe")
$ErrorActionPreference = 'Stop'
& $Blender -b --python-exit-code 1 --python "$PSScriptRoot\install_addon.py"
if ($LASTEXITCODE) { throw 'Blender add-on installation failed' }
