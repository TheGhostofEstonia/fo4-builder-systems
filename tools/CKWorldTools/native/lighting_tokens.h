#pragma once
#include "lighting_bridge.h"
#include "lighting_protocol.h"
#include <bcrypt.h>
#include <unordered_map>

namespace CKWTLighting {
class Tokens {
    struct Entry {HWND window;std::wstring title,editor;};
    Context context{};DWORD pid{},sequence{};std::uint64_t token{},revision{};
    std::unordered_map<std::uint64_t,Entry> entries;
    static constexpr UINT_PTR SubclassId=0x434b5705;
    static std::uint64_t Random(){std::uint64_t value{};
        return BCryptGenRandom(nullptr,reinterpret_cast<PUCHAR>(&value),sizeof(value),BCRYPT_USE_SYSTEM_PREFERRED_RNG)>=0?value:0;}
    static LRESULT CALLBACK Observe(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR data){
        auto* owner=reinterpret_cast<Tokens*>(data);
        if(m==WM_NCDESTROY){owner->Forget(h);RemoveWindowSubclass(h,Observe,id);}
        if(m==WM_COMMAND&&HIWORD(w)==BN_CLICKED&&(LOWORD(w)==IDOK||LOWORD(w)==1477))owner->Invalidate();
        return DefSubclassProc(h,m,w,l);
    }
public:
    void Invalidate(){entries.clear();token=0;sequence=0;}
    bool Begin(const Context& value,DWORD snapshot,std::uint64_t history){
        Invalidate();if(Check(value)!=Status::Ok)return false;context=value;pid=GetCurrentProcessId();sequence=snapshot;
        revision=history;token=Random();return token!=0;
    }
    void Forget(HWND h){for(auto i=entries.begin();i!=entries.end();)if(i->second.window==h)i=entries.erase(i);else ++i;}
    std::uint64_t Session() const{return token;}
    std::uint64_t Revision() const{return revision;}
    std::uint64_t Issue(HWND h){
        if(!token||entries.size()>=128||!LightDialog(context,h))return 0;
        for(const auto& entry:entries)if(entry.second.window==h)return entry.first;
        std::uint64_t id=Random();if(!id||entries.count(id))return 0;
        if(!SetWindowSubclass(h,Observe,SubclassId,reinterpret_cast<DWORD_PTR>(this)))return 0;
        entries.emplace(id,Entry{h,Text(h),Text(GetDlgItem(h,5500))});return id;
    }
    bool Matches(const Command& q) const{
        return ValidCommand(q)&&q.pid==pid&&q.snapshot_sequence==sequence&&q.snapshot_token==token&&token&&Check(context)==Status::Ok;
    }
    HWND Resolve(const Command& q) const{
        if(!Matches(q))return nullptr;auto i=entries.find(q.dialog_token);if(i==entries.end())return nullptr;
        const auto& entry=i->second;
        return LightDialog(context,entry.window)&&Text(entry.window)==entry.title&&Text(GetDlgItem(entry.window,5500))==entry.editor?entry.window:nullptr;
    }
    static std::uint64_t Issuer(HWND h,void* data){return static_cast<Tokens*>(data)->Issue(h);}
};
}
