// Instrument only the exact caller-selected local CreationKit executable.
#include "launcher.cpp"
#include <cstdio>
BOOL CALLBACK DescribePane(HWND h,LPARAM value) {
    DWORD pid{};GetWindowThreadProcessId(h,&pid);if(pid!=static_cast<DWORD>(value))return TRUE;
    wchar_t title[128]{};GetWindowTextW(h,title,128);
    if(wcsstr(title,L"Window"))printf("pane=%p owner=%p root_owner=%p title=%ls\n",h,GetWindow(h,GW_OWNER),GetAncestor(h,GA_ROOTOWNER),title);
    return TRUE;
}
int wmain(int argc, wchar_t** argv) {
    if (argc != 5) { puts("snapshot_clients PID exact-editor-path diagnostic-dll output-path"); return 2; }
    DWORD pid = wcstoul(argv[1], nullptr, 10);
    HANDLE process = OpenProcess(PROCESS_CREATE_THREAD | PROCESS_QUERY_INFORMATION | PROCESS_VM_OPERATION |
        PROCESS_VM_WRITE | PROCESS_VM_READ | SYNCHRONIZE, FALSE, pid);
    if (!process) return 3;
    wchar_t path[32768]{}; DWORD size = _countof(path);
    if (!QueryFullProcessImageNameW(process, 0, path, &size) || _wcsicmp(path, argv[2])) { CloseHandle(process); return 4; }
    ReadyWindow ready{pid,nullptr};EnumWindows(FindReadyWindow,reinterpret_cast<LPARAM>(&ready));
    WorkspaceWindow workspace{pid,ready.main,false};
    if(ready.main){EnumChildWindows(ready.main,FindWorkspace,reinterpret_cast<LPARAM>(&workspace));EnumWindows(FindWorkspace,reinterpret_cast<LPARAM>(&workspace));}
    SetLastError(0);auto idle=WaitForInputIdle(process,100);auto idleError=GetLastError();
    printf("readiness: main=%p enabled=%d workspace=%d input_idle=%lu error=%lu\n",ready.main,ready.main?IsWindowEnabled(ready.main):0,workspace.found,idle,idleError);
    EnumWindows(DescribePane,pid);
    try {
        auto load = GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "LoadLibraryW"); HMODULE owner{};
        GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
            reinterpret_cast<LPCWSTR>(load), &owner);
        wchar_t ownerPath[32768]{}; GetModuleFileNameW(owner, ownerPath, _countof(ownerPath));
        std::wstring name = ownerPath; name = name.substr(name.find_last_of(L"\\/") + 1);
        auto loader = RemoteModule(pid, name) + reinterpret_cast<std::uintptr_t>(load) - reinterpret_cast<std::uintptr_t>(owner);
        auto pass = [&](const wchar_t* value) {
            auto bytes = (wcslen(value) + 1) * sizeof(wchar_t);
            void* remote = VirtualAllocEx(process, nullptr, bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
            if (!remote || !WriteProcessMemory(process, remote, value, bytes, nullptr)) throw std::runtime_error("Path allocation failed");
            return remote;
        };
        auto argument = pass(argv[3]); Invoke(process, loader, argument); VirtualFreeEx(process, argument, 0, MEM_RELEASE);
        std::wstring dll = argv[3]; auto module = RemoteModule(pid, dll.substr(dll.find_last_of(L"\\/") + 1));
        auto local = LoadLibraryExW(argv[3], nullptr, DONT_RESOLVE_DLL_REFERENCES);
        auto entry = local ? GetProcAddress(local, "CKWT_SnapshotClients") : nullptr;
        if (!module || !entry) throw std::runtime_error("Diagnostic entry point unavailable");
        auto address = module + reinterpret_cast<std::uintptr_t>(entry) - reinterpret_cast<std::uintptr_t>(local);
        FreeLibrary(local); argument = pass(argv[4]);
        auto result = Invoke(process, address, argument); VirtualFreeEx(process, argument, 0, MEM_RELEASE);
        CloseHandle(process); printf("Client snapshot result: %lu\n", result); return result;
    } catch (const std::exception& error) { puts(error.what()); CloseHandle(process); return 5; }
}
