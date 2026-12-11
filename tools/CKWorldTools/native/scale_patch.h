#pragma once
#include <windows.h>
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string>

// Reference scale clamp patch, located by byte pattern instead of a fixed address.
//
// The Creation Kit clamps a reference's scale (stored in hundredths) to 1..1000.
// The clamp is found by its instruction sequence in the editor's executable
// sections, so a CK update that leaves this function unchanged keeps working,
// and one that changes it is refused without touching memory.
namespace CKWTScale {
constexpr int Any=-1; // wildcard byte

// mov eax,1000 / cmp cx,ax / jbe +5 / movzx ecx,ax / jmp +10 /
// cmp cx,r12w / jae +4 / movzx ecx,r12w / mov [rbx+disp32],cx
// The store displacement is a wildcard: it is a field offset that can move
// between editor builds without changing the clamp itself.
constexpr std::array<int,32> Clamp={
    0xB8,0xE8,0x03,0x00,0x00,0x66,0x3B,0xC8,0x76,0x05,0x0F,0xB7,0xC8,0xEB,0x0A,
    0x66,0x41,0x3B,0xCC,0x73,0x04,0x41,0x0F,0xB7,0xCC,0x66,0x89,0x8B,Any,Any,Any,Any};
// mov r12d,1: the minimum of one hundredth, loaded shortly before the clamp.
constexpr std::array<int,6> Minimum={0x41,0xBC,0x01,0x00,0x00,0x00};
constexpr std::size_t MinimumWindow=0x100;  // how far before the clamp the minimum may sit
constexpr std::uint32_t Original=1000, Maximum=10000; // hundredths: 10x and 100x
constexpr std::size_t NotFound=static_cast<std::size_t>(-1);

// Offset of the only match of pattern in data, or NotFound when there are none or several.
template<std::size_t N>
std::size_t FindUnique(const unsigned char* data,std::size_t size,const std::array<int,N>& pattern) {
    std::size_t found=NotFound;
    for(std::size_t i=0;i+N<=size;++i) {
        std::size_t k=0;
        while(k<N&&(pattern[k]==Any||data[i+k]==pattern[k]))++k;
        if(k<N)continue;
        if(found!=NotFound)return NotFound; // ambiguous: refuse rather than guess
        found=i;
    }
    return found;
}

// True when the minimum load appears in the window just before the clamp.
inline bool MinimumBefore(const unsigned char* data,std::size_t clamp) {
    std::size_t start=clamp>MinimumWindow?clamp-MinimumWindow:0;
    for(std::size_t i=start;i+Minimum.size()<=clamp;++i)
        if(std::equal(Minimum.begin(),Minimum.end(),data+i,[](int p,unsigned char b){return p==b;}))return true;
    return false;
}

// Locate the clamp in one block of code. Returns its offset within data or NotFound.
inline std::size_t Locate(const unsigned char* data,std::size_t size) {
    std::size_t clamp=FindUnique(data,size,Clamp);
    if(clamp==NotFound||!MinimumBefore(data,clamp))return NotFound;
    return clamp;
}

// Write the new maximum into the clamp's immediate, restoring page protection.
template<class Logger> bool PatchAt(unsigned char* site,Logger log) {
    DWORD old{};
    if(!VirtualProtect(site+1,sizeof(Maximum),PAGE_EXECUTE_READWRITE,&old)) {
        log(L"Scale patch could not change page protection.");return false;
    }
    std::memcpy(site+1,&Maximum,sizeof(Maximum));
    FlushInstructionCache(GetCurrentProcess(),site,Clamp.size());
    DWORD ignored{};
    if(!VirtualProtect(site+1,sizeof(Maximum),old,&ignored)) {
        std::memcpy(site+1,&Original,sizeof(Original));
        FlushInstructionCache(GetCurrentProcess(),site,Clamp.size());
        VirtualProtect(site+1,sizeof(Maximum),old,&ignored);
        log(L"Scale protection restoration failed; patch rolled back.");return false;
    }
    return true;
}

// Search every executable section of the module at base; patch only a single unambiguous match.
template<class Logger> bool Apply(unsigned char* base,Logger log) {
    auto dos=reinterpret_cast<IMAGE_DOS_HEADER*>(base);
    auto nt=reinterpret_cast<IMAGE_NT_HEADERS*>(base+dos->e_lfanew);
    auto section=IMAGE_FIRST_SECTION(nt);
    unsigned char* site=nullptr;int matches=0;
    for(WORD i=0;i<nt->FileHeader.NumberOfSections;++i,++section) {
        if(!(section->Characteristics&IMAGE_SCN_MEM_EXECUTE))continue;
        auto start=base+section->VirtualAddress;
        auto offset=Locate(start,section->Misc.VirtualSize);
        if(offset!=NotFound){site=start+offset;++matches;}
    }
    if(matches!=1) {
        log(matches?L"Scale clamp pattern found in several sections; native scale limits retained.":
                    L"Scale clamp pattern not found in this editor build; native scale limits retained.");
        return false;
    }
    if(!PatchAt(site,log))return false;
    wchar_t rva[32]{};swprintf_s(rva,L"%llX",static_cast<unsigned long long>(site-base));
    log(std::wstring(L"Reference scale clamp expanded to 0.01-100 at RVA ")+rva+L" (1000 -> 10000 hundredths).");
    return true;
}
}
template<class Logger> bool InstallScalePatch(Logger log) {
    return CKWTScale::Apply(reinterpret_cast<unsigned char*>(GetModuleHandleW(nullptr)),log);
}
