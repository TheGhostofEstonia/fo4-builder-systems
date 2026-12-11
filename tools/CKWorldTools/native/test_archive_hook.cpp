#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "archive_hook.h"
#include <cassert>
#include <cstdio>

using Load=std::uintptr_t(*)(const char*,std::uintptr_t,std::uintptr_t,std::uintptr_t);
__declspec(noinline) std::uintptr_t OwnedLoad(const char* name,std::uintptr_t a,std::uintptr_t b,std::uintptr_t c){
    volatile std::uintptr_t total=0;for(const char* p=name;*p;++p)total+=static_cast<unsigned char>(*p);return total+a*3+b*5+c*7;}
Load original=nullptr;int calls=0;
std::uintptr_t RedirectOwned(const char* name,std::uintptr_t a,std::uintptr_t b,std::uintptr_t c){++calls;return original(name,a,b,c)+1000;}
int main(){
    // Exercises upstream relocation/trampoline and all four ABI arguments on an
    // owned function only. It never installs a hook in CK or another process.
    Load volatile invoke=&OwnedLoad;const auto before=invoke("Owned fixture",11,17,23);
    assert(MH_Initialize()==MH_OK);
    assert(MH_CreateHook(reinterpret_cast<void*>(&OwnedLoad),reinterpret_cast<void*>(&RedirectOwned),reinterpret_cast<void**>(&original))==MH_OK);
    assert(MH_EnableHook(reinterpret_cast<void*>(&OwnedLoad))==MH_OK);
    assert(invoke("Owned fixture",11,17,23)==before+1000&&calls==1);
    assert(original("Owned fixture",11,17,23)==before);
    assert(MH_DisableHook(reinterpret_cast<void*>(&OwnedLoad))==MH_OK);
    assert(invoke("Owned fixture",11,17,23)==before&&calls==1);
    assert(MH_RemoveHook(reinterpret_cast<void*>(&OwnedLoad))==MH_OK&&MH_Uninitialize()==MH_OK);
    // Native LoadArchive starts with this exact nine-byte test/near-JE sequence.
    // Exercise that relocation and both branches on isolated executable memory.
    auto* memory=static_cast<unsigned char*>(VirtualAlloc(nullptr,256,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE));assert(memory);
    const unsigned char prefix[]={0x48,0x85,0xc9,0x0f,0x84,0xab,0,0,0};memcpy(memory,prefix,sizeof(prefix));
    const unsigned char body[]={0x48,0x89,0xd0,0x4c,0x01,0xc0,0x4c,0x01,0xc8,0xc3};memcpy(memory+9,body,sizeof(body));
    const unsigned char empty[]={0x31,0xc0,0xc3};memcpy(memory+0xb4,empty,sizeof(empty));DWORD old{};
    assert(VirtualProtect(memory,256,PAGE_EXECUTE_READ,&old));FlushInstructionCache(GetCurrentProcess(),memory,256);
    Load volatile nearBranch=reinterpret_cast<Load>(memory);assert(nearBranch(nullptr,11,17,23)==0&&nearBranch("owned",11,17,23)==51);
    assert(MH_Initialize()==MH_OK&&MH_CreateHook(memory,reinterpret_cast<void*>(&RedirectOwned),reinterpret_cast<void**>(&original))==MH_OK&&MH_EnableHook(memory)==MH_OK);
    assert(nearBranch(nullptr,11,17,23)==1000&&nearBranch("owned",11,17,23)==1051);
    assert(MH_DisableHook(memory)==MH_OK&&MH_RemoveHook(memory)==MH_OK&&MH_Uninitialize()==MH_OK);
    assert(!memcmp(memory,prefix,sizeof(prefix)));assert(VirtualFree(memory,0,MEM_RELEASE));
    CKWTArchives::Hook guarded;
    assert(!guarded.Initialize(L"C:\\unused",[](const std::wstring&){},[](const std::wstring&){}));
    assert(!guarded.Ready());
    puts("PASS: MinHook owned-function ABI/trampoline/restore, exact native-prefix near-branch relocation, null/non-null paths; wrong host rejects activation");return 0;
}
