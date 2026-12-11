param([ValidatePattern('^[a-zA-Z0-9_-]+\.exe$')][string]$OutputName='perf_probe.exe')
$ErrorActionPreference='Stop'
$vswhere='C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe'
$installation=& $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
$dev=Join-Path $installation 'VC\Auxiliary\Build\vcvars64.bat'
$build=Join-Path $PSScriptRoot 'build'
$source=Join-Path $PSScriptRoot 'perf_probe.cpp'
$exe=Join-Path $build $OutputName
$command='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /MT /DUNICODE /D_UNICODE "'+$source+'" /Fe:"'+$exe+'" /link user32.lib psapi.lib dbghelp.lib'
Push-Location $build
try { & cmd.exe /d /c $command; if($LASTEXITCODE -ne 0){throw 'Probe build failed'} } finally {Pop-Location}
$test=Join-Path $PSScriptRoot 'test_probe.cpp'
$testCommand='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /MT /DUNICODE /D_UNICODE "'+$test+'" /Fe:"'+(Join-Path $build 'test_probe.exe')+'" /link user32.lib psapi.lib dbghelp.lib'
Push-Location $build
try {
    & cmd.exe /d /c $testCommand
    if($LASTEXITCODE -ne 0){throw 'Probe test build failed'}
    & (Join-Path $build 'test_probe.exe')
    if($LASTEXITCODE -ne 0){throw 'Probe snapshot test failed'}
} finally {Pop-Location}
