param([switch]$SkipTests)
# Test, build and install CERemake.dll into the game. Throws (installs nothing) if any test fails.
$ErrorActionPreference = 'Continue'  # native tools write progress to stderr
. "$PSScriptRoot\ce_env.ps1"
Push-Location C:\Users\taavi\source\ceremake-menu-fix
try {
    if (-not $SkipTests) {
        $out = cargo test -p ce_runtime --release 2>&1 | Out-String
        $result = ($out -split "`n") | Select-String -Pattern 'test result:|panicked|^error|^warning' | ForEach-Object Line
        $result
        if ($out -cnotmatch 'test result: ok\.' -or $out -cmatch '(?m)^test .* FAILED|test result: FAILED|^error') { throw "tests failed" }
    }
    $build = cargo build --release -p ce_runtime 2>&1 | Out-String
    ($build -split "`n") | Select-String -Pattern '^error|^warning|Finished' | ForEach-Object Line
    if ($build -match '(?m)^error') { throw "cargo build failed" }
    Push-Location plugin
    $x = xmake build -y 2>&1 | Out-String
    Pop-Location
    if ($x -notmatch 'build ok') { $x; throw "xmake build failed" }
    if (Get-Process Fallout4 -ErrorAction SilentlyContinue) { throw "game running" }
    $dst = "D:\SteamLibrary\steamapps\common\Fallout 4\Data\F4SE\Plugins"
    Copy-Item plugin\build\windows\x64\releasedbg\CERemake.dll "$dst\CERemake.dll" -Force
    Copy-Item plugin\build\windows\x64\releasedbg\CERemake.pdb "$dst\CERemake.pdb" -Force
    "installed"
} finally { Pop-Location }
