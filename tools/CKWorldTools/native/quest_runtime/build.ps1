$ErrorActionPreference='Stop'
$vswhere='C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe'
$installation=& $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $installation) { throw 'Visual Studio C++ Build Tools are required.' }
$cmake=Join-Path $installation 'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe'
& $cmake -S $PSScriptRoot -B (Join-Path $PSScriptRoot 'build') -A x64
if ($LASTEXITCODE -ne 0) { throw 'Runtime bridge CMake configuration failed.' }
& $cmake --build (Join-Path $PSScriptRoot 'build') --config Release --target CKWTQuestRuntime CKWTQuestRuntimeTransportTest --parallel 4
if ($LASTEXITCODE -ne 0) { throw 'Runtime bridge build failed.' }
