param([string]$Label, [int]$PlaySeconds = 30, [int]$Threads = 8, [switch]$NoProfile, [switch]$Shots, [switch]$Trace, [switch]$CeProfile, [string[]]$Coc = @(),
      [int]$AfterCocSeconds = 0, [int]$GameplayProfileSeconds = 0, [switch]$CrashCatch, [string[]]$Console = @())
# -CrashCatch runs crashcatch.py (a debugger) instead of the sampler; reports land in crash_<Label>.
# -Console types each command into the console once the save has loaded, before the play time.
# Profiled play session: data ready -> Enter on "Continue" (loads the newest save) -> wait for the
# load screen to close -> stand still for $PlaySeconds -> kill the game (no exit save).
# Saves are protected: the loaded character's files are copied first, and afterwards any save file
# the session created is removed and any it deleted (autosave rotation) is put back.
$ErrorActionPreference = 'Continue'
$s = $PSScriptRoot
$g = 'D:\SteamLibrary\steamapps\common\Fallout 4'
$log = "$g\CERemake\loads.txt"
$saves = "$env:USERPROFILE\Documents\My Games\Fallout4\Saves"
$spid = "$env:USERPROFILE\Documents\My Games\Fallout4\F4SE\po3_SpellPerkItemDistributorF4.log"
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
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr w, out RECT r);
  // The console reads virtual keys (the scan-code-only Tap above does not open it).
  [DllImport("user32.dll")] static extern uint MapVirtualKey(uint code, uint type);
  public static void TapVk(byte vk) { byte sc = (byte)MapVirtualKey(vk, 0); keybd_event(vk, sc, 0, UIntPtr.Zero); System.Threading.Thread.Sleep(120); keybd_event(vk, sc, 2, UIntPtr.Zero); System.Threading.Thread.Sleep(60); }
  public static void TypeVk(string s) { foreach (char c in s.ToUpper()) TapVk((byte)(c == ' ' ? 0x20 : c)); }
  public static void Tap(ushort scan) {
    var down = new INPUT { type = 1 }; down.ki.scan = scan; down.ki.flags = 8;
    var up = new INPUT { type = 1 }; up.ki.scan = scan; up.ki.flags = 8 | 2;
    SendInput(1, new[] { down }, 40); System.Threading.Thread.Sleep(80); SendInput(1, new[] { up }, 40);
  }
}
'@

# --- protect saves ---
$newest = Get-ChildItem $saves -Filter *.fos | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$char = ($newest.Name -split '_')[1].Substring(0, 8)
$snapshot = @{}
Get-ChildItem $saves -File | ForEach-Object { $snapshot[$_.Name] = $_.LastWriteTime }
$bk = "$g\Backup\game-run-saves\$char"
New-Item -ItemType Directory -Force $bk | Out-Null
Get-ChildItem $saves -File -Filter "*_$char*" | Copy-Item -Destination $bk -Force
"loading $($newest.Name); $((Get-ChildItem $bk).Count) files of character $char backed up"

$before = (Get-Content $log).Count
# CloudShadows logs "Message received: type=2" when F4SE sends PreLoadGame: the load's real start.
$clouds = "$env:USERPROFILE\Documents\My Games\Fallout4\F4SE\FO4CloudShadows.log"
$ceini = "$g\CERemake\ce.ini"
if ($Trace) { (Get-Content $ceini) -replace '^trace_io=0$', 'trace_io=1' | Set-Content $ceini -Encoding ascii }
# CERemake's in-process profiler samples only during loads (profile_N_<label>.txt, folded stacks).
if ($CeProfile) { (Get-Content $ceini) -replace '^profile=0$', 'profile=1' | Set-Content $ceini -Encoding ascii }
# CERemake profiles this many seconds of gameplay after every loading screen (profile_N_gameplay.txt).
if ($GameplayProfileSeconds -gt 0) { (Get-Content $ceini) -replace '^profile_gameplay_seconds=0$', "profile_gameplay_seconds=$GameplayProfileSeconds" | Set-Content $ceini -Encoding ascii }
$marker = "$s\play_done_$Label.txt"
Remove-Item $marker -ErrorAction SilentlyContinue
$out = "$s\prof_$Label"
if (Test-Path $out) { Remove-Item $out -Recurse -Force }
$launch = Get-Date
if ($NoProfile) {
    $sampler = Start-Process "$g\f4se_loader.exe" -WorkingDirectory $g -PassThru
} elseif ($CrashCatch) {
    $sampler = Start-Process 'C:\Python314\python.exe' -PassThru -WindowStyle Hidden -ArgumentList @('-I', "`"$s\crashcatch.py`"", '--out', "`"$s\crash_$Label`"",
        '--launch', "`"$g\f4se_loader.exe`"", '--attach-file', "`"$spid`"", '--attach-text', '"MAIN MENU DISTRIBUTION"')
} else {
    $sampler = Start-Process 'C:\Python314\python.exe' -PassThru -WindowStyle Hidden -ArgumentList @('-I', "`"$s\stacksampler.py`"", '--out', "`"$out`"", '--name', 'Fallout4.exe',
        '--launch', "`"$g\f4se_loader.exe`"", '--seconds', '600', '--stop-file', "`"$marker`"", '--stop-text', 'DONE', '--threads', "$Threads")
}
try {
    $deadline = (Get-Date).AddSeconds(150)
    while ((Get-Date) -lt $deadline) {
        if ((Test-Path $spid) -and (Get-Item $spid).LastWriteTime -gt $launch -and (Select-String -Path $spid -Pattern 'MAIN MENU DISTRIBUTION' -Quiet)) { break }
        Start-Sleep -Milliseconds 500
    }
    $ready = Get-Date
    Start-Sleep -Seconds 4
    $p = Get-Process Fallout4 -ErrorAction SilentlyContinue
    if (-not $p) { throw 'game not running' }
    $t = (Get-Date).AddSeconds(20)
    while ((Get-Date) -lt $t -and (Get-Content $log).Count -le $before) { Start-Sleep -Milliseconds 500 }
    $want = (Get-Content $log).Count + 1
    $started = { (Test-Path $clouds) -and (Get-Item $clouds).LastWriteTime -gt $launch -and (Select-String -Path $clouds -Pattern 'Message received: type=2' -Quiet) }
    for ($try = 0; $try -lt 6 -and (Get-Content $log).Count -lt $want; $try++) {
        [Keys]::Focus($p.MainWindowHandle); Start-Sleep -Milliseconds 300
        if ([Keys]::GetForegroundWindow() -ne $p.MainWindowHandle) { "  game window is not in front (try $try); no key sent"; Start-Sleep -Seconds 2; continue }
        # Enter passes the title screen, the next Enter picks Continue.
        [Keys]::Tap(0x1C); "  Enter sent (try $try) at {0:HH:mm:ss.fff}" -f (Get-Date)
        $t = (Get-Date).AddSeconds(3)
        while ((Get-Date) -lt $t -and -not (& $started)) { Start-Sleep -Milliseconds 200 }
        if (-not (& $started)) { continue }
        $t = (Get-Date).AddSeconds(90)
        $shot = 0
        while ((Get-Date) -lt $t -and (Get-Content $log).Count -lt $want -and (Get-Process Fallout4 -ErrorAction SilentlyContinue)) {
            if ($Shots -and $shot -lt 40) {
                # Half-size screenshot of the game window every ~2 s, named by time.
                Add-Type -AssemblyName System.Drawing
                $r = New-Object Keys+RECT
                [void][Keys]::GetWindowRect($p.MainWindowHandle, [ref]$r)
                $w = $r.Right - $r.Left; $h = $r.Bottom - $r.Top
                if ($w -gt 0 -and $h -gt 0) {
                    $bmp = New-Object System.Drawing.Bitmap $w, $h
                    [System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($r.Left, $r.Top, 0, 0, $bmp.Size)
                    $small = New-Object System.Drawing.Bitmap $bmp, ([int]($w / 4)), ([int]($h / 4))
                    New-Item -ItemType Directory -Force "$s\shots_$Label" | Out-Null
                    $small.Save(("$s\shots_$Label\{0:HHmmss_fff}.png" -f (Get-Date)), [System.Drawing.Imaging.ImageFormat]::Png)
                    $bmp.Dispose(); $small.Dispose()
                }
                $shot++
                Start-Sleep -Milliseconds 1500
            } else { Start-Sleep -Milliseconds 500 }
        }
    }
    $loaded = Get-Date
    if ((Get-Content $log).Count -ge $want) {
        "  save loaded at {0:HH:mm:ss}; playing {1} s" -f $loaded, $PlaySeconds
        foreach ($cmd in $Console) {
            Start-Sleep -Seconds 3
            [Keys]::Focus($p.MainWindowHandle); Start-Sleep -Milliseconds 300
            if ([Keys]::GetForegroundWindow() -ne $p.MainWindowHandle) { "  game window is not in front; skipping console '$cmd'"; continue }
            [Keys]::TapVk(0xC0); Start-Sleep -Milliseconds 1500
            [Keys]::TypeVk($cmd); [Keys]::TapVk(0x0D); "  console '$cmd' at {0:HH:mm:ss.fff}" -f (Get-Date)
            Start-Sleep -Milliseconds 500; [Keys]::TapVk(0xC0)
        }
        # Play time ends early if the game dies (a crash under -CrashCatch).
        $t = (Get-Date).AddSeconds($PlaySeconds)
        while ((Get-Date) -lt $t -and (Get-Process Fallout4 -ErrorAction SilentlyContinue)) { Start-Sleep -Milliseconds 500 }
        if (-not (Get-Process Fallout4 -ErrorAction SilentlyContinue)) { "  game exited at {0:HH:mm:ss}" -f (Get-Date) }
        # Console teleports (~ opens the console): each is one more loading screen, then 10 s of after-load timing.
        foreach ($cell in $Coc) {
            [Keys]::Focus($p.MainWindowHandle); Start-Sleep -Milliseconds 300
            if ([Keys]::GetForegroundWindow() -ne $p.MainWindowHandle) { "  game window is not in front; skipping coc $cell"; continue }
            $count = (Get-Content $log).Count
            [Keys]::TapVk(0xC0); Start-Sleep -Milliseconds 1500
            [Keys]::TypeVk("coc $cell")
            if ($Shots) {
                Add-Type -AssemblyName System.Drawing
                $r = New-Object Keys+RECT; [void][Keys]::GetWindowRect($p.MainWindowHandle, [ref]$r)
                $bmp = New-Object System.Drawing.Bitmap ($r.Right - $r.Left), ($r.Bottom - $r.Top)
                [System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($r.Left, $r.Top, 0, 0, $bmp.Size)
                New-Item -ItemType Directory -Force "$s\shots_$Label" | Out-Null
                $bmp.Save("$s\shots_$Label\coc_$cell.png", [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
            }
            [Keys]::TapVk(0x0D); "  coc $cell at {0:HH:mm:ss.fff}" -f (Get-Date)
            Start-Sleep -Milliseconds 500; [Keys]::TapVk(0xC0)
            $t = (Get-Date).AddSeconds(60)
            while ((Get-Date) -lt $t -and (Get-Content $log).Count -lt $count + 2 -and (Get-Process Fallout4 -ErrorAction SilentlyContinue)) { Start-Sleep -Milliseconds 500 }
            if ($AfterCocSeconds -gt 0) { Start-Sleep -Seconds $AfterCocSeconds }
        }
    } else { '  no load screen logged' }
} finally {
    if ($Trace) { (Get-Content $ceini) -replace '^trace_io=1$', 'trace_io=0' | Set-Content $ceini -Encoding ascii }
    if ($CeProfile) { (Get-Content $ceini) -replace '^profile=1$', 'profile=0' | Set-Content $ceini -Encoding ascii }
    if ($GameplayProfileSeconds -gt 0) { (Get-Content $ceini) -replace '^profile_gameplay_seconds=\d+$', 'profile_gameplay_seconds=0' | Set-Content $ceini -Encoding ascii }
    Set-Content $marker 'DONE'
    if (-not $CrashCatch) { $sampler.WaitForExit(30000) | Out-Null }  # the catcher ends when the game does
    Remove-Item $marker -ErrorAction SilentlyContinue
    # Kill rather than close: closing can write an exit save.
    Get-Process Fallout4 -ErrorAction SilentlyContinue | Stop-Process -Force
    $d = (Get-Date).AddSeconds(10)
    while ((Get-Process Fallout4 -ErrorAction SilentlyContinue) -and (Get-Date) -lt $d) { Start-Sleep -Milliseconds 300 }
    # --- restore saves ---
    $now = @{}
    Get-ChildItem $saves -File | ForEach-Object { $now[$_.Name] = $_ }
    foreach ($n in @($now.Keys)) {
        if (-not $snapshot.ContainsKey($n) -and $now[$n].LastWriteTime -ge $launch) { Remove-Item -LiteralPath $now[$n].FullName; "  removed save written by this session: $n" }
        elseif ($snapshot.ContainsKey($n) -and $now[$n].LastWriteTime -ne $snapshot[$n]) { "  WARNING: existing save changed: $n" }
    }
    foreach ($n in @($snapshot.Keys)) {
        if (-not (Test-Path -LiteralPath "$saves\$n")) {
            if (Test-Path -LiteralPath "$bk\$n") { Copy-Item -LiteralPath "$bk\$n" -Destination $saves; "  restored deleted save: $n" } else { "  WARNING: save deleted and not backed up: $n" }
        }
    }
}
"$Label  data ready after {0:N1} s" -f ($ready - $launch).TotalSeconds
Get-Content $log | Select-Object -Skip $before | ForEach-Object { "  " + $_.Substring(0, [Math]::Min(330, $_.Length)) }
"marks: launch {0:HH:mm:ss.fff} ready {1:HH:mm:ss.fff} loaded {2:HH:mm:ss.fff}" -f $launch, $ready, $loaded
Select-String -Path $clouds -Pattern 'Message received: type=[23]$' | ForEach-Object { "  CloudShadows: $($_.Line)" }
