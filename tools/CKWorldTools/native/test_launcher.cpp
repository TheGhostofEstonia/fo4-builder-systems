// Synthetic own windows only: checks CKPE floating-pane readiness detection.
#include "launcher.cpp"
#include <cassert>
#include <cstdio>
int wmain() {
    assert(ParseRequest(L"--lighting-snapshot").mode==LaunchMode::Snapshot);
    bool malformed=false;try{ParseRequest(L"--lighting-command ff");}catch(const std::runtime_error&){malformed=true;}assert(malformed);
    malformed=false;try{ParseRequest(L"--enable-history");}catch(const std::runtime_error&){malformed=true;}assert(malformed);
    auto user=GetModuleHandleW(L"user32.dll");assert(user);
    const auto native=GetProcAddress(user,"GetWindowTextW");assert(native);
    assert(RemoteExport(GetCurrentProcess(),reinterpret_cast<std::uintptr_t>(user),"GetWindowTextW")==reinterpret_cast<std::uintptr_t>(native));
    assert(!RemoteExport(GetCurrentProcess(),reinterpret_cast<std::uintptr_t>(user),"CKWT_QueueLightingCommand"));
    assert(!RemoteExport(GetCurrentProcess(),1,"GetWindowTextW"));
    auto main=CreateWindowExW(0,L"STATIC",L"test editor",WS_OVERLAPPED,0,0,100,100,nullptr,nullptr,nullptr,nullptr);
    auto owned=CreateWindowExW(0,L"STATIC",L"Render Window",WS_POPUP,0,0,10,10,main,nullptr,nullptr,nullptr);
    auto unrelated=CreateWindowExW(0,L"STATIC",L"Object Window",WS_POPUP,0,0,10,10,nullptr,nullptr,nullptr,nullptr);
    assert(main&&owned&&unrelated);
    WorkspaceWindow state{GetCurrentProcessId(),main,false};
    EnumChildWindows(main,FindWorkspace,reinterpret_cast<LPARAM>(&state));assert(!state.found);
    EnumWindows(FindWorkspace,reinterpret_cast<LPARAM>(&state));assert(state.found);
    state.found=false;FindWorkspace(unrelated,reinterpret_cast<LPARAM>(&state));assert(!state.found);
    state.pid=0;FindWorkspace(owned,reinterpret_cast<LPARAM>(&state));assert(!state.found);
    auto child=CreateWindowExW(0,L"STATIC",L"Object Window",WS_CHILD,0,0,10,10,main,nullptr,nullptr,nullptr);
    state={GetCurrentProcessId(),main,false};FindWorkspace(child,reinterpret_cast<LPARAM>(&state));assert(state.found);
    DestroyWindow(unrelated);DestroyWindow(owned);DestroyWindow(main);
    puts("PASS: owned and docked workspace panes detected; unrelated windows rejected");return 0;
}
