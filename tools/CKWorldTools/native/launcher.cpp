// Load only our local bridge into the CreationKit.exe beside this launcher.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <tlhelp32.h>
#include <string>
#include <stdexcept>
#include <cstdint>
#include <cstdio>
#include <vector>
#include "lighting_protocol.h"

struct ReadyWindow {DWORD pid;HWND main;};
struct WorkspaceWindow {DWORD pid;HWND main;bool found;};
BOOL CALLBACK FindWorkspace(HWND h,LPARAM value) {
    auto state=reinterpret_cast<WorkspaceWindow*>(value);DWORD pid{};GetWindowThreadProcessId(h,&pid);
    // CKPE floats its panes as owned top-level windows. EnumChildWindows alone
    // misses them and incorrectly times out after the editor has become ready.
    if(pid!=state->pid||(!IsChild(state->main,h)&&GetWindow(h,GW_OWNER)!=state->main))return TRUE;
    wchar_t title[128]{};GetWindowTextW(h,title,128);
    if(wcscmp(title,L"Render Window")==0||wcscmp(title,L"Object Window")==0)state->found=true;
    return TRUE;
}
BOOL CALLBACK FindReadyWindow(HWND h,LPARAM value) {
    auto state=reinterpret_cast<ReadyWindow*>(value);DWORD pid{};GetWindowThreadProcessId(h,&pid);wchar_t cls[256]{};GetClassNameW(h,cls,256);
    if(pid==state->pid&&wcsncmp(cls,L"Creation Kit ",13)==0&&GetMenu(h)&&IsWindowVisible(h)){state->main=h;return FALSE;}return TRUE;
}
void WaitForEditor(HANDLE process,DWORD pid) {
    auto start=GetTickCount64();int readySamples{};
    while(GetTickCount64()-start<600000){
        if(WaitForSingleObject(process,0)==WAIT_OBJECT_0)throw std::runtime_error("Creation Kit exited during startup.");
        ReadyWindow window{pid,nullptr};EnumWindows(FindReadyWindow,reinterpret_cast<LPARAM>(&window));DWORD_PTR ignored{};
        WorkspaceWindow workspace{pid,window.main,false};
        if(window.main){EnumChildWindows(window.main,FindWorkspace,reinterpret_cast<LPARAM>(&workspace));EnumWindows(FindWorkspace,reinterpret_cast<LPARAM>(&workspace));}
        // The early splash/menu can briefly pump messages before archive load.
        // Require a real editor workspace, not just that first idle interval.
        bool ready=window.main&&workspace.found&&IsWindowEnabled(window.main)&&WaitForInputIdle(process,100)==0&&
            SendMessageTimeoutW(window.main,WM_NULL,0,0,SMTO_ABORTIFHUNG|SMTO_BLOCK,100,&ignored);
        if(ready&&++readySamples>=3)return;
        if(!ready)readySamples=0;
        Sleep(250);
    }
    throw std::runtime_error("CK is still loading or unresponsive. The bridge was not injected. Wait for loading to finish, then run the launcher again.");
}

std::uintptr_t RemoteModule(DWORD pid,const std::wstring& name,const std::wstring& expectedPath={}) {
    HANDLE snapshot=CreateToolhelp32Snapshot(TH32CS_SNAPMODULE|TH32CS_SNAPMODULE32,pid);
    if(snapshot==INVALID_HANDLE_VALUE)return 0;
    MODULEENTRY32W entry{sizeof(entry)};std::uintptr_t result{};
    if(Module32FirstW(snapshot,&entry))do{if(!_wcsicmp(entry.szModule,name.c_str())&&(expectedPath.empty()||!_wcsicmp(entry.szExePath,expectedPath.c_str()))){result=reinterpret_cast<std::uintptr_t>(entry.modBaseAddr);break;}}while(Module32NextW(snapshot,&entry));
    CloseHandle(snapshot);return result;
}
// Resolve the loaded bridge's own export table. A replacement DLL on disk can
// have different RVAs, so local GetProcAddress offsets are not safe here.
std::uintptr_t RemoteExport(HANDLE process,std::uintptr_t base,const char* requested){
    auto read=[&](std::uintptr_t address,void* out,SIZE_T size){SIZE_T got{};
        return ReadProcessMemory(process,reinterpret_cast<void*>(address),out,size,&got)&&got==size;};
    IMAGE_DOS_HEADER dos{};if(!base||!read(base,&dos,sizeof(dos))||dos.e_magic!=IMAGE_DOS_SIGNATURE||dos.e_lfanew<=0||dos.e_lfanew>0x100000)return 0;
    IMAGE_NT_HEADERS64 nt{};if(!read(base+dos.e_lfanew,&nt,sizeof(nt))||nt.Signature!=IMAGE_NT_SIGNATURE||
        nt.OptionalHeader.Magic!=IMAGE_NT_OPTIONAL_HDR64_MAGIC)return 0;
    const auto imageSize=nt.OptionalHeader.SizeOfImage;
    auto range=[&](DWORD rva,std::uint64_t size){return rva&&rva<imageSize&&size<=imageSize-rva;};
    const auto directory=nt.OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXPORT];
    if(!range(directory.VirtualAddress,directory.Size)||directory.Size<sizeof(IMAGE_EXPORT_DIRECTORY))return 0;
    IMAGE_EXPORT_DIRECTORY exports{};if(!read(base+directory.VirtualAddress,&exports,sizeof(exports))||
        !exports.NumberOfNames||exports.NumberOfNames>100000||!exports.NumberOfFunctions||exports.NumberOfFunctions>100000||
        !range(exports.AddressOfNames,std::uint64_t(exports.NumberOfNames)*4)||
        !range(exports.AddressOfNameOrdinals,std::uint64_t(exports.NumberOfNames)*2)||
        !range(exports.AddressOfFunctions,std::uint64_t(exports.NumberOfFunctions)*4))return 0;
    std::vector<DWORD> names(exports.NumberOfNames),functions(exports.NumberOfFunctions);
    std::vector<WORD> ordinals(exports.NumberOfNames);
    if(!read(base+exports.AddressOfNames,names.data(),names.size()*4)||
       !read(base+exports.AddressOfNameOrdinals,ordinals.data(),ordinals.size()*2)||
       !read(base+exports.AddressOfFunctions,functions.data(),functions.size()*4))return 0;
    for(std::size_t i=0;i<names.size();++i){char name[128]{};bool ended=false;
        for(DWORD j=0;j<sizeof(name);++j){if(!range(names[i],std::uint64_t(j)+1)||!read(base+names[i]+j,&name[j],1))return 0;
            if(!name[j]){ended=true;break;}}
        if(!ended||strcmp(name,requested))continue;
        if(ordinals[i]>=functions.size())return 0;const auto rva=functions[ordinals[i]];
        if(!range(rva,1)||(rva>=directory.VirtualAddress&&rva-directory.VirtualAddress<directory.Size))return 0; // no forwarders
        MEMORY_BASIC_INFORMATION memory{};if(!VirtualQueryEx(process,reinterpret_cast<void*>(base+rva),&memory,sizeof(memory))||
            memory.State!=MEM_COMMIT||memory.Protect&(PAGE_GUARD|PAGE_NOACCESS)||
            !(memory.Protect&(PAGE_EXECUTE|PAGE_EXECUTE_READ|PAGE_EXECUTE_READWRITE|PAGE_EXECUTE_WRITECOPY)))return 0;
        return base+rva;
    }return 0;
}
enum class LaunchMode {Normal,Diagnostics,Snapshot,Command};
struct LaunchRequest {LaunchMode mode=LaunchMode::Normal;CKWTLighting::Command command;};
LaunchRequest ParseRequest(const std::wstring& arguments){
    LaunchRequest request;if(arguments.empty())return request;
    if(arguments==L"--diagnostics"){request.mode=LaunchMode::Diagnostics;return request;}
    if(arguments==L"--lighting-snapshot"){request.mode=LaunchMode::Snapshot;return request;}
    const std::wstring prefix=L"--lighting-command ";
    if(arguments.rfind(prefix,0)==0&&CKWTLighting::DecodeCommand(arguments.substr(prefix.size()),request.command)){
        request.mode=LaunchMode::Command;return request;}
    throw std::runtime_error("Unsupported or malformed CK World Tools command.");
}
DWORD Invoke(HANDLE process,std::uintptr_t address,void* argument,bool* argumentCanBeFreed=nullptr) {
    HANDLE thread=CreateRemoteThread(process,nullptr,0,reinterpret_cast<LPTHREAD_START_ROUTINE>(address),argument,0,nullptr);
    if(!thread)throw std::runtime_error("Could not start the local bridge entry point.");
    if(argumentCanBeFreed)*argumentCanBeFreed=false;
    DWORD wait=WaitForSingleObject(thread,60000),result{};
    if(wait==WAIT_OBJECT_0){GetExitCodeThread(thread,&result);if(argumentCanBeFreed)*argumentCanBeFreed=true;}
    CloseHandle(thread);
    if(wait!=WAIT_OBJECT_0)throw std::runtime_error("Creation Kit is busy. Wait for startup, then run this launcher again.");
    return result;
}
int WINAPI wWinMain(HINSTANCE,HINSTANCE,PWSTR arguments,int) {
    HANDLE process{},launchMutex{};
    const bool quiet=arguments&&std::wstring(arguments).rfind(L"--lighting-",0)==0;
    try {
        const auto request=ParseRequest(arguments?arguments:L"");
        const bool client=request.mode==LaunchMode::Snapshot||request.mode==LaunchMode::Command;
        // Prevent two launchers racing through DLL load/bootstrap in one editor.
        launchMutex=CreateMutexW(nullptr,FALSE,L"Local\\CKWorldTools.Launcher");
        if(!launchMutex)throw std::runtime_error("Could not create the launcher startup lock.");
        auto ownership=WaitForSingleObject(launchMutex,0);
        if(ownership!=WAIT_OBJECT_0&&ownership!=WAIT_ABANDONED){CloseHandle(launchMutex);launchMutex=nullptr;
            if(client)throw std::runtime_error("Another World Tools request is running. Refresh after it finishes.");return 0;}
        wchar_t own[32768]{};GetModuleFileNameW(nullptr,own,_countof(own));
        std::wstring game=own;game.resize(game.find_last_of(L"\\/")+1);
        auto editor=game+L"CreationKit.exe",dll=game+L"CKPEPlugins\\CKWorldTools.dll";
        if(GetFileAttributesW(editor.c_str())==INVALID_FILE_ATTRIBUTES||GetFileAttributesW(dll.c_str())==INVALID_FILE_ATTRIBUTES)throw std::runtime_error("Install CKWorldTools.exe beside CreationKit.exe and CKPEPlugins/CKWorldTools.dll.");
        DWORD pid{};HANDLE snapshot=CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS,0);PROCESSENTRY32W entry{sizeof(entry)};
        if(Process32FirstW(snapshot,&entry))do{if(!_wcsicmp(entry.szExeFile,L"CreationKit.exe")){
            HANDLE candidate=OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,FALSE,entry.th32ProcessID);wchar_t path[32768]{};DWORD size=_countof(path);
            if(candidate){if(QueryFullProcessImageNameW(candidate,0,path,&size)&&!_wcsicmp(path,editor.c_str())){
                if(pid){CloseHandle(candidate);CloseHandle(snapshot);throw std::runtime_error("Multiple copies of this Creation Kit are open. Close the extra test sessions before attaching World Tools.");}
                pid=entry.th32ProcessID;
            }CloseHandle(candidate);}
        }}while(Process32NextW(snapshot,&entry));CloseHandle(snapshot);
        if(!pid){
            if(client)throw std::runtime_error("Open Creation Kit before requesting native lighting inspection or edits.");
            STARTUPINFOW startup{sizeof(startup)};PROCESS_INFORMATION info{};std::wstring command=L"\""+editor+L"\"";
            if(!CreateProcessW(editor.c_str(),command.data(),nullptr,nullptr,FALSE,0,nullptr,game.c_str(),&startup,&info))throw std::runtime_error("Could not start Creation Kit.");
            pid=info.dwProcessId;CloseHandle(info.hThread);CloseHandle(info.hProcess);
        }
        if(request.mode==LaunchMode::Command&&request.command.pid!=pid)throw std::runtime_error("The snapshot belongs to a different Creation Kit process. Refresh before editing.");
        process=OpenProcess(PROCESS_CREATE_THREAD|PROCESS_QUERY_INFORMATION|PROCESS_VM_OPERATION|PROCESS_VM_WRITE|PROCESS_VM_READ|SYNCHRONIZE,FALSE,pid);
        if(!process)throw std::runtime_error("Cannot open this Creation Kit process. Run both programs at the same Windows permission level.");
        if(!client)WaitForEditor(process,pid);
        // Commands never start CK, load a bridge, bootstrap it or change settings.
        auto remote=RemoteModule(pid,L"CKWorldTools.dll",dll);
        if(!remote&&request.mode==LaunchMode::Command)throw std::runtime_error("The native lighting bridge is not loaded in this Creation Kit. Request a fresh snapshot first.");
        if(!remote){
            if(client)WaitForEditor(process,pid);
            auto load=GetProcAddress(GetModuleHandleW(L"kernel32.dll"),"LoadLibraryW");HMODULE owner{};
            GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,reinterpret_cast<LPCWSTR>(load),&owner);
            wchar_t modulePath[32768]{};GetModuleFileNameW(owner,modulePath,_countof(modulePath));std::wstring moduleName=modulePath;moduleName=moduleName.substr(moduleName.find_last_of(L"\\/")+1);
            auto module=RemoteModule(pid,moduleName);if(!module)throw std::runtime_error("Cannot locate Windows library loader in CK.");
            auto address=module+(reinterpret_cast<std::uintptr_t>(load)-reinterpret_cast<std::uintptr_t>(owner));
            auto bytes=(dll.size()+1)*sizeof(wchar_t);void* argument=VirtualAllocEx(process,nullptr,bytes,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE);
            if(!argument||!WriteProcessMemory(process,argument,dll.c_str(),bytes,nullptr))throw std::runtime_error("Could not pass the local bridge path to Creation Kit.");
            Invoke(process,address,argument);VirtualFreeEx(process,argument,0,MEM_RELEASE);
            remote=RemoteModule(pid,L"CKWorldTools.dll",dll);
            if(!remote)throw std::runtime_error("The local bridge DLL did not load.");
        }
        if(request.mode==LaunchMode::Command){
            const auto address=RemoteExport(process,remote,"CKWT_QueueLightingCommand");
            if(!address)throw std::runtime_error("The loaded bridge lacks the guarded lighting command transport. Restart CK after installing the matching bridge.");
            void* argument=VirtualAllocEx(process,nullptr,sizeof(request.command),MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE);
            if(!argument)throw std::runtime_error("Could not allocate the fixed lighting request.");
            DWORD queued{};bool argumentCanBeFreed=true;
            try{if(!WriteProcessMemory(process,argument,&request.command,sizeof(request.command),nullptr))throw std::runtime_error("Could not copy the fixed lighting request.");
                queued=Invoke(process,address,argument,&argumentCanBeFreed);}
            catch(...){if(argumentCanBeFreed)VirtualFreeEx(process,argument,0,MEM_RELEASE);throw;}
            VirtualFreeEx(process,argument,0,MEM_RELEASE);
            if(!queued)throw std::runtime_error("The existing native bridge refused the lighting request. Refresh before trying again.");
        }else{
            const auto start=RemoteExport(process,remote,"CKWT_Start");
            if(!start||!Invoke(process,start,nullptr))throw std::runtime_error("The bridge could not start. Wait until CK finishes loading and run the launcher again. See Logs/CKWorldTools/native.log.");
            if(request.mode==LaunchMode::Diagnostics){const auto address=RemoteExport(process,remote,"CKWT_WriteDiagnostics");
                if(!address||!Invoke(process,address,nullptr))throw std::runtime_error("Diagnostic output could not be written.");}
            if(request.mode==LaunchMode::Snapshot){const auto address=RemoteExport(process,remote,"CKWT_RequestLightingSnapshot");
                if(!address||!Invoke(process,address,nullptr))throw std::runtime_error("The UI-thread lighting snapshot could not be queued. Check the native log.");}
        }
        CloseHandle(process);process=nullptr;
        ReleaseMutex(launchMutex);CloseHandle(launchMutex);return 0;
    }catch(const std::exception& error){if(process)CloseHandle(process);if(launchMutex){ReleaseMutex(launchMutex);CloseHandle(launchMutex);}
        if(quiet){const auto message=std::string(error.what())+"\n";DWORD written{};WriteFile(GetStdHandle(STD_ERROR_HANDLE),message.data(),static_cast<DWORD>(message.size()),&written,nullptr);}
        else MessageBoxA(nullptr,error.what(),"CK World Tools",MB_OK|MB_ICONERROR);return 1;}
}
