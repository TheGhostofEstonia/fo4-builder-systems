// Read-only responsiveness sampler. WM_NULL is a no-op diagnostic ping; no
// editor commands, input, saves, configuration or document changes are sent.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <psapi.h>
#include <tlhelp32.h>
#include <dbghelp.h>
#include <cstdio>
#include <string>
#include <vector>
#include <cstdint>
#include <share.h>
#include <commctrl.h>
#include <cstring>

DWORD Target{},UIThread{};HWND Main{},WorldspaceList{};
BOOL CALLBACK Inventory(HWND h, LPARAM output) {
    DWORD pid{}; auto thread=GetWindowThreadProcessId(h,&pid);
    if(pid!=Target)return TRUE;
    wchar_t title[256]{},cls[256]{};GetWindowTextW(h,title,256);GetClassNameW(h,cls,256);
    if(wcscmp(cls,L"ComboBox")==0){
        wchar_t parentTitle[128]{};GetWindowTextW(GetParent(h),parentTitle,128);
        COMBOBOXINFO combo{sizeof(combo)};
        DWORD_PTR answer{};
        bool available=SendMessageTimeoutW(h,CB_GETCOMBOBOXINFO,0,reinterpret_cast<LPARAM>(&combo),SMTO_ABORTIFHUNG|SMTO_BLOCK,50,&answer)&&answer;
        fprintf(reinterpret_cast<FILE*>(output),"combo=%p id=%d parent_title=%ls info=%d list=%p\n",h,GetDlgCtrlID(h),parentTitle,available,available?combo.hwndList:nullptr);
        if(available&&(GetDlgCtrlID(h)==2083||wcscmp(parentTitle,L"Cell View")==0))WorldspaceList=combo.hwndList;
    }
    fprintf(reinterpret_cast<FILE*>(output),"window=%p parent=%p owner=%p thread=%lu visible=%d enabled=%d class=%ls title=%ls\n",
        h,GetParent(h),GetWindow(h,GW_OWNER),thread,IsWindowVisible(h),IsWindowEnabled(h),cls,title);
    return TRUE;
}
BOOL CALLBACK TopInventory(HWND h, LPARAM output) {
    DWORD pid{};GetWindowThreadProcessId(h,&pid);
    if(pid==Target){Inventory(h,output);EnumChildWindows(h,Inventory,output);}return TRUE;
}
BOOL CALLBACK FindMain(HWND h,LPARAM) {
    DWORD pid{};DWORD thread=GetWindowThreadProcessId(h,&pid);wchar_t cls[256]{};GetClassNameW(h,cls,256);
    if(pid==Target&&wcsncmp(cls,L"Creation Kit ",13)==0&&GetMenu(h)){Main=h;UIThread=thread;return FALSE;}return TRUE;
}
std::uint64_t Ticks(FILETIME t){return (std::uint64_t(t.dwHighDateTime)<<32)|t.dwLowDateTime;}
// Unwind a bounded stack copy after the target has resumed. Symbol loading and
// StackWalk64 must never run while an editor thread is suspended.
struct StackCopy {
    DWORD64 start{},regionStart{},regionEnd{};SIZE_T bytes{};
    unsigned char data[16384]{};
} Captured;
BOOL CALLBACK ReadCaptured(HANDLE process,DWORD64 address,PVOID buffer,DWORD bytes,LPDWORD read) {
    *read=0;
    if(address>=Captured.regionStart&&address<Captured.regionEnd){
        if(address<Captured.start||address-Captured.start>Captured.bytes||bytes>Captured.bytes-(address-Captured.start))return FALSE;
        memcpy(buffer,Captured.data+(address-Captured.start),bytes);*read=bytes;return TRUE;
    }
    SIZE_T count{};BOOL ok=ReadProcessMemory(process,reinterpret_cast<void*>(address),buffer,bytes,&count);*read=static_cast<DWORD>(count);return ok;
}
void Stack(HANDLE process,FILE* out) {
    HANDLE thread=OpenThread(THREAD_GET_CONTEXT|THREAD_SUSPEND_RESUME|THREAD_QUERY_INFORMATION,FALSE,UIThread);
    if(!thread){fprintf(out,"stack unavailable: OpenThread %lu\n",GetLastError());return;}
    CONTEXT context{};context.ContextFlags=CONTEXT_FULL;std::vector<DWORD64> frames;frames.reserve(21);
    bool haveContext{};Captured={};LARGE_INTEGER began{},ended{},frequency{};QueryPerformanceFrequency(&frequency);QueryPerformanceCounter(&began);
    if(SuspendThread(thread)!=DWORD(-1)){
        haveContext=GetThreadContext(thread,&context)!=FALSE;
        if(haveContext){
            MEMORY_BASIC_INFORMATION region{};
            if(VirtualQueryEx(process,reinterpret_cast<void*>(context.Rsp),&region,sizeof(region))){
                Captured.start=context.Rsp;Captured.regionStart=reinterpret_cast<DWORD64>(region.BaseAddress);Captured.regionEnd=Captured.regionStart+region.RegionSize;
                SIZE_T count=static_cast<SIZE_T>((Captured.regionEnd-context.Rsp)<sizeof(Captured.data)?Captured.regionEnd-context.Rsp:sizeof(Captured.data));
                if(!ReadProcessMemory(process,reinterpret_cast<void*>(context.Rsp),Captured.data,count,&Captured.bytes))Captured.bytes=0;
            }
        }
        ResumeThread(thread);
    }
    QueryPerformanceCounter(&ended);
    fprintf(out,"  sampler_pause_us=%.1f captured_stack_bytes=%zu\n",(ended.QuadPart-began.QuadPart)*1e6/frequency.QuadPart,Captured.bytes);
    if(haveContext){
        STACKFRAME64 frame{};frame.AddrPC.Offset=context.Rip;frame.AddrPC.Mode=AddrModeFlat;frame.AddrStack.Offset=context.Rsp;frame.AddrStack.Mode=AddrModeFlat;frame.AddrFrame.Offset=context.Rbp;frame.AddrFrame.Mode=AddrModeFlat;
        frames.push_back(context.Rip);
        if(Captured.bytes)for(int i=0;i<20;++i){if(!StackWalk64(IMAGE_FILE_MACHINE_AMD64,process,thread,&frame,&context,ReadCaptured,SymFunctionTableAccess64,SymGetModuleBase64,nullptr)||!frame.AddrPC.Offset)break;frames.push_back(frame.AddrPC.Offset);}
    }
    CloseHandle(thread);
    for(auto address:frames){IMAGEHLP_MODULE64 module{sizeof(module)};SymGetModuleInfo64(process,address,&module);char storage[sizeof(SYMBOL_INFO)+512]{};auto symbol=reinterpret_cast<SYMBOL_INFO*>(storage);symbol->SizeOfStruct=sizeof(SYMBOL_INFO);symbol->MaxNameLen=511;DWORD64 offset{};
        fprintf(out,"  %s+0x%llx",module.ModuleName[0]?module.ModuleName:"unknown",address-module.BaseOfImage);
        if(SymFromAddr(process,address,&offset,symbol))fprintf(out," %s+0x%llx",symbol->Name,offset);fprintf(out,"\n");
    }
    fflush(out);
}
int wmain(int argc,wchar_t** argv) {
    if(argc<4||argc>5||(argc==5&&wcscmp(argv[4],L"--active")&&wcscmp(argv[4],L"--pings-only"))){puts("perf_probe.exe <CK PID> <seconds> <output prefix> [--active|--pings-only]");return 2;}
    bool active=argc==5&&!wcscmp(argv[4],L"--active");
    bool pingsOnly=argc==5&&!wcscmp(argv[4],L"--pings-only");
    Target=wcstoul(argv[1],nullptr,10);int seconds=_wtoi(argv[2]);if(seconds<1||seconds>600)return 2;
    HANDLE process=OpenProcess(PROCESS_QUERY_INFORMATION|PROCESS_VM_READ|SYNCHRONIZE,FALSE,Target);if(!process)return 3;
    std::wstring prefix=argv[3];FILE *out{},*stacks{};
    out=_wfsopen((prefix+L".csv").c_str(),L"w",_SH_DENYWR);stacks=_wfsopen((prefix+L"-stacks.txt").c_str(),L"w",_SH_DENYWR);
    if(!out||!stacks){if(out)fclose(out);if(stacks)fclose(stacks);CloseHandle(process);return 4;}
    if(!pingsOnly){EnumWindows(TopInventory,reinterpret_cast<LPARAM>(stacks));fflush(stacks);
        SymSetOptions(SYMOPT_DEFERRED_LOADS|SYMOPT_UNDNAME|SYMOPT_FAIL_CRITICAL_ERRORS|SYMOPT_IGNORE_NT_SYMPATH);SymInitialize(process,"",TRUE);}
    fprintf(out,"elapsed_s,ping_ms,responding,cpu_total_s,read_bytes,write_bytes,working_set_bytes,ui_thread,ping_error,main_found,worldspace_list_visible\n");
    auto began=GetTickCount64();unsigned lastStack{};int previousDrop=-1;
    while(GetTickCount64()-began<std::uint64_t(seconds)*1000&&WaitForSingleObject(process,0)==WAIT_TIMEOUT){
        if(!Main||!IsWindow(Main)){Main=nullptr;EnumWindows(FindMain,0);}
        auto start=GetTickCount64();DWORD_PTR result{};SetLastError(0);
        bool responds=Main&&SendMessageTimeoutW(Main,WM_NULL,0,0,SMTO_ABORTIFHUNG|SMTO_BLOCK,200,&result);auto error=GetLastError();auto duration=GetTickCount64()-start;
        FILETIME created{},exit{},kernel{},user{};GetProcessTimes(process,&created,&exit,&kernel,&user);IO_COUNTERS io{};GetProcessIoCounters(process,&io);PROCESS_MEMORY_COUNTERS_EX mem{};mem.cb=sizeof(mem);GetProcessMemoryInfo(process,reinterpret_cast<PROCESS_MEMORY_COUNTERS*>(&mem),sizeof(mem));auto elapsed=GetTickCount64()-began;
        int dropped=WorldspaceList&&IsWindow(WorldspaceList)?(IsWindowVisible(WorldspaceList)?1:0):-1;
        fprintf(out,"%.3f,%llu,%d,%.6f,%llu,%llu,%llu,%lu,%lu,%d,%d\n",elapsed/1000.,duration,responds?1:0,(Ticks(kernel)+Ticks(user))/1e7,io.ReadTransferCount,io.WriteTransferCount,static_cast<unsigned long long>(mem.WorkingSetSize),UIThread,responds?0:error,Main?1:0,dropped);fflush(out);
        if(!pingsOnly&&Main&&((active&&(elapsed-lastStack>2000||dropped!=previousDrop))||(!active&&!responds&&elapsed-lastStack>10000))){lastStack=unsigned(elapsed);fprintf(stacks,"UI %s at %.3f sec dropdown_visible=%d\n",active?"sample":"stall",elapsed/1000.,dropped);Stack(process,stacks);}
        previousDrop=dropped;
        Sleep(250);
    }
    if(!pingsOnly)SymCleanup(process);fclose(out);fclose(stacks);CloseHandle(process);return 0;
}
