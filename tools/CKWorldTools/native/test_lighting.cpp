#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <commctrl.h>
#include <cassert>
#include <cstdio>
#include <thread>
#include "lighting_bridge.h"

using namespace CKWTLighting;
int Commands=0;
LRESULT CALLBACK Host(HWND window,UINT message,WPARAM w,LPARAM l){
    if(message==WM_COMMAND&&LOWORD(w)==40841){++Commands;return 0;}
    return DefWindowProcW(window,message,w,l);
}
HWND Child(HWND parent,const wchar_t* cls,UINT id,const wchar_t* text=L"",DWORD extra=0){
    return CreateWindowExW(0,cls,text,WS_CHILD|WS_VISIBLE|extra,0,0,100,20,parent,
                           reinterpret_cast<HMENU>(static_cast<UINT_PTR>(id)),GetModuleHandleW(nullptr),nullptr);
}
int wmain(){
    INITCOMMONCONTROLSEX controls{sizeof(controls),ICC_LISTVIEW_CLASSES};assert(InitCommonControlsEx(&controls));
    WNDCLASSW cls{};cls.lpszClassName=L"CKWT Lighting Test Host";cls.lpfnWndProc=Host;cls.hInstance=GetModuleHandleW(nullptr);
    assert(RegisterClassW(&cls));
    HWND main=CreateWindowW(cls.lpszClassName,L"Owned synthetic native tests",WS_OVERLAPPED,0,0,100,100,nullptr,nullptr,cls.hInstance,nullptr);
    assert(main);Context context{main,GetCurrentThreadId()};
    HWND light=CreateWindowW(L"#32770",L"Light",WS_POPUP,0,0,100,100,main,nullptr,cls.hInstance,nullptr);assert(light);
    for(UINT id:{5500u,5058u,1032u,1031u,1117u,1109u,1033u,1110u})assert(Child(light,L"Edit",id,id==5058?L"256":L"1"));
    assert(Child(light,L"Button",IDOK,L"OK"));assert(Child(light,L"Button",IDCANCEL,L"Cancel"));
    assert(LightDialog(context,light));
    assert(ReplaceField(context,light,5058,L"256",L"512")==Status::Ok);
    assert(Text(GetDlgItem(light,5058))==L"512");
    assert(UndoField(context,light,5058,L"512")==Status::Ok);
    assert(Text(GetDlgItem(light,5058))==L"256"); // actual Win32 EM_UNDO, no snapshot restoration
    assert(ReplaceField(context,light,5058,L"stale",L"512")==Status::StaleValue);
    assert(ReplaceField(context,light,5058,L"256",L"nan")==Status::InvalidValue);
    assert(ReplaceField(context,light,5058,L"256",L"1.5")==Status::InvalidValue);
    assert(ReplaceField(context,light,5500,L"1",L"512")==Status::UnsupportedField);
    assert(ReplaceField(context,light,1109,L"1",L"256")==Status::InvalidValue);
    SendMessageW(GetDlgItem(light,5058),EM_SETREADONLY,TRUE,0);
    assert(ReplaceField(context,light,5058,L"256",L"512")==Status::UnsupportedField);
    SendMessageW(GetDlgItem(light,5058),EM_SETREADONLY,FALSE,0);
    std::thread foreign([&]{assert(ReplaceField(context,light,5058,L"256",L"512")==Status::WrongThread);});foreign.join();
    HWND unrelated=CreateWindowW(L"#32770",L"Light",WS_POPUP,0,0,10,10,nullptr,nullptr,cls.hInstance,nullptr);
    assert(!Owned(context,unrelated));assert(ReplaceField(context,unrelated,5058,L"",L"512")==Status::InvalidDialog);
    HWND cell=CreateWindowW(L"#32770",L"Cell View",WS_POPUP,0,0,100,100,main,nullptr,cls.hInstance,nullptr);
    assert(Child(cell,WC_LISTVIEWW,1155,L"",LVS_REPORT));HWND list=Child(cell,WC_LISTVIEWW,1156,L"",LVS_REPORT);
    LVCOLUMNW column{};column.mask=LVCF_TEXT|LVCF_WIDTH;column.cx=100;wchar_t heading[]=L"FormID";column.pszText=heading;
    assert(ListView_InsertColumn(list,0,&column)==0);
    LVITEMW item{};item.mask=LVIF_TEXT;wchar_t form[]=L"01000801";item.pszText=form;assert(ListView_InsertItem(list,&item)==0);
    ListView_SetItemState(list,0,LVIS_SELECTED,LVIS_SELECTED);
    assert(CellView(context,cell));std::wstring snapshot;assert(Snapshot(context,snapshot)==Status::Ok);
    assert(snapshot.find(L"01000801")!=std::wstring::npos);
    assert(snapshot.find(L"\"radius\":\"256\"")!=std::wstring::npos);
    assert(snapshot.find(L"\"record_undo_verified\":false")!=std::wstring::npos);
    HMENU menu=CreateMenu(),edit=CreatePopupMenu();AppendMenuW(edit,MF_STRING,40841,L"&Undo\tCtrl+Z");
    AppendMenuW(edit,MF_STRING,40866,L"&Undo Check Out");AppendMenuW(menu,MF_POPUP,reinterpret_cast<UINT_PTR>(edit),L"&Edit");SetMenu(main,menu);
    assert(DispatchNativeUndo(context,false)==Status::Ok&&Commands==1);
    EnableMenuItem(edit,40841,MF_BYCOMMAND|MF_GRAYED);
    assert(DispatchNativeUndo(context,false)==Status::NoUndo&&Commands==1);
    assert(DispatchNativeUndo(context,true)==Status::NoUndo);
    DestroyWindow(cell);DestroyWindow(unrelated);DestroyWindow(light);DestroyWindow(main);
    puts("PASS: owned UI selection/unsaved snapshots, stale/thread/value guards, real Edit undo, native-menu routing.");
    puts("NOT TESTED: actual CK selected-object sync, CK record commit/undo, native renderer refresh.");return 0;
}
