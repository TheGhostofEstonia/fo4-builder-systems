// Controlled recovery experiment against a running Creation Kit only.
#pragma comment(linker,"/manifestdependency:\"type='win32' name='Microsoft.Windows.Common-Controls' version='6.0.0.0' processorArchitecture='*' publicKeyToken='6595b64144ccf1df' language='*'\"")
#include "ckworldtools.cpp"
#include "launcher.cpp"
int wmain(int argc,wchar_t** argv) {
    if(argc!=2)return 2;DWORD pid=wcstoul(argv[1],nullptr,10);
    HANDLE process=OpenProcess(PROCESS_CREATE_THREAD|PROCESS_QUERY_INFORMATION|PROCESS_VM_READ|SYNCHRONIZE,FALSE,pid);if(!process)return 3;
    wchar_t path[32768]{};DWORD size=_countof(path);
    if(!QueryFullProcessImageNameW(process,0,path,&size)||_wcsicmp(wcsrchr(path,L'\\')?wcsrchr(path,L'\\')+1:path,L"CreationKit.exe")!=0){CloseHandle(process);puts("Rejected unsupported target");return 4;}
    auto remote=RemoteModule(pid,L"uiautomationcore.dll");if(!remote){CloseHandle(process);puts("No UIA module loaded");return 5;}
    auto local=LoadLibraryW(L"uiautomationcore.dll");auto entry=GetProcAddress(local,"UiaDisconnectAllProviders");if(!entry)return 6;
    auto address=remote+reinterpret_cast<std::uintptr_t>(entry)-reinterpret_cast<std::uintptr_t>(local);
    auto result=Invoke(process,address,nullptr);CloseHandle(process);FreeLibrary(local);
    printf("UiaDisconnectAllProviders HRESULT=0x%08lx\n",result);return result?1:0;
}
