$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$vswhere='C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe'
$installation=& $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $installation) { throw 'A Visual Studio C++ toolchain is required.' }
$dev=Join-Path $installation 'VC\Auxiliary\Build\vcvars64.bat'
$build=Join-Path $root 'build'
New-Item -ItemType Directory -Path $build -Force | Out-Null
$response=Join-Path $build 'compile.rsp'
$source=Join-Path $root 'ckworldtools.cpp'
$dll=Join-Path $build 'CKWorldTools.dll'
$minhookFiles=@('src\buffer.c','src\hook.c','src\trampoline.c','src\hde\hde64.c') | ForEach-Object { '"'+(Join-Path (Join-Path $root 'vendor\minhook') $_)+'"' }
$minhookSources=$minhookFiles -join ' '
$compile=@('/nologo','/LD','/std:c++20','/utf-8','/EHsc','/W4','/O2','/MT','/DUNICODE','/D_UNICODE','/D_WIN32_WINNT=0x0601',('"'+$source+'"'))
$compile+=$minhookFiles
$link='/link /OUT:"'+$dll+'" user32.lib comctl32.lib shell32.lib bcrypt.lib gdi32.lib /MANIFEST:EMBED /MANIFESTDEPENDENCY:"type=''win32'' name=''Microsoft.Windows.Common-Controls'' version=''6.0.0.0'' processorArchitecture=''*'' publicKeyToken=''6595b64144ccf1df'' language=''*''"'
($compile -join ' ')+ ' ' +$link | Set-Content -LiteralPath $response -Encoding ascii
$command='"'+$dev+'" >nul && cl.exe @"'+$response+'"'
Push-Location $build
try { & cmd.exe /d /c $command; if ($LASTEXITCODE -ne 0) { throw "Native build failed ($LASTEXITCODE)." } }
finally { Pop-Location }
$author=Join-Path $root 'quest_author.cpp'
$authorExe=Join-Path $build 'QuestAuthor.exe'
$authorCommand='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /utf-8 /EHsc /W4 /WX /O2 /MT "'+$author+'" /Fe:"'+$authorExe+'"'
Push-Location $build
try { & cmd.exe /d /c $authorCommand; if ($LASTEXITCODE -ne 0) { throw 'QuestAuthor build failed.' } }
finally { Pop-Location }
$archiveGuardTest=Join-Path $root 'test_archive_guard.cpp'
$archiveGuardExe=Join-Path $build 'test_archive_guard.exe'
$archiveGuardCommand='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /MT /DUNICODE /D_UNICODE "'+$archiveGuardTest+'" /Fe:"'+$archiveGuardExe+'" /link bcrypt.lib'
Push-Location $build
try {
    & cmd.exe /d /c $archiveGuardCommand
    if($LASTEXITCODE -ne 0){throw 'Archive guard test build failed.'}
    & $archiveGuardExe
    if($LASTEXITCODE -ne 0){throw 'Archive guard test failed.'}
} finally {Pop-Location}
$archiveHookTest=Join-Path $root 'test_archive_hook.cpp'
$archiveHookExe=Join-Path $build 'test_archive_hook.exe'
$archiveHookCommand='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /MT /DUNICODE /D_UNICODE "'+$archiveHookTest+'" '+$minhookSources+' /Fe:"'+$archiveHookExe+'" /link user32.lib comctl32.lib bcrypt.lib'
Push-Location $build
try {
    & cmd.exe /d /c $archiveHookCommand
    if($LASTEXITCODE -ne 0){throw 'Archive hook test build failed.'}
    & $archiveHookExe
    if($LASTEXITCODE -ne 0){throw 'Archive hook test failed.'}
} finally {Pop-Location}
$lightingTest=Join-Path $root 'test_lighting.cpp'
$lightingTestExe=Join-Path $build 'test_lighting.exe'
$lightingCommand='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /MT /DUNICODE /D_UNICODE "'+$lightingTest+'" /Fe:"'+$lightingTestExe+'" /link user32.lib comctl32.lib'
Push-Location $build
try {
    & cmd.exe /d /c $lightingCommand
    if($LASTEXITCODE -ne 0){throw 'Lighting control test build failed.'}
    & $lightingTestExe
    if($LASTEXITCODE -ne 0){throw 'Lighting control test failed.'}
} finally {Pop-Location}
$launcherTest=Join-Path $root 'test_launcher.cpp'
$transportTest=Join-Path $root 'test_transport.cpp'
$transportTestExe=Join-Path $build 'test_transport.exe'
$transportCommand='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /MT /DUNICODE /D_UNICODE "'+$transportTest+'" /Fe:"'+$transportTestExe+'" /link user32.lib comctl32.lib bcrypt.lib'
Push-Location $build
try {
    & cmd.exe /d /c $transportCommand
    if($LASTEXITCODE -ne 0){throw 'Lighting transport test build failed.'}
    & $transportTestExe
    if($LASTEXITCODE -ne 0){throw 'Lighting transport test failed.'}
} finally {Pop-Location}
$historyTest=Join-Path $root 'test_light_history.cpp'
$historyTestExe=Join-Path $build 'test_light_history.exe'
$historyCommand='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /MT /DUNICODE /D_UNICODE "'+$historyTest+'" /Fe:"'+$historyTestExe+'" /link user32.lib comctl32.lib bcrypt.lib'
Push-Location $build
try {
    & cmd.exe /d /c $historyCommand
    if($LASTEXITCODE -ne 0){throw 'Lighting history test build failed.'}
    & $historyTestExe
    if($LASTEXITCODE -ne 0){throw 'Lighting history test failed.'}
} finally {Pop-Location}
$launcherTestExe=Join-Path $build 'test_launcher.exe'
$launcherTestCommand='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /MT /DUNICODE /D_UNICODE "'+$launcherTest+'" /Fe:"'+$launcherTestExe+'" /link user32.lib'
Push-Location $build
try {
    & cmd.exe /d /c $launcherTestCommand
    if($LASTEXITCODE -ne 0){throw 'Launcher test build failed.'}
    & $launcherTestExe
    if($LASTEXITCODE -ne 0){throw 'Launcher workspace test failed.'}
} finally {Pop-Location}
$test=Join-Path $root 'test_scale.cpp'
$testExe=Join-Path $build 'test_scale.exe'
$testCommand='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /EHsc /W4 /MT "'+$test+'" /Fe:"'+$testExe+'"'
Push-Location $build
try {
    & cmd.exe /d /c $testCommand
    if ($LASTEXITCODE -ne 0) { throw 'Scale test build failed.' }
    & $testExe
    if ($LASTEXITCODE -ne 0) { throw 'Scale guard test failed.' }
} finally { Pop-Location }
Get-FileHash -LiteralPath $dll
foreach($questTest in @('quest_cards','quest_bindings','quest_workbench','quest_graph','quest_graph_reconcile','quest_graph_preflight','quest_graph_walkthrough','quest_graph_walkthrough_ui','quest_graph_changes','quest_graph_changes_ui','quest_graph_editing','quest_graph_editing_ui','quest_graph_coverage','quest_graph_coverage_ui','quest_graph_buildout','quest_graph_sequence','quest_graph_blocks','quest_graph_ui')) {
    $questSource=Join-Path $root ('test_'+$questTest+'.cpp')
    $questExe=Join-Path $build ('test_'+$questTest+'.exe')
    $questCommand='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /utf-8 /EHsc /W4 /WX /O2 /MT /DUNICODE /D_UNICODE "'+$questSource+'" /Fe:"'+$questExe+'" /link user32.lib comctl32.lib gdi32.lib'
    Push-Location $build
    try {
        & cmd.exe /d /c $questCommand
        if($LASTEXITCODE -ne 0){throw ('Quest authoring check build failed: '+$questTest)}
        & $questExe
        if($LASTEXITCODE -ne 0){throw ('Quest authoring check failed: '+$questTest)}
    } finally {Pop-Location}
}
$bridgeTest=Join-Path $root 'test_bridge.cpp'
$bridgeTestExe=Join-Path $build 'test_bridge.exe'
$bridgeTestCommand='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /MT /DUNICODE /D_UNICODE "'+$bridgeTest+'" '+$minhookSources+' /Fe:"'+$bridgeTestExe+'" /link user32.lib comctl32.lib shell32.lib bcrypt.lib gdi32.lib /MANIFEST:EMBED /MANIFESTDEPENDENCY:"type=''win32'' name=''Microsoft.Windows.Common-Controls'' version=''6.0.0.0'' processorArchitecture=''*'' publicKeyToken=''6595b64144ccf1df'' language=''*''"'
Push-Location $build
try {
    & cmd.exe /d /c $bridgeTestCommand
    if($LASTEXITCODE -ne 0){throw 'Bridge test build failed.'}
    & $bridgeTestExe
    if($LASTEXITCODE -ne 0){throw 'Bridge integration test failed.'}
} finally {Pop-Location}
$launcher=Join-Path $root 'launcher.cpp'
$launcherExe=Join-Path $build 'CKWorldTools.exe'
$launcherCommand='"'+$dev+'" >nul && cl.exe /nologo /std:c++20 /EHsc /W4 /O2 /MT /DUNICODE /D_UNICODE "'+$launcher+'" /Fe:"'+$launcherExe+'" /link /SUBSYSTEM:WINDOWS user32.lib'
Push-Location $build
try { & cmd.exe /d /c $launcherCommand; if ($LASTEXITCODE -ne 0) { throw 'Launcher build failed.' } }
finally { Pop-Location }
& python (Join-Path $root '..\tests\test_quest_author.py') $authorExe
if ($LASTEXITCODE -ne 0) { throw 'QuestAuthor end-to-end checks failed.' }
