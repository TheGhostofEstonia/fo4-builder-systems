param([string]$Label, [string]$ParallelReads)
# One profiled launch to "data ready" at the main menu with CERemake parallel_reads set to $ParallelReads, then close the game.
$ErrorActionPreference = 'Stop'
$s = $PSScriptRoot
$g = 'D:\SteamLibrary\steamapps\common\Fallout 4'
$ce = "$g\CERemake\ce.ini"
if (Get-Process Fallout4 -ErrorAction SilentlyContinue) { throw 'game already running' }
$text = [IO.File]::ReadAllText($ce)
$new = [regex]::Replace($text, '(?m)^parallel_reads=\d+', "parallel_reads=$ParallelReads")
[IO.File]::WriteAllText($ce, $new, (New-Object Text.UTF8Encoding $false))
$out = "$s\prof_$Label"
if (Test-Path $out) { Remove-Item $out -Recurse -Force }
& 'C:\Python314\python.exe' -I "$s\stacksampler.py" --out $out --name Fallout4.exe --launch "$g\f4se_loader.exe" --seconds 200 `
    --stop-file 'C:\Users\taavi\Documents\My Games\Fallout4\F4SE\po3_SpellPerkItemDistributorF4.log' --stop-text 'MAIN MENU DISTRIBUTION' --threads 3
Start-Sleep -Seconds 2
$p = Get-Process Fallout4 -ErrorAction SilentlyContinue
if ($p) {
    [void]$p.CloseMainWindow()
    $d = (Get-Date).AddSeconds(15)
    while ((Get-Process Fallout4 -ErrorAction SilentlyContinue) -and (Get-Date) -lt $d) { Start-Sleep -Milliseconds 500 }
    if (Get-Process Fallout4 -ErrorAction SilentlyContinue) { Stop-Process -Name Fallout4 -Force }
}
Start-Sleep -Seconds 3
$l = 'C:\Users\taavi\Documents\My Games\Fallout4\F4SE'
$menu = (Select-String -Path "$l\F4SEMenuFramework.log" -Pattern 'MainMenu.swf' | Select-Object -First 1).Line
$ready = (Select-String -Path "$l\po3_SpellPerkItemDistributorF4.log" -Pattern 'MAIN MENU DISTRIBUTION' | Select-Object -First 1).Line
$start = (Select-String -Path "$l\F4SEMenuFramework.log" -Pattern 'log initialized' | Select-Object -First 1).Line
$loads = (Get-Content "$g\CERemake\loads.txt" -Tail 1)
"$Label parallel_reads=$ParallelReads"
"  f4se start : $start"
"  main menu  : $menu"
"  data ready : $ready"
"  CERemake   : $loads"
