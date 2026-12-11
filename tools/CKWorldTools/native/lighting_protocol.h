#pragma once
#include <windows.h>
#include <cstdint>
#include <cstring>
#include <string>

namespace CKWTLighting {
enum class Operation:std::uint32_t {EditText=1,UndoText=2,UndoRecord=3,RedoRecord=4};
#pragma pack(push,1)
struct Command {
    std::uint32_t size=sizeof(Command),version=1,pid{},snapshot_sequence{};
    std::uint64_t snapshot_token{},dialog_token{};
    Operation operation{};std::uint32_t field{};
    std::uint64_t history_revision{},request_id{};
    wchar_t expected[65]{},value[65]{};
};
#pragma pack(pop)
static_assert(sizeof(wchar_t)==2&&sizeof(Command)==316);
inline bool CanonicalText(const wchar_t (&text)[65]){
    bool ended=false;for(wchar_t c:text){if(!c)ended=true;else if(ended)return false;}return ended;
}
inline bool ValidCommand(const Command& q){
    if(q.size!=sizeof(q)||q.version!=1||!q.pid||!q.snapshot_sequence||!q.snapshot_token||!q.request_id||
       !CanonicalText(q.expected)||!CanonicalText(q.value))return false;
    switch(q.operation){
        case Operation::EditText:return q.dialog_token&&q.field>=1&&q.field<=9;
        case Operation::UndoText:return q.dialog_token&&q.field>=1&&q.field<=9&&!q.value[0];
        case Operation::UndoRecord:case Operation::RedoRecord:
            return !q.dialog_token&&!q.field&&!q.expected[0]&&!q.value[0];
        default:return false;
    }
}
inline int HexDigit(wchar_t c){if(c>=L'0'&&c<=L'9')return c-L'0';if(c>=L'a'&&c<=L'f')return c-L'a'+10;
    if(c>=L'A'&&c<=L'F')return c-L'A'+10;return -1;}
inline bool DecodeCommand(const std::wstring& hex,Command& result){
    if(hex.size()!=sizeof(Command)*2)return false;auto bytes=reinterpret_cast<unsigned char*>(&result);
    for(std::size_t i=0;i<sizeof(Command);++i){const int a=HexDigit(hex[i*2]),b=HexDigit(hex[i*2+1]);
        if(a<0||b<0)return false;bytes[i]=static_cast<unsigned char>((a<<4)|b);}
    return ValidCommand(result);
}
inline std::wstring HexToken(std::uint64_t token){wchar_t text[17]{};swprintf_s(text,L"%016llx",static_cast<unsigned long long>(token));return text;}
}
