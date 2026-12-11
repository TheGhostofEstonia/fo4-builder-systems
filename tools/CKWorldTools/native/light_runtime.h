// Exact CK 1.11.137 native temporary-clone path. Default disabled by configuration.
// Addresses/slots come from current-ck-targets.json and focused decompilation.
#pragma once
#include "light_history.h"
#include <bcrypt.h>
#include <array>
#include <atomic>
#include <cstring>
#include "editor_identity.h"

namespace CKWTLighting {
using CKWTNative::ExactCKFile;
class CurrentCKLightEngine final:public LightEngineAPI {
    unsigned char* base{};std::atomic<bool> active{false};
    template<class Fn> Fn function(std::uintptr_t rva) const{return reinterpret_cast<Fn>(base+rva);}
    static bool readable(const void* pointer,std::size_t bytes){
        MEMORY_BASIC_INFORMATION info{};if(!pointer||!VirtualQuery(pointer,&info,sizeof(info))||info.State!=MEM_COMMIT||
            info.Protect&(PAGE_GUARD|PAGE_NOACCESS))return false;
        const auto start=reinterpret_cast<std::uintptr_t>(pointer),end=reinterpret_cast<std::uintptr_t>(info.BaseAddress)+info.RegionSize;
        return start<=end&&bytes<=end-start;
    }
public:
    bool Initialize(){
        active=false;if(!ExactCKFile())return false;base=reinterpret_cast<unsigned char*>(GetModuleHandleW(nullptr));
        // Exact prologues defend against native hooks/version drift despite an unchanged disk image.
        struct Guard{std::uintptr_t rva;std::array<unsigned char,8> bytes;};
        const Guard guards[]={
            {0x865b10,{0x48,0x89,0x5c,0x24,0x08,0x57,0x48,0x83}},
            {0x8bec10,{0x40,0x53,0x48,0x83,0xec,0x20,0x48,0x8b}},
            {0xc4d140,{0x48,0x89,0x5c,0x24,0x08,0x48,0x89,0x6c}},
            {0xc4d560,{0x48,0x89,0x5c,0x24,0x08,0x48,0x89,0x74}},
            {0xc4d6c0,{0x48,0x89,0x5c,0x24,0x08,0x57,0x48,0x83}},
            {0x8c16a0,{0x40,0x53,0x57,0x48,0x83,0xec,0x28,0x8b}},
            {0xc4dbf0,{0x48,0x8b,0xc4,0x55,0x56,0x48,0x8d,0x68}},
            {0x712ba0,{0x48,0x83,0xec,0x28,0xba,0xeb,0xff,0xff}},
            {0x8bdd20,{0x89,0x4c,0x24,0x08,0x53,0x48,0x83,0xec}}};
        for(const auto& guard:guards)if(std::memcmp(base+guard.rva,guard.bytes.data(),guard.bytes.size()))return false;
        const std::pair<std::uintptr_t,std::uintptr_t> slots[]={{0,0x95340},{0x1a0,0x73b46},
            {0x210,0x33050},{0x218,0x1bcf7},{0x2c8,0x3c6a5},{0x420,0xfe16}};
        for(const auto& slot:slots)if(*reinterpret_cast<void**>(base+0x307efc0+slot.first)!=base+slot.second)return false;
        active=true;return true;
    }
    bool Ready() const{return active.load(std::memory_order_acquire);}
    void Disable(){active.store(false,std::memory_order_release);}
    bool valid(void* form) const override{
        return active&&readable(form,0x28)&&*reinterpret_cast<void**>(form)==base+0x307efc0;
    }
    std::uint32_t id(void* form) const override{
        // Exact current binary's generic form dialog reads FormID at +0x14.
        std::uint32_t value{};if(valid(form))std::memcpy(&value,static_cast<unsigned char*>(form)+0x14,4);return value;
    }
    void* lookup(std::uint32_t value) const override{
        return active&&value?function<void*(*)(std::uint32_t)>(0x8bdd20)(value):nullptr;
    }
    void* original(HWND dialog) const override{
        return active?function<void*(*)(HWND)>(0x712ba0)(dialog):nullptr;
    }
    void* clone(void* form) override{
        if(!valid(form))return nullptr;
        // Use the exact type byte the native EditFormToWindow reads; do not
        // confuse decimal RTTI template type numbers with hexadecimal values.
        const auto type=*(static_cast<const unsigned char*>(form)+0x26);
        void* result=function<void*(*)(std::uint32_t)>(0x865b10)(type);
        if(!result)return nullptr;
        if(!valid(result)){active=false;return nullptr;} // do not invoke an unknown destructor
        function<void(*)(void*)>(0x8bec10)(result);
        copy(result,form);
        if(!equal(result,form)){destroy(result);return nullptr;}return result;
    }
    void destroy(void* form) override{if(valid(form))function<void*(*)(void*,std::uint32_t)>(0xc4d140)(form,1);}
    bool equal(void* a,void* b) const override{
        return valid(a)&&valid(b)&&!function<bool(*)(void*,void*)>(0xc4d6c0)(a,b);
    }
    bool writable(void* form) override{return valid(form)&&function<bool(*)(void*)>(0x8c16a0)(form);}
    void copy(void* target,void* source) override{
        if(valid(target)&&valid(source))function<void(*)(void*,void*)>(0xc4d560)(target,source);
    }
    void refresh(void* form) override{if(valid(form))function<void(*)(void*)>(0xc4dbf0)(form);}
};
}
