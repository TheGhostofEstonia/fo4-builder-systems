param([switch]$HelperOnly)
$ErrorActionPreference='Stop'
$vswhere='C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe'
$installation=& $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
$dev=Join-Path $installation 'VC\Auxiliary\Build\vcvars64.bat'
$build=Join-Path $PSScriptRoot 'build'
Push-Location $build
try {
  $command='"'+$dev+'" >nul'
  if(-not $HelperOnly){$command+=' && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /MT /DUNICODE /D_UNICODE /LD "'+(Join-Path $PSScriptRoot 'uia_clients.cpp')+'" /link /OUT:uia_clients.dll ole32.lib oleaut32.lib'}
  $command+=' && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /MT /DUNICODE /D_UNICODE "'+(Join-Path $PSScriptRoot 'snapshot_clients.cpp')+'" /Fe:snapshot_clients.exe /link user32.lib'
  & cmd.exe /d /c $command
  if($LASTEXITCODE -ne 0){throw 'Client snapshot build failed'}
} finally {Pop-Location}
