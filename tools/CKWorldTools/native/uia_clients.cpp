// Read-only client-connection snapshot, called on a diagnostic worker thread.
// Does not query UI elements, disconnect providers, or change editor state.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <oleauto.h>
#include <UIAutomationCore.h>
#include <cstdio>

extern "C" __declspec(dllexport) DWORD WINAPI CKWT_SnapshotClients(void* output) {
    FILE* file{};
    if (!output || _wfopen_s(&file, static_cast<wchar_t*>(output), L"w")) return 1;
    auto initialized = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    IUIAutomationClientInfoSource* source{};
    HRESULT result = CoCreateInstance(__uuidof(CUIAutomationClientInfoSource), nullptr,
        CLSCTX_INPROC_SERVER, __uuidof(IUIAutomationClientInfoSource), reinterpret_cast<void**>(&source));
    fprintf(file, "process=%lu source_hresult=0x%08lx\n", GetCurrentProcessId(), result);
    if (SUCCEEDED(result)) {
        SAFEARRAY* clients{};
        result = source->GetConnectedClients(&clients);
        fprintf(file, "snapshot_hresult=0x%08lx\n", result);
        if (SUCCEEDED(result) && clients) {
            LONG first{}, last{};
            SafeArrayGetLBound(clients, 1, &first); SafeArrayGetUBound(clients, 1, &last);
            for (LONG index = first; index <= last; ++index) {
                IUnknown* item{};
                if (FAILED(SafeArrayGetElement(clients, &index, &item)) || !item) continue;
                IUIAutomationClientInfo* client{};
                if (SUCCEEDED(item->QueryInterface(__uuidof(IUIAutomationClientInfo), reinterpret_cast<void**>(&client)))) {
                    DWORD pid{}; BSTR name{};
                    client->get_ProcessId(&pid); client->get_ProcessName(&name);
                    fprintf(file, "client_pid=%lu name=%ls\n", pid, name ? name : L"unknown");
                    SysFreeString(name); client->Release();
                }
                item->Release();
            }
            SafeArrayDestroy(clients);
        }
        source->Release();
    }
    if (SUCCEEDED(initialized)) CoUninitialize();
    fclose(file); return FAILED(result) ? 2 : 0;
}
