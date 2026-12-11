param([string]$Action = 'start', [string]$Keys = '', [string]$Shot = 'shot.png')
# start: launch the game and wait for data ready. keys: focus it and tap scan codes (comma list, hex). shot: screenshot of the game window.
$s = $PSScriptRoot
$g = 'D:\SteamLibrary\steamapps\common\Fallout 4'
. "$s\load_run_types.ps1"
$spid = 'C:\Users\taavi\Documents\My Games\Fallout4\F4SE\po3_SpellPerkItemDistributorF4.log'
if ($Action -eq 'start') {
    if (Get-Process Fallout4 -ErrorAction SilentlyContinue) { throw 'game already running' }
    $launch = Get-Date
    Start-Process "$g\f4se_loader.exe" -WorkingDirectory $g
    $deadline = (Get-Date).AddSeconds(150)
    while ((Get-Date) -lt $deadline) {
        if ((Test-Path $spid) -and (Get-Item $spid).LastWriteTime -gt $launch -and (Select-String -Path $spid -Pattern 'MAIN MENU DISTRIBUTION' -Quiet)) { break }
        Start-Sleep -Milliseconds 500
    }
    "data ready after {0:N1} s" -f ((Get-Date) - $launch).TotalSeconds
    return
}
$p = Get-Process Fallout4 -ErrorAction SilentlyContinue
if (-not $p) { throw 'game not running' }
if ($Action -eq 'keys') {
    [Keys]::Focus($p.MainWindowHandle); Start-Sleep -Milliseconds 400
    if ([Keys]::GetForegroundWindow() -ne $p.MainWindowHandle) { throw 'game window not in front; no keys sent' }
    foreach ($k in $Keys.Split(',')) { [Keys]::Tap([Convert]::ToUInt16($k, 16)); Start-Sleep -Milliseconds 400 }
    "sent $Keys"
}
if ($Action -eq 'shot' -or $Action -eq 'keys') {
    Start-Sleep -Milliseconds 800
    $r = New-Object Keys+RECT
    [void][Keys]::GetWindowRect($p.MainWindowHandle, [ref]$r)
    $w = $r.Right - $r.Left; $h = $r.Bottom - $r.Top
    Add-Type -AssemblyName System.Drawing
    $bmp = New-Object System.Drawing.Bitmap $w, $h
    $gr = [System.Drawing.Graphics]::FromImage($bmp)
    $gr.CopyFromScreen($r.Left, $r.Top, 0, 0, $bmp.Size)
    $small = New-Object System.Drawing.Bitmap $bmp, ([int]($w / 2)), ([int]($h / 2))
    $small.Save("$s\$Shot", [System.Drawing.Imaging.ImageFormat]::Png)
    "window $w x $h at $($r.Left),$($r.Top); saved $Shot"
}
