// Offset-free access to CK's native windows. No TESForm memory layout is assumed.
#pragma once
#include <windows.h>
#include <commctrl.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cwchar>
#include <locale.h>
#include <string>
#include <vector>

namespace CKWTLighting {
enum class Status : DWORD {
    Ok=1, WrongThread=2, InvalidHost=3, InvalidDialog=4,
    UnsupportedField=5, StaleValue=6, InvalidValue=7, NoUndo=8,
    NativeRejected=9, BufferTooSmall=10, RecordUndoUnverified=11, RollbackFailed=12
};
struct Context { HWND main{}; DWORD ui_thread{}; };
struct Field { UINT id; const wchar_t* name; bool integral; double maximum; };
inline constexpr Field Fields[] = {
    {5058,L"radius",true,4294967295.0}, {1032,L"fov",false,180.0},
    {1031,L"falloff_exponent",false,1.0e6}, {1117,L"fade",false,1.0e6},
    {1109,L"red",true,255}, {1033,L"green",true,255}, {1110,L"blue",true,255},
    {1156,L"volumetric_intensity",false,1.0e6}, {5384,L"near_clip",false,1.0e7}
};

inline std::wstring Text(HWND window, int limit=4096) {
    int length=GetWindowTextLengthW(window);
    if(length<0||length>limit)return {};
    std::wstring value(static_cast<std::size_t>(length)+1,L'\0');
    value.resize(GetWindowTextW(window,value.data(),length+1));return value;
}
inline bool ClassIs(HWND window,const wchar_t* expected) {
    wchar_t value[128]{};return GetClassNameW(window,value,128)&&_wcsicmp(value,expected)==0;
}
inline bool SameThread(const Context& context, HWND window) {
    DWORD pid{};return window&&GetWindowThreadProcessId(window,&pid)==context.ui_thread&&pid==GetCurrentProcessId();
}
inline Status Check(const Context& context) {
    if(GetCurrentThreadId()!=context.ui_thread)return Status::WrongThread;
    return SameThread(context,context.main)?Status::Ok:Status::InvalidHost;
}
inline bool Owned(const Context& context,HWND window) {
    if(!SameThread(context,window))return false;
    if(window==context.main||IsChild(context.main,window))return true;
    // CKPE can float panes. Walk owners, never trust an unrelated same-process dialog.
    HWND root=GetAncestor(window,GA_ROOT);
    for(int i=0;root&&i<32;++i){if(root==context.main)return true;root=GetWindow(root,GW_OWNER);}
    return false;
}
inline bool TitleStarts(HWND window,const wchar_t* prefix) {
    const auto text=Text(window);const auto n=wcslen(prefix);
    return text.size()>=n&&_wcsnicmp(text.c_str(),prefix,n)==0&&
        (text.size()==n||text[n]==L':'||text[n]==L' ');
}
inline bool LightDialog(const Context& context,HWND dialog) {
    if(!Owned(context,dialog)||!ClassIs(dialog,L"#32770")||!TitleStarts(dialog,L"Light"))return false;
    // Fingerprint from resource 156 of the verified CK binary; no pointer offsets.
    for(UINT id:{5500u,5058u,1032u,1031u,1117u,1109u,1033u,1110u})
        if(!ClassIs(GetDlgItem(dialog,id),L"Edit"))return false;
    return ClassIs(GetDlgItem(dialog,IDOK),L"Button")&&ClassIs(GetDlgItem(dialog,IDCANCEL),L"Button");
}
inline bool ReferenceDialog(const Context& context,HWND dialog) {
    return Owned(context,dialog)&&ClassIs(dialog,L"#32770")&&TitleStarts(dialog,L"Reference")&&
        ClassIs(GetDlgItem(dialog,5500),L"Edit")&&ClassIs(GetDlgItem(dialog,1585),L"Static")&&
        ClassIs(GetDlgItem(dialog,1584),L"Static");
}
inline bool CellView(const Context& context,HWND dialog) {
    return Owned(context,dialog)&&TitleStarts(dialog,L"Cell View")&&
        ClassIs(GetDlgItem(dialog,1155),WC_LISTVIEWW)&&ClassIs(GetDlgItem(dialog,1156),WC_LISTVIEWW);
}
inline const Field* FindField(UINT id) {
    for(const auto& field:Fields)if(field.id==id)return &field;return nullptr;
}
inline bool Numeric(const Field& field,const std::wstring& value) {
    if(value.empty()||value.size()>64)return false;
    if(field.integral&&std::any_of(value.begin(),value.end(),[](wchar_t c){return c<L'0'||c>L'9';}))return false;
    wchar_t* end{};const auto locale=_create_locale(LC_NUMERIC,"C");
    if(!locale)return false;
    const double number=_wcstod_l(value.c_str(),&end,locale);_free_locale(locale);
    return end!=value.c_str()&&*end==L'\0'&&std::isfinite(number)&&number>=0&&number<=field.maximum&&
        (!field.integral||std::trunc(number)==number);
}
inline Status ReplaceField(const Context& context,HWND dialog,UINT id,
                           const std::wstring& expected,const std::wstring& replacement) {
    if(const auto status=Check(context);status!=Status::Ok)return status;
    if(!LightDialog(context,dialog))return Status::InvalidDialog;
    const auto* field=FindField(id);if(!field)return Status::UnsupportedField;
    HWND edit=GetDlgItem(dialog,id);
    if(!ClassIs(edit,L"Edit")||!IsWindowEnabled(edit)||(GetWindowLongPtrW(edit,GWL_STYLE)&ES_READONLY))return Status::UnsupportedField;
    if(Text(edit)!=expected)return Status::StaleValue;
    if(!Numeric(*field,replacement))return Status::InvalidValue;
    if(expected==replacement)return Status::Ok;
    // Real Win32 edit undo, scoped only to this still-open native field. WM_SETTEXT
    // would clear that undo buffer. CK alone owns OK/Apply and record commit.
    SendMessageW(edit,EM_SETSEL,0,-1);
    SendMessageW(edit,EM_REPLACESEL,TRUE,reinterpret_cast<LPARAM>(replacement.c_str()));
    return Text(edit)==replacement?Status::Ok:Status::NativeRejected;
}
inline Status UndoField(const Context& context,HWND dialog,UINT id,const std::wstring& expected) {
    if(const auto status=Check(context);status!=Status::Ok)return status;
    if(!LightDialog(context,dialog))return Status::InvalidDialog;
    if(!FindField(id))return Status::UnsupportedField;
    HWND edit=GetDlgItem(dialog,id);
    if(!ClassIs(edit,L"Edit")||!IsWindowEnabled(edit)||(GetWindowLongPtrW(edit,GWL_STYLE)&ES_READONLY))return Status::UnsupportedField;
    if(Text(edit)!=expected)return Status::StaleValue;
    if(!SendMessageW(edit,EM_CANUNDO,0,0))return Status::NoUndo;
    return SendMessageW(edit,EM_UNDO,0,0)?Status::Ok:Status::NativeRejected;
}
inline std::wstring Quote(const std::wstring& value) {
    std::wstring result=L"\"";
    for(wchar_t c:value){switch(c){case L'"':result+=L"\\\"";break;case L'\\':result+=L"\\\\";break;
        case L'\n':result+=L"\\n";break;case L'\r':result+=L"\\r";break;case L'\t':result+=L"\\t";break;
        default:if(c<32){wchar_t escaped[8]{};swprintf_s(escaped,L"\\u%04x",unsigned(c));result+=escaped;}else result+=c;}}
    return result+L'"';
}
struct Windows { const Context* context; std::vector<HWND> values; };
inline BOOL CALLBACK FindWindow(HWND window,LPARAM parameter) {
    auto& found=*reinterpret_cast<Windows*>(parameter);
    if(Owned(*found.context,window)&&std::find(found.values.begin(),found.values.end(),window)==found.values.end())found.values.push_back(window);
    return TRUE;
}
inline std::wstring SelectedRows(HWND list) {
    HWND header=ListView_GetHeader(list);int columns=Header_GetItemCount(header);
    columns=std::clamp(columns,0,32);std::wstring result=L"[";int row=-1,count=0;
    while((row=ListView_GetNextItem(list,row,LVNI_SELECTED))!=-1&&count<128){
        if(count++)result+=L",";result+=L"{";
        for(int column=0;column<columns;++column){
            wchar_t title[256]{},value[2048]{};HDITEMW item{};item.mask=HDI_TEXT;item.pszText=title;item.cchTextMax=256;
            SendMessageW(header,HDM_GETITEMW,column,reinterpret_cast<LPARAM>(&item));
            LVITEMW cell{};cell.iSubItem=column;cell.pszText=value;cell.cchTextMax=2048;
            SendMessageW(list,LVM_GETITEMTEXTW,row,reinterpret_cast<LPARAM>(&cell));
            if(column)result+=L",";result+=Quote(title)+L":"+Quote(value);
        }
        result+=L"}";
    }
    return result+L"]";
}
using TokenIssuer=std::uint64_t(*)(HWND,void*);
inline Status Snapshot(const Context& context,std::wstring& json,bool nativeHistory=false,TokenIssuer issue=nullptr,void* tokenContext=nullptr) {
    if(const auto status=Check(context);status!=Status::Ok)return status;
    Windows found{&context,{}};EnumThreadWindows(context.ui_thread,FindWindow,reinterpret_cast<LPARAM>(&found));
    // Enumerate a copy: the callback adds child handles to the result.
    const auto roots=found.values;for(HWND root:roots)EnumChildWindows(root,FindWindow,reinterpret_cast<LPARAM>(&found));
    json=L"{\"version\":1,\"selection_source\":\"native_cell_view_rows\",\"unsaved_source\":\"open_native_dialog_controls\","
         L"\"record_commit_enabled\":"+std::wstring(nativeHistory?L"true":L"false")+
         L",\"record_undo_verified\":false,\"selection_row_limit\":128,"
         L"\"selection_column_limit\":32,\"selection_cell_text_limit\":2047,\"dialogs\":[";
    int count=0;
    for(HWND dialog:found.values){
        const bool light=LightDialog(context,dialog),reference=ReferenceDialog(context,dialog),cell=CellView(context,dialog);
        if(!light&&!reference&&!cell)continue;if(count++)json+=L",";
        const auto token=light&&issue?issue(dialog,tokenContext):0;
        wchar_t tokenText[17]{};swprintf_s(tokenText,L"%016llx",static_cast<unsigned long long>(token));
        json+=L"{\"dialog_token\":"+Quote(tokenText)+L",\"title\":"+Quote(Text(dialog));
        if(light){json+=L",\"kind\":\"light\",\"editor_id\":"+Quote(Text(GetDlgItem(dialog,5500)))+L",\"fields\":{";int n=0;
            for(const auto& field:Fields){if(n++)json+=L",";json+=Quote(field.name)+L":"+Quote(Text(GetDlgItem(dialog,field.id)));}json+=L"}";
            json+=L",\"editable_fields\":{";n=0;
            for(const auto& field:Fields){HWND edit=GetDlgItem(dialog,field.id);if(n++)json+=L",";json+=Quote(field.name)+L":"+
                (ClassIs(edit,L"Edit")&&IsWindowEnabled(edit)&&!(GetWindowLongPtrW(edit,GWL_STYLE)&ES_READONLY)?L"true":L"false");}
            json+=L"},\"undo_fields\":{";n=0;
            for(const auto& field:Fields){if(n++)json+=L",";json+=Quote(field.name)+L":"+(SendMessageW(GetDlgItem(dialog,field.id),EM_CANUNDO,0,0)?L"true":L"false");}json+=L"}";}
        if(reference)json+=L",\"kind\":\"reference\",\"editor_id\":"+Quote(Text(GetDlgItem(dialog,5500)))+
            L",\"reference_id\":"+Quote(Text(GetDlgItem(dialog,1585)))+L",\"base\":"+Quote(Text(GetDlgItem(dialog,1584)));
        if(cell){HWND list=GetDlgItem(dialog,1156);json+=L",\"kind\":\"cell_view\",\"selected_rows\":"+SelectedRows(list)+
            L",\"selection_truncated\":"+(ListView_GetSelectedCount(list)>128||Header_GetItemCount(ListView_GetHeader(list))>32?L"true":L"false");}
        json+=L"}";
    }
    json+=L"]}";return Status::Ok;
}
inline bool NativeMenu(HMENU menu,UINT command,bool redo) {
    if(!menu)return false;
    for(int i=0;i<GetMenuItemCount(menu);++i){
        if(auto child=GetSubMenu(menu,i);child&&NativeMenu(child,command,redo))return true;
        if(GetMenuItemID(menu,i)!=command)continue;
        wchar_t text[256]{};GetMenuStringW(menu,command,text,256,MF_BYCOMMAND);
        std::wstring label=text;label.erase(std::remove(label.begin(),label.end(),L'&'),label.end());
        const wchar_t* expected=redo?L"Redo":L"Undo";const auto n=wcslen(expected);
        if(label.size()<n||_wcsnicmp(label.c_str(),expected,n)!=0)return false;
        const auto state=GetMenuState(menu,command,MF_BYCOMMAND);
        return state!=UINT(-1)&&!(state&(MF_DISABLED|MF_GRAYED));
    }
    return false;
}
inline Status DispatchNativeUndo(const Context& context,bool redo) {
    if(const auto status=Check(context);status!=Status::Ok)return status;
    const UINT command=redo?40842:40841; // CK main resource 419, not Undo Check Out.
    if(!IsWindowEnabled(context.main))return Status::NativeRejected;
    SendMessageW(context.main,WM_INITMENU,reinterpret_cast<WPARAM>(GetMenu(context.main)),0);
    if(!NativeMenu(GetMenu(context.main),command,redo))return Status::NoUndo;
    SendMessageW(context.main,WM_COMMAND,MAKEWPARAM(command,0),0);return Status::Ok;
}
} // namespace CKWTLighting
