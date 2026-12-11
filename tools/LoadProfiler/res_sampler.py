"""Sample Fallout4.exe's CPU, memory and the NVIDIA GPU every 0.5 s until the game exits.

usage: res_sampler.py OUT.tsv [--wait-start SECONDS]
  Waits up to --wait-start (default 60) for the game to start, then writes one row per sample:
  wall clock, seconds since the process started, CPU in cores (user+kernel time per wall second),
  working set and private bytes in MB, and GPU utilisation %, GPU memory used MB, power W and
  graphics clock MHz from nvidia-smi (whole GPU; the game is its only heavy user).
Read-only: it opens the process for query access only.
"""
import ctypes, ctypes.wintypes as wt, subprocess, sys, threading, time

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE


class PMC(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t), ("PrivateUsage", ctypes.c_size_t)]


def find_pid(name="fallout4.exe"):
    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                    ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    snap = k32.CreateToolhelp32Snapshot(2, 0)
    e = PE(dwSize=ctypes.sizeof(PE))
    ok, pid = k32.Process32FirstW(snap, ctypes.byref(e)), None
    while ok:
        if e.szExeFile.lower() == name:
            pid = e.th32ProcessID
        ok = k32.Process32NextW(snap, ctypes.byref(e))
    k32.CloseHandle(snap)
    return pid


def filetime(ft):
    return (ft.dwHighDateTime << 32 | ft.dwLowDateTime) / 1e7


class Gpu(threading.Thread):
    """Latest nvidia-smi line, streamed every 500 ms."""
    def __init__(self):
        super().__init__(daemon=True)
        self.latest = ["", "", "", ""]
        self.proc = subprocess.Popen(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,power.draw,clocks.gr", "--format=csv,noheader,nounits", "-lms", "500"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, creationflags=0x08000000)

    def run(self):
        for line in self.proc.stdout:
            self.latest = [v.strip() for v in line.split(",")]


def main():
    out = sys.argv[1]
    wait = float(sys.argv[sys.argv.index("--wait-start") + 1]) if "--wait-start" in sys.argv else 60
    end = time.time() + wait
    pid = None
    while time.time() < end and not (pid := find_pid()):
        time.sleep(0.2)
    if not pid:
        sys.exit("game did not start")
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    gpu = Gpu(); gpu.start()
    created, ex, kt, ut = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
    k32.GetProcessTimes(h, ctypes.byref(created), ctypes.byref(ex), ctypes.byref(kt), ctypes.byref(ut))
    start_epoch = filetime(created) - 11644473600
    code = wt.DWORD()
    last_cpu, last_t = filetime(kt) + filetime(ut), time.time()
    with open(out, "w", encoding="utf-8") as f:
        f.write("clock\tt_s\tcpu_cores\tworking_set_mb\tprivate_mb\tgpu_util\tgpu_mem_mb\tgpu_w\tgpu_mhz\n")
        while k32.GetExitCodeProcess(h, ctypes.byref(code)) and code.value == 259:  # STILL_ACTIVE
            time.sleep(0.5)
            if not k32.GetProcessTimes(h, ctypes.byref(created), ctypes.byref(ex), ctypes.byref(kt), ctypes.byref(ut)):
                break
            now, cpu = time.time(), filetime(kt) + filetime(ut)
            pmc = PMC(cb=ctypes.sizeof(PMC))
            psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb)
            f.write("\t".join(map(str, [time.strftime("%H:%M:%S"), round(now - start_epoch, 2), round((cpu - last_cpu) / (now - last_t), 2),
                                        pmc.WorkingSetSize >> 20, pmc.PrivateUsage >> 20, *gpu.latest])) + "\n")
            f.flush()
            last_cpu, last_t = cpu, now
    gpu.proc.kill()


if __name__ == "__main__":
    main()
