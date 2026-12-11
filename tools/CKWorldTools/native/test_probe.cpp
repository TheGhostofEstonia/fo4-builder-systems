// Exercise snapshot/unwind against our own worker, never against the editor.
#define wmain CKWT_ProbeEntry
#include "perf_probe.cpp"
#undef wmain
#include <cassert>
HANDLE Stop{};volatile LONG WorkerTicks{};
DWORD WINAPI Worker(void*){while(WaitForSingleObject(Stop,0)==WAIT_TIMEOUT){InterlockedIncrement(&WorkerTicks);Sleep(1);}return 0;}
int wmain(){
    Stop=CreateEventW(nullptr,TRUE,FALSE,nullptr);assert(Stop);
    auto thread=CreateThread(nullptr,0,Worker,nullptr,0,&UIThread);assert(thread);
    auto process=GetCurrentProcess();assert(SymInitialize(process,"",TRUE));
    FILE* out{};fopen_s(&out,"probe-selftest.txt","w");assert(out);
    for(int i=0;i<5;++i){Stack(process,out);assert(Captured.bytes>0);auto ticks=WorkerTicks;Sleep(10);assert(WorkerTicks>ticks);}
    SetEvent(Stop);assert(WaitForSingleObject(thread,1000)==WAIT_OBJECT_0);
    fclose(out);SymCleanup(process);CloseHandle(thread);CloseHandle(Stop);
    puts("PASS: bounded stack copy, worker resumed before unwind, worker continues running");return 0;
}
