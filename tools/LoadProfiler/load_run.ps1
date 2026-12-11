param([string]$Label, [int]$Count = 1)
# Profiled launch: wait for data ready at the main menu, press Enter on "Continue" (loads the newest save),
# wait for CERemake to log the load screen, then close the game without saving.
$ErrorActionPreference = 'Continue'
$s = $PSScriptRoot
$g = 'D:\SteamLibrary\steamapps\common\Fallout 4'
$log = "$g\CERemake\loads.txt"
$spid = 'C:\Users\taavi\Documents\My Games\Fallout4\F4SE\po3_SpellPerkItemDistributorF4.log'
if (Get-Process Fallout4 -ErrorAction SilentlyContinue) { throw 'game already running' }
Add-Type -ErrorAction SilentlyContinue @'
using System;
using System.Runtime.InteropServices;
public static class Keys {
  [StructLayout(LayoutKind.Sequential)] struct KEYBDINPUT { public ushort vk; public ushort scan; public uint flags; public uint time; public IntPtr extra; }
  [StructLayout(LayoutKind.Explicit, Size = 40)] struct INPUT { [FieldOffset(0)] public uint type; [FieldOffset(8)] public KEYBDINPUT ki; }
  [DllImport("user32.dll")] static extern uint SendInput(uint n, INPUT[] inputs, int size);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr w);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
  public static void Focus(IntPtr w) { keybd_event(0x12, 0x38, 0, UIntPtr.Zero); SetForegroundWindow(w); keybd_event(0x12, 0x38, 2, UIntPtr.Zero); }
  public static void Tap(ushort scan) {
    var down = new INPUT { type = 1 }; down.ki.scan = scan; down.ki.flags = 8;
    var up = new INPUT { type = 1 }; up.ki.scan = scan; up.ki.flags = 8 | 2;
    SendInput(1, new[] { down }, 40); System.Threading.Thread.Sleep(80); SendInput(1, new[] { up }, 40);
  }
}
'@
$before = (Get-Content $log).Count
$marker = "$s\load_done_$Label.txt"
Remove-Item $marker -ErrorAction SilentlyContinue
$out = "$s\prof_$Label"
if (Test-Path $out) { Remove-Item $out -Recurse -Force }
$launch = Get-Date
$sampler = Start-Process 'C:\Python314\python.exe' -PassThru -WindowStyle Hidden -ArgumentList @('-I', "`"$s\stacksampler.py`"", '--out', "`"$out`"", '--name', 'Fallout4.exe',
    '--launch', "`"$g\f4se_loader.exe`"", '--seconds', '400', '--stop-file', "`"$marker`"", '--stop-text', 'DONE', '--threads', '3')
# Data ready: the distributor log is rewritten after launch and has its main-menu line.
$deadline = (Get-Date).AddSeconds(150)
while ((Get-Date) -lt $deadline) {
    if ((Test-Path $spid) -and (Get-Item $spid).LastWriteTime -gt $launch -and (Select-String -Path $spid -Pattern 'MAIN MENU DISTRIBUTION' -Quiet)) { break }
    Start-Sleep -Milliseconds 500
}
$ready = Get-Date
Start-Sleep -Seconds 4
$p = Get-Process Fallout4 -ErrorAction SilentlyContinue
if (-not $p) { 'game not running'; Set-Content $marker 'DONE'; return }
# CERemake writes its startup line at data ready; count from after it.
$t = (Get-Date).AddSeconds(20)
while ((Get-Date) -lt $t -and (Get-Content $log).Count -le $before) { Start-Sleep -Milliseconds 500 }
$base = (Get-Content $log).Count
for ($n = 0; $n -lt $Count; $n++) {
    $want = $base + 1 + $n
    # Enter on Continue; retry a few times in case the menu was still animating in.
    for ($try = 0; $try -lt 4 -and (Get-Content $log).Count -lt $want; $try++) {
        [Keys]::Focus($p.MainWindowHandle); Start-Sleep -Milliseconds 300
        # Only ever press a key into the game window.
        if ([Keys]::GetForegroundWindow() -ne $p.MainWindowHandle) { "  game window is not in front (try $try); no key sent"; Start-Sleep -Seconds 2; continue }
        [Keys]::Tap(0x1C); "  Enter sent (try $try) at {0:HH:mm:ss}" -f (Get-Date)
        # CERemake logs the load screen when it closes.
        $t = (Get-Date).AddSeconds(90)
        while ((Get-Date) -lt $t -and (Get-Content $log).Count -lt $want -and (Get-Process Fallout4 -ErrorAction SilentlyContinue)) { Start-Sleep -Milliseconds 500 }
    }
}
$new = Get-Content $log | Select-Object -Skip $before
Set-Content $marker 'DONE'
$sampler.WaitForExit(30000) | Out-Null
Start-Sleep -Seconds 2
$p = Get-Process Fallout4 -ErrorAction SilentlyContinue
if ($p) {
    [void]$p.CloseMainWindow()
    $d = (Get-Date).AddSeconds(10)
    while ((Get-Process Fallout4 -ErrorAction SilentlyContinue) -and (Get-Date) -lt $d) { Start-Sleep -Milliseconds 500 }
    if (Get-Process Fallout4 -ErrorAction SilentlyContinue) { Stop-Process -Name Fallout4 -Force }
}
"$Label  data ready after {0:N1} s" -f ($ready - $launch).TotalSeconds
$new | ForEach-Object { "  " + $_.Substring(0, [Math]::Min(330, $_.Length)) }
