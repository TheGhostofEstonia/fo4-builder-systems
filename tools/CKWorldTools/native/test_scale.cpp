// Scale clamp locator and patch tests: unique match, wildcard displacement,
// missing minimum, ambiguity, already-patched bytes, protection restoration.
#include "scale_patch.h"
#include <cassert>
#include <cstdio>
#include <vector>

// A code block with the minimum load, filler and the clamp at a chosen offset.
static std::vector<unsigned char> Block(std::size_t clampAt,std::uint32_t displacement,bool withMinimum=true) {
    std::vector<unsigned char> code(clampAt+256,0xCC);
    if(withMinimum)std::copy(CKWTScale::Minimum.begin(),CKWTScale::Minimum.end(),code.begin()+clampAt-0x2A);
    for(std::size_t i=0;i<CKWTScale::Clamp.size();++i)
        code[clampAt+i]=static_cast<unsigned char>(CKWTScale::Clamp[i]==CKWTScale::Any?0:CKWTScale::Clamp[i]);
    std::memcpy(&code[clampAt+28],&displacement,4);
    return code;
}

int main() {
    using namespace CKWTScale;
    // Found at any offset and with any store displacement (a different editor build).
    auto a=Block(0x1000,0x118);assert(Locate(a.data(),a.size())==0x1000);
    auto b=Block(0x2345,0x130);assert(Locate(b.data(),b.size())==0x2345);
    // Refused without the minimum load nearby.
    auto c=Block(0x1000,0x118,false);assert(Locate(c.data(),c.size())==NotFound);
    // Refused when a surrounding opcode differs.
    auto d=Block(0x1000,0x118);d[0x1000+25]^=1;assert(Locate(d.data(),d.size())==NotFound);
    // Refused when the pattern is ambiguous.
    auto e=Block(0x1000,0x118);auto f=Block(0x800,0x118);e.insert(e.end(),f.begin(),f.end());
    assert(Locate(e.data(),e.size())==NotFound);
    // Already patched bytes no longer match.
    auto g=Block(0x1000,0x118);std::memcpy(&g[0x1001],&Maximum,4);assert(Locate(g.data(),g.size())==NotFound);
#ifdef _WIN32
    // Patch writes 10000 and restores read-only protection.
    auto memory=static_cast<unsigned char*>(VirtualAlloc(nullptr,a.size(),MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE));
    assert(memory);std::memcpy(memory,a.data(),a.size());
    DWORD previous{};assert(VirtualProtect(memory,a.size(),PAGE_READONLY,&previous));
    auto log=[](const std::wstring&){};
    assert(PatchAt(memory+0x1000,log));
    std::uint32_t immediate{};std::memcpy(&immediate,memory+0x1001,4);assert(immediate==Maximum);
    MEMORY_BASIC_INFORMATION protection{};VirtualQuery(memory+0x1000,&protection,sizeof(protection));assert(protection.Protect==PAGE_READONLY);
    assert(Locate(memory,a.size())==NotFound);
    VirtualFree(memory,0,MEM_RELEASE);
#endif
    puts("PASS: unique match, wildcard displacement, minimum guard, opcode guard, ambiguity, repeat rejection, protection");
}
