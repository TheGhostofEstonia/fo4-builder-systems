#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "archive_guard.h"
#include <cassert>
#include <cstdio>
#include <thread>

using namespace CKWTArchives;
namespace fs=std::filesystem;
bool Write(const fs::path& path,const char* value){
    HANDLE f=CreateFileW(path.c_str(),GENERIC_WRITE,FILE_SHARE_READ,nullptr,CREATE_ALWAYS,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(f==INVALID_HANDLE_VALUE)return false;DWORD n{};const bool ok=WriteFile(f,value,static_cast<DWORD>(strlen(value)),&n,nullptr)&&n==strlen(value);CloseHandle(f);return ok;
}
int wmain(){
    wchar_t temp[32768]{};assert(GetTempPathW(32768,temp));const fs::path parent=fs::path(temp).lexically_normal();
    const auto root=parent/(L"CKWTArchiveGuard_"+std::to_wstring(GetCurrentProcessId())+L"_"+std::to_wstring(GetTickCount64()));
    assert(!fs::exists(root));fs::create_directories(root/L"Data");fs::create_directories(root/L"CERemake"/L"backup");fs::create_directories(root/L"CERemake"/L"repacked-v3");
    const auto active=root/L"Data"/L"Fixture - Textures.ba2",stock=root/L"CERemake"/L"backup"/L"Fixture - Textures.ba2";
    const auto receipt=root/L"CERemake"/L"repacked-v3"/L"Fixture - Textures.ba2.json";
    assert(Write(active,"def")&&Write(stock,"abc")&&Write(receipt,"receipt"));
    const ManifestEntry fixture={L"Fixture - Textures.ba2","ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        "cb8379ac2098aa165029e3938a51da0bcecfc008fd6795f401178647f96c5b34", "6f32860910ca0fb2a20c7fda143666b09dbf8db5238195c90a586fb542ff0cad"};
    std::string receiptHash;{File f;assert(f.Open(receipt)&&f.Hash(receiptHash));}
    assert(receiptHash==fixture.receipt);auto entry=fixture;
    {
        Store store(&entry,1);assert(store.Initialize(root.wstring()));assert(store.Counts().first==0);
        assert(store.Resolve("Unrelated - Textures.ba2").decision==Decision::Pass);
        assert(store.Resolve("..\\CERemake\\backup\\Fixture - Textures.ba2").decision==Decision::Pass);
        const auto value=store.Resolve(".\\Fixture - Textures.ba2");assert(value.decision==Decision::Redirect);
        assert(std::string(value.target)=="..\\CERemake\\backup\\Fixture - Textures.ba2");
        assert(store.Resolve("fixture - textures.BA2").decision==Decision::Redirect);
        std::thread a([&]{assert(store.Resolve("Fixture - Textures.ba2").decision==Decision::Redirect);});
        std::thread b([&]{assert(store.Resolve("Fixture - Textures.ba2").decision==Decision::Redirect);});a.join();b.join();
        assert(store.Counts().first==1&&store.Counts().second==0);
        assert(!Write(active,"changed")&&!Write(stock,"changed")&&!Write(receipt,"changed"));
        assert(!DeleteFileW(stock.c_str()));
        assert(!MoveFileExW((root/L"CERemake"/L"backup").c_str(),(root/L"CERemake"/L"moved").c_str(),0));
        // Directory leases must not prevent ordinary new plugin/scratch saves.
        assert(Write(root/L"Data"/L"OwnedPilot.esp","owned fixture save"));
    }
    assert(Write(active,"unknown changed archive"));
    {Store store(&entry,1);assert(store.Initialize(root.wstring()));assert(store.Resolve("Fixture - Textures.ba2").decision==Decision::Refuse);
        assert(store.Resolve("Fixture - Textures.ba2").decision==Decision::Refuse);assert(store.Counts().second==1);}
    assert(Write(active,"def")&&Write(receipt,"changed receipt"));
    {Store store(&entry,1);assert(store.Initialize(root.wstring()));assert(store.Resolve("Fixture - Textures.ba2").decision==Decision::Refuse);}
    assert(Write(receipt,"receipt")&&Write(stock,"unexpected backup"));
    {Store store(&entry,1);assert(store.Initialize(root.wstring()));assert(store.Resolve("Fixture - Textures.ba2").decision==Decision::Refuse);}
    assert(Write(stock,"abc")&&Write(active,"abc")); // Recognized owner-restored stock is also safe.
    {Store store(&entry,1);assert(store.Initialize(root.wstring()));assert(store.Resolve("Fixture - Textures.ba2").decision==Decision::Redirect);}
    auto checkedParent=root.parent_path();checkedParent+=L"\\";
    assert(!_wcsicmp(checkedParent.lexically_normal().c_str(),parent.c_str())&&root.filename().wstring().rfind(L"CKWTArchiveGuard_",0)==0);
    fs::remove_all(root);
    puts("PASS: lazy exact receipt/active/stock validation, changed asset refusal, immutable aliases, no double prefix, concurrent single validation, held identity and ordinary save compatibility");return 0;
}
