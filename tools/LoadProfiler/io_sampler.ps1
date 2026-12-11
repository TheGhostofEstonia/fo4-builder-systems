param([string]$Out, [int]$Seconds = 300)
# Samples Fallout4.exe every 100 ms: bytes and operations read (GetProcessIoCounters) and process CPU time.
# Waits for the process to start; stops when it exits or after $Seconds. Read-only.
Add-Type @'
using System; using System.Runtime.InteropServices;
public static class IoCount {
  [StructLayout(LayoutKind.Sequential)] public struct IO_COUNTERS { public ulong ReadOps, WriteOps, OtherOps, ReadBytes, WriteBytes, OtherBytes; }
  [DllImport("kernel32.dll")] public static extern bool GetProcessIoCounters(IntPtr process, out IO_COUNTERS counters);
}
'@
$deadline = (Get-Date).AddSeconds($Seconds)
$p = $null
while (-not $p -and (Get-Date) -lt $deadline) { $p = Get-Process Fallout4 -ErrorAction SilentlyContinue | Select-Object -First 1; Start-Sleep -Milliseconds 200 }
if (-not $p) { return }
$w = [IO.StreamWriter]::new($Out)
$w.WriteLine("time`treadMB`treadOps`tcpuS")
while (-not $p.HasExited -and (Get-Date) -lt $deadline) {
    $c = New-Object IoCount+IO_COUNTERS
    if ([IoCount]::GetProcessIoCounters($p.Handle, [ref]$c)) {
        $p.Refresh()
        $w.WriteLine(("{0:HH:mm:ss.fff}`t{1:F1}`t{2}`t{3:F2}" -f (Get-Date), ($c.ReadBytes / 1MB), $c.ReadOps, $p.TotalProcessorTime.TotalSeconds))
    }
    Start-Sleep -Milliseconds 100
}
$w.Close()
