#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "lighting_tokens.h"
#include <cassert>
#include <cstdio>

using namespace CKWTLighting;
HWND Child(HWND parent,const wchar_t* cls,UINT id,const wchar_t* text=L"1"){
    return CreateWindowExW(0,cls,text,WS_CHILD,0,0,100,20,parent,reinterpret_cast<HMENU>(UINT_PTR(id)),nullptr,nullptr);
}
std::wstring Encode(const Command& q){const auto bytes=reinterpret_cast<const unsigned char*>(&q);std::wstring hex;
    const wchar_t* digits=L"0123456789abcdef";for(std::size_t i=0;i<sizeof(q);++i){hex+=digits[bytes[i]>>4];hex+=digits[bytes[i]&15];}return hex;}
int wmain(){
    INITCOMMONCONTROLSEX controls{sizeof(controls),ICC_LISTVIEW_CLASSES};assert(InitCommonControlsEx(&controls));
    HWND main=CreateWindowW(L"STATIC",L"Owned transport test",WS_OVERLAPPED,0,0,100,100,nullptr,nullptr,nullptr,nullptr);assert(main);
    HWND light=CreateWindowW(L"#32770",L"Light: test",WS_POPUP,0,0,100,100,main,nullptr,nullptr,nullptr);assert(light);
    for(UINT id:{5500u,5058u,1032u,1031u,1117u,1109u,1033u,1110u})assert(Child(light,L"Edit",id));
    assert(Child(light,L"Button",IDOK));assert(Child(light,L"Button",IDCANCEL));
    Context context{main,GetCurrentThreadId()};Tokens tokens;assert(tokens.Begin(context,7,9));
    Command q;q.pid=GetCurrentProcessId();q.snapshot_sequence=7;q.snapshot_token=tokens.Session();q.dialog_token=tokens.Issue(light);
    q.operation=Operation::EditText;q.field=1;q.request_id=4;q.history_revision=9;wcscpy_s(q.expected,L"1");wcscpy_s(q.value,L"512");
    assert(ValidCommand(q)&&tokens.Matches(q)&&tokens.Resolve(q)==light);
    assert(Encode(q).size()==632);Command decoded;assert(DecodeCommand(Encode(q),decoded)&&decoded.dialog_token==q.dialog_token);
    assert(!DecodeCommand(Encode(q)+L"0",decoded));auto badHex=Encode(q);badHex[1]=L'z';assert(!DecodeCommand(badHex,decoded));
    auto bad=q;bad.field=5058;assert(!ValidCommand(bad));bad=q;bad.operation=Operation(99);assert(!ValidCommand(bad));
    bad=q;bad.value[64]=L'x';assert(!ValidCommand(bad));bad=q;bad.value[10]=L'x';assert(!ValidCommand(bad));
    bad=q;bad.size=0;assert(!ValidCommand(bad));bad=q;bad.version=2;assert(!ValidCommand(bad));
    bad=q;bad.pid++;assert(!tokens.Matches(bad));bad=q;bad.snapshot_sequence++;assert(!tokens.Matches(bad));
    bad=q;bad.snapshot_token++;assert(!tokens.Matches(bad));bad=q;bad.dialog_token++;assert(!tokens.Resolve(bad));
    SetWindowTextW(GetDlgItem(light,5500),L"Different record");assert(!tokens.Resolve(q));SetWindowTextW(GetDlgItem(light,5500),L"1");
    SetWindowTextW(light,L"Light: other");assert(!tokens.Resolve(q));SetWindowTextW(light,L"Light: test");assert(tokens.Resolve(q)==light);
    assert(ReplaceField(context,light,5058,L"1",L"1e3")==Status::InvalidValue); // GetDlgItemInt consumes decimal digits only
    assert(ReplaceField(context,light,5058,L"1",L"512")==Status::Ok);
    assert(UndoField(context,light,5058,L"stale")==Status::StaleValue);
    assert(Text(GetDlgItem(light,5058))==L"512");
    assert(UndoField(context,light,5058,L"512")==Status::Ok&&Text(GetDlgItem(light,5058))==L"1");
    SendMessageW(light,WM_COMMAND,MAKEWPARAM(1477,BN_CLICKED),0);assert(!tokens.Matches(q));
    assert(tokens.Begin(context,8,9));q.snapshot_sequence=8;q.snapshot_token=tokens.Session();q.dialog_token=tokens.Issue(light);assert(tokens.Resolve(q));
    DestroyWindow(light);assert(!tokens.Resolve(q));tokens.Invalidate();DestroyWindow(main);
    q.operation=Operation::UndoRecord;q.dialog_token=0;q.field=0;q.expected[0]=0;q.value[0]=0;
    // Clear the whole fixed arrays: nonzero trailing bytes are rejected too.
    memset(q.expected,0,sizeof(q.expected));memset(q.value,0,sizeof(q.value));assert(ValidCommand(q));
    q.dialog_token=1;assert(!ValidCommand(q));
    puts("PASS: fixed command codec, PID/session/dialog guards, record identity, Apply/destruction invalidation, expected-text undo and integer syntax");return 0;
}
