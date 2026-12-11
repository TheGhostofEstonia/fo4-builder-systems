param([int]$Rounds = 3, [string]$A = 'old', [string]$B = 'new', [string]$Prefix = 'AB')
# Alternates two CERemake builds (ab_dlls\<name>.dll) launch by launch and prints each phase's time.
$s = $PSScriptRoot
$dst = 'D:\SteamLibrary\steamapps\common\Fallout 4\Data\F4SE\Plugins\CERemake.dll'
function secs($line) {
    if ($line -match '(\d\d):(\d\d):(\d\d)[.:](\d\d\d)') { return [int]$matches[1] * 3600 + [int]$matches[2] * 60 + [int]$matches[3] + [int]$matches[4] / 1000 }
}
$rows = @()
for ($i = 1; $i -le $Rounds; $i++) {
    foreach ($build in @($A, $B)) {
        Copy-Item "$s\ab_dlls\$build.dll" $dst -Force
        $out = & "$s\ab_run.ps1" -Label "${Prefix}_${build}_$i" -ParallelReads 0 2>&1 | Out-String
        $start = secs (($out -split "`n") | Where-Object { $_ -cmatch '^  f4se start :' })
        $menu = secs (($out -split "`n") | Where-Object { $_ -cmatch '^  main menu  :' })
        $ready = secs (($out -split "`n") | Where-Object { $_ -cmatch '^  data ready :' })
        $row = [pscustomobject]@{ build = $build; round = $i; f4se_to_menu = [math]::Round($menu - $start, 2); menu_to_ready = [math]::Round($ready - $menu, 2) }
        $rows += $row
        $row | Format-Table -HideTableHeaders | Out-String -Width 120 | ForEach-Object { $_.Trim() }
    }
}
$rows | Group-Object build | ForEach-Object {
    $m = ($_.Group | Measure-Object menu_to_ready -Average -Minimum -Maximum)
    $f = ($_.Group | Measure-Object f4se_to_menu -Average)
    "{0}: menu->ready avg {1:N2} s (min {2:N2}, max {3:N2}), f4se->menu avg {4:N2} s" -f $_.Name, $m.Average, $m.Minimum, $m.Maximum, $f.Average
}
