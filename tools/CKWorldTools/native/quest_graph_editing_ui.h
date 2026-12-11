#pragma once
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <commctrl.h>
#include <functional>
#include <memory>
#include "quest_graph_editing.h"

namespace CKWTQuestEditingUI {
namespace G=CKWTQuestGraph;
namespace E=CKWTQuestEditing;
using Apply=std::function<bool(const G::Document&,std::wstring&)>;
inline constexpr wchar_t ClassName[]=L"CKWT.QuestEditing.1";
enum Control:UINT {Heading=63100,TargetLabel,Target,ValueLabel,Value,Generate,ApplyButton,Cancel,Status,Report};
struct State {
    HWND window{},owner{};HINSTANCE module{};DWORD thread{};std::uint64_t generation{};
    bool layout{},applying{};G::Document snapshot;std::vector<std::uint32_t> selection;Apply apply;E::Preview preview;
};
inline std::map<HWND,std::unique_ptr<State>> Windows;
inline std::uint64_t NextGeneration{};
inline State* Get(HWND window){auto it=Windows.find(window);if(it==Windows.end()||!IsWindow(window)||it->second->thread!=GetCurrentThreadId())return nullptr;DWORD pid{};wchar_t cls[64]{};if(GetWindowThreadProcessId(window,&pid)!=GetCurrentThreadId()||pid!=GetCurrentProcessId()||!GetClassNameW(window,cls,64)||wcscmp(cls,ClassName))return nullptr;return it->second.get();}
inline std::wstring Text(HWND control,std::size_t cap=99){int n=GetWindowTextLengthW(control);if(n<0||static_cast<std::size_t>(n)>cap)throw std::length_error("Editing input limit");std::wstring out(static_cast<std::size_t>(n)+1,L'\0');int read=GetWindowTextW(control,out.data(),n+1);if(read!=n)throw std::runtime_error("Editing input changed");out.resize(static_cast<std::size_t>(read));return out;}
inline bool Supported(const G::Node& n){return n.kind==G::NodeKind::Stage||n.kind==G::NodeKind::Objective||n.kind==G::NodeKind::Alias||n.kind==G::NodeKind::Scene||(n.kind==G::NodeKind::Action&&n.action==G::ActionKind::ForceAliasTo);}
inline std::uint32_t Selected(const State& s){auto combo=GetDlgItem(s.window,Target);auto row=SendMessageW(combo,CB_GETCURSEL,0,0);if(row<0)return 0;auto value=SendMessageW(combo,CB_GETITEMDATA,row,0);if(value<=0||value>UINT32_MAX)return 0;return static_cast<std::uint32_t>(value);}
inline void ShowPreview(State& s){auto text=E::Describe(s.preview);SetDlgItemTextW(s.window,Report,text.c_str());EnableWindow(GetDlgItem(s.window,ApplyButton),s.preview.ok&&!s.preview.changes.empty()&&!s.applying&&static_cast<bool>(s.apply));auto status=s.preview.ok?L"Review the proposed changes and manual dependencies before Apply.":L"Preview refused: "+s.preview.error;SetDlgItemTextW(s.window,Status,status.c_str());}
inline void SetTarget(State& s){
    auto* n=s.snapshot.Find(Selected(s));if(!n)return;std::wstring label,value;
    if(n->kind==G::NodeKind::Stage||n->kind==G::NodeKind::Objective){label=L"New native index (graph draft only)";value=std::to_wstring(n->index);}
    else if(n->kind==G::NodeKind::Alias){label=L"New alias shortname (generated property: Alias_Name)";value=n->binding;}
    else {label=n->kind==G::NodeKind::Scene?L"New Scene property identifier":L"New ObjectReference property identifier";value=n->binding;}
    SetDlgItemTextW(s.window,ValueLabel,label.c_str());SetDlgItemTextW(s.window,Value,value.c_str());s.preview={};EnableWindow(GetDlgItem(s.window,ApplyButton),FALSE);SetDlgItemTextW(s.window,Status,L"Enter a new value, then choose Preview changes.");SetDlgItemTextW(s.window,Report,L"Native CK records and external scripts will not be changed. Token-aware renaming covers known graph property identifiers in conditions/custom source, outside strings and comments. Review arbitrary source and native dependencies manually.");
}
inline void GeneratePreview(State& s){
    if(s.layout){auto scope=SendDlgItemMessageW(s.window,Target,CB_GETCURSEL,0,0);s.preview=E::Layout(s.snapshot,scope==1?s.selection:std::vector<std::uint32_t>{});}
    else {auto* n=s.snapshot.Find(Selected(s));if(!n){s.preview={};s.preview.error=L"Select a supported card.";ShowPreview(s);return;}E::Request request;request.node=n->id;auto value=Text(GetDlgItem(s.window,Value));if(n->kind==G::NodeKind::Stage||n->kind==G::NodeKind::Objective){request.kind=n->kind==G::NodeKind::Stage?E::Kind::RenumberStage:E::Kind::RenumberObjective;std::uint32_t number{};if(value.empty()||value.size()>5||!std::all_of(value.begin(),value.end(),[](wchar_t c){return c>=L'0'&&c<=L'9';})){s.preview={};s.preview.error=L"Enter a whole native index from 0 to 65535.";ShowPreview(s);return;}for(auto c:value)number=number*10+static_cast<unsigned>(c-L'0');request.index=number;}else{request.kind=n->kind==G::NodeKind::Alias?E::Kind::RenameAlias:E::Kind::RenameProperty;request.name=std::move(value);}s.preview=E::Refactor(s.snapshot,request);}
    ShowPreview(s);
}
inline void Commit(HWND window){
    auto* s=Get(window);if(!s||s->applying||!s->preview.ok||s->preview.changes.empty()||!s->apply)return;
    // Native callbacks may close this window/owner and re-enter its message loop.
    // Keep independent values; never dereference s after invoking host code.
    auto document=s->preview.document;auto callback=s->apply;auto generation=s->generation;s->applying=true;EnableWindow(GetDlgItem(window,ApplyButton),FALSE);std::wstring error;bool accepted=false;
    try{accepted=callback(document,error);}catch(...){error=L"The host refused the edit safely. Reopen the tool if the graph changed.";}
    auto* live=Get(window);if(!live||live->generation!=generation)return;live->applying=false;
    if(accepted){DestroyWindow(window);return;}ShowPreview(*live);SetDlgItemTextW(window,Status,error.empty()?L"The graph changed or the host declined the transaction. Reopen this tool from the current graph.":error.c_str());
}
inline LRESULT CALLBACK Keys(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR){if(m==WM_KEYDOWN){auto owner=GetParent(h);if(w==VK_TAB){auto next=GetNextDlgTabItem(owner,h,GetKeyState(VK_SHIFT)<0);if(next)SetFocus(next);return 0;}if(w==VK_ESCAPE){SendMessageW(owner,WM_CLOSE,0,0);return 0;}if(w==VK_F5){SendMessageW(owner,WM_COMMAND,Generate,0);return 0;}}if(m==WM_SYSCHAR)return SendMessageW(GetParent(h),m,w,l);if(m==WM_NCDESTROY)RemoveWindowSubclass(h,Keys,id);return DefSubclassProc(h,m,w,l);}
inline HWND Child(State& s,const wchar_t* cls,const wchar_t* text,DWORD style,Control id){auto window=CreateWindowExW(0,cls,text,WS_CHILD|WS_VISIBLE|style,0,0,0,0,s.window,reinterpret_cast<HMENU>(static_cast<UINT_PTR>(id)),s.module,nullptr);if(!window)throw std::runtime_error("Cannot create editing control");SendMessageW(window,WM_SETFONT,reinterpret_cast<WPARAM>(GetStockObject(DEFAULT_GUI_FONT)),TRUE);if(style&WS_TABSTOP)SetWindowSubclass(window,Keys,0x5145454b,0);return window;}
inline void Layout(State& s){RECT r{};GetClientRect(s.window,&r);int width=static_cast<int>(r.right),height=static_cast<int>(r.bottom);auto place=[&](Control id,int x,int y,int cx,int cy){MoveWindow(GetDlgItem(s.window,id),x,y,(std::max)(0,cx),(std::max)(0,cy),TRUE);};place(Heading,10,10,width-20,48);place(TargetLabel,10,65,300,20);place(Target,10,88,(std::max)(250,width/2-15),280);place(ValueLabel,width/2+5,65,width/2-15,20);place(Value,width/2+5,88,width/2-15,26);place(Generate,10,126,160,28);place(ApplyButton,180,126,180,28);place(Cancel,width-110,126,100,28);place(Status,10,164,width-20,48);place(Report,10,220,width-20,height-230);}
inline LRESULT Body(HWND window,UINT message,WPARAM w,LPARAM l){
    auto* s=reinterpret_cast<State*>(GetWindowLongPtrW(window,GWLP_USERDATA));if(message==WM_NCCREATE){s=static_cast<State*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);s->window=window;SetWindowLongPtrW(window,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(s));}if(!s)return DefWindowProcW(window,message,w,l);
    if(message==WM_CREATE){auto text=L"Immutable preview for "+s->snapshot.questEditorId+L". Apply changes this graph draft once; native records and external scripts are untouched. Reopen after graph edits.";Child(*s,L"STATIC",text.c_str(),SS_LEFT,Heading);Child(*s,L"STATIC",s->layout?L"Layout scope":L"Card and typed refactor operation",SS_LEFT,TargetLabel);auto combo=Child(*s,WC_COMBOBOXW,L"",CBS_DROPDOWNLIST|WS_VSCROLL|WS_TABSTOP,Target);Child(*s,L"STATIC",L"",SS_LEFT,ValueLabel);auto value=Child(*s,L"EDIT",L"",WS_BORDER|ES_AUTOHSCROLL|WS_TABSTOP,Value);SendMessageW(value,EM_LIMITTEXT,99,0);Child(*s,L"BUTTON",L"&Preview changes (F5)",BS_PUSHBUTTON|WS_TABSTOP,Generate);Child(*s,L"BUTTON",L"&Apply one graph edit",BS_PUSHBUTTON|WS_TABSTOP,ApplyButton);Child(*s,L"BUTTON",L"&Cancel",BS_PUSHBUTTON|WS_TABSTOP,Cancel);Child(*s,L"STATIC",L"",SS_LEFT,Status);auto report=Child(*s,L"EDIT",L"",WS_BORDER|ES_MULTILINE|ES_READONLY|ES_AUTOVSCROLL|WS_VSCROLL|WS_HSCROLL|WS_TABSTOP,Report);SendMessageW(report,EM_LIMITTEXT,1024*1024,0);
        if(s->layout){SendMessageW(combo,CB_ADDSTRING,0,reinterpret_cast<LPARAM>(L"Whole workspace"));if(!s->selection.empty()){auto label=L"Selected cards only ("+std::to_wstring(s->selection.size())+L")";SendMessageW(combo,CB_ADDSTRING,0,reinterpret_cast<LPARAM>(label.c_str()));}SendMessageW(combo,CB_SETCURSEL,s->selection.empty()?0:1,0);ShowWindow(value,SW_HIDE);ShowWindow(GetDlgItem(window,ValueLabel),SW_HIDE);}
        else {for(const auto& n:s->snapshot.nodes)if(Supported(n)){auto label=E::Detail::Label(n);label+=n.kind==G::NodeKind::Stage||n.kind==G::NodeKind::Objective?L" — renumber":n.kind==G::NodeKind::Alias?L" — rename alias":L" — rename property";auto row=SendMessageW(combo,CB_ADDSTRING,0,reinterpret_cast<LPARAM>(label.c_str()));SendMessageW(combo,CB_SETITEMDATA,row,n.id);}SendMessageW(combo,CB_SETCURSEL,0,0);}
        Layout(*s);EnableWindow(GetDlgItem(window,ApplyButton),FALSE);return 0;}
    if(message==WM_SIZE){Layout(*s);return 0;}if(message==WM_GETMINMAXINFO){reinterpret_cast<MINMAXINFO*>(l)->ptMinTrackSize={860,580};return 0;}
    if(message==WM_COMMAND){if(s->applying)return 0;switch(LOWORD(w)){case Target:if(HIWORD(w)==CBN_SELCHANGE){if(s->layout)GeneratePreview(*s);else SetTarget(*s);}return 0;case Value:if(HIWORD(w)==EN_CHANGE){s->preview={};EnableWindow(GetDlgItem(window,ApplyButton),FALSE);SetDlgItemTextW(window,Status,L"Input changed. Choose Preview changes before Apply.");}return 0;case Generate:GeneratePreview(*s);return 0;case ApplyButton:Commit(window);return 0;case Cancel:DestroyWindow(window);return 0;default:return DefWindowProcW(window,message,w,l);}}
    if(message==WM_SYSCHAR){if(w==L'p')SendMessageW(window,WM_COMMAND,Generate,0);else if(w==L'a')SendMessageW(window,WM_COMMAND,ApplyButton,0);else if(w==L'c')SendMessageW(window,WM_COMMAND,Cancel,0);else return DefWindowProcW(window,message,w,l);return 0;}
    if(message==WM_CLOSE){if(!s->applying)DestroyWindow(window);return 0;}if(message==WM_NCDESTROY){SetWindowLongPtrW(window,GWLP_USERDATA,0);Windows.erase(window);return DefWindowProcW(window,message,w,l);}return DefWindowProcW(window,message,w,l);
}
inline LRESULT CALLBACK WindowProc(HWND window,UINT message,WPARAM w,LPARAM l){try{return Body(window,message,w,l);}catch(...){if(IsWindow(window)){EnableWindow(GetDlgItem(window,ApplyButton),FALSE);SetDlgItemTextW(window,Status,L"The operation was refused safely; reopen from the current graph if necessary.");}return message==WM_NCCREATE?FALSE:message==WM_CREATE?-1:0;}}
inline HWND Open(HWND owner,HINSTANCE module,const G::Document& document,const std::vector<std::uint32_t>& selection,std::uint32_t selected,Apply apply,bool layout,bool show){
    try{if(owner){DWORD pid{};if(!IsWindow(owner)||GetWindowThreadProcessId(owner,&pid)!=GetCurrentThreadId()||pid!=GetCurrentProcessId())return nullptr;}if(Windows.size()>=8)return nullptr;
        auto state=std::make_unique<State>();if(!E::Detail::Capture(document,state->snapshot,state->preview.error))return nullptr;state->owner=owner;state->module=module;state->thread=GetCurrentThreadId();state->generation=++NextGeneration;state->layout=layout;state->selection=selection;state->apply=std::move(apply);
        WNDCLASSEXW cls{sizeof(cls)};cls.hInstance=module;cls.lpfnWndProc=WindowProc;cls.lpszClassName=ClassName;cls.hCursor=LoadCursorW(nullptr,IDC_ARROW);cls.hbrBackground=reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1);if(!RegisterClassExW(&cls)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return nullptr;
        auto window=CreateWindowExW(WS_EX_CONTROLPARENT,ClassName,layout?L"Quest dependency layout preview":L"Quest safe refactor preview",WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,1100,790,owner,nullptr,module,state.get());if(!window)return nullptr;try{Windows.emplace(window,std::move(state));}catch(...){DestroyWindow(window);throw;}auto* live=Get(window);
        if(layout)GeneratePreview(*live);else{auto combo=GetDlgItem(window,Target);auto count=SendMessageW(combo,CB_GETCOUNT,0,0);for(LRESULT row=0;row<count;++row)if(SendMessageW(combo,CB_GETITEMDATA,row,0)==selected){SendMessageW(combo,CB_SETCURSEL,row,0);break;}SetTarget(*live);}
        if(show)ShowWindow(window,SW_SHOWNORMAL);return window;
    }catch(...){return nullptr;}
}
inline HWND OpenLayout(HWND owner,HINSTANCE module,const G::Document& document,const std::vector<std::uint32_t>& selection,Apply apply,bool show=true){return Open(owner,module,document,selection,0,std::move(apply),true,show);}
inline HWND OpenRefactor(HWND owner,HINSTANCE module,const G::Document& document,std::uint32_t selectedNode,Apply apply,bool show=true){return Open(owner,module,document,{},selectedNode,std::move(apply),false,show);}
} // namespace CKWTQuestEditingUI
