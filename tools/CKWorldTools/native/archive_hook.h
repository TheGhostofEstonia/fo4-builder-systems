// Late-bootstrap redirect at the exact verified native LoadArchive boundary.
#pragma once
#include "archive_guard.h"
#include "light_runtime.h"
#include "vendor/minhook/include/MinHook.h"
#include <atomic>
#include <functional>

namespace CKWTArchives {
class Hook {
    // Win64 register ABI observed at CK+2470640; preserve all opaque arguments.
    // CKPE's caller supplies name,0,0. The native wrapper returns void and copies
    // the filename during its synchronous call. Our alias storage also remains
    // immutable for the entire CK process lifetime.
    using Load=void(*)(const char*,std::uintptr_t,std::uintptr_t,std::uintptr_t);
    inline static std::atomic<Hook*> current{nullptr};
    Load original=nullptr;Store store;std::function<void(const std::wstring&)> log,failure;
    std::atomic<bool> active{false},failed{false};
    static void Redirect(const char* filename,std::uintptr_t a,std::uintptr_t b,std::uintptr_t c){
        auto* owner=current.load(std::memory_order_acquire);if(!owner||!owner->original)return;
        Resolution result;
        try{
            result=owner->store.Resolve(filename);
            if(result.decision==Decision::Refuse){owner->failed=true;owner->failure(result.error);return;}
            if(result.decision==Decision::Redirect){
                std::wstring name;for(const auto* p=filename;*p;++p)name+=wchar_t(static_cast<unsigned char>(*p));
                owner->log(L"Stock editor archive redirect: "+name);
            }
        }catch(...){owner->failed=true;try{owner->failure(L"Stock editor archive guard failed. The requested archive was not loaded; close CK without saving this trial.");}catch(...){}return;}
        // Preserve the engine's own exception/unwind contract; guard failures
        // are handled above, but exceptions from native loading are not swallowed.
        owner->original(result.decision==Decision::Redirect?result.target:filename,a,b,c);
    }
public:
    bool Initialize(const std::wstring& game,std::function<void(const std::wstring&)> logger,std::function<void(const std::wstring&)> refused){
        if(active)return true;log=std::move(logger);failure=std::move(refused);
        auto reject=[&](){failed=true;return false;};
        if(!CKWTLighting::ExactCKFile())return reject();
        auto* entry=reinterpret_cast<unsigned char*>(GetModuleHandleW(nullptr))+0x2470640;
        // This entry is not the CKPE-patched high-level loader at ID552578.
        // Any existing detour or changed code is refused before MinHook runs.
        constexpr unsigned char expected[]={0x48,0x85,0xc9,0x0f,0x84,0xab,0,0,0,0x57,0x48,0x83,0xec,0x50,0x48,0xc7,
            0x44,0x24,0x20,0xfe,0xff,0xff,0xff,0x48,0x89,0x5c,0x24,0x60,0x48,0x89,0x74,0x24};
        if(std::memcmp(entry,expected,sizeof(expected))||!store.Initialize(game))return reject();
        const auto initialized=MH_Initialize();if(initialized!=MH_OK&&initialized!=MH_ERROR_ALREADY_INITIALIZED)return reject();
        const auto created=MH_CreateHook(entry,reinterpret_cast<LPVOID>(&Redirect),reinterpret_cast<LPVOID*>(&original));
        if(created!=MH_OK)return reject();current.store(this,std::memory_order_release);
        if(MH_EnableHook(entry)!=MH_OK){current.store(nullptr);MH_RemoveHook(entry);original=nullptr;return reject();}
        active=true;log(L"Stock editor archive guard active; 18 pinned repack receipts, validation is lazy per archive. Keep the editor-only startup archive INI aliases.");return true;
    }
    bool Ready() const{return active.load();}
    bool Failed() const{return failed.load();}
    std::pair<std::size_t,std::size_t> Counts(){return store.Counts();}
};
}
