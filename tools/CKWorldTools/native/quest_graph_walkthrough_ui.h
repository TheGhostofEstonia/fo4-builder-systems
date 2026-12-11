#pragma once
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <commctrl.h>
#include <memory>
#include "quest_graph_walkthrough.h"

namespace CKWTQuestWalkthroughUI {
namespace W=CKWTQuestWalkthrough;
namespace G=CKWTQuestGraph;
inline constexpr wchar_t WindowClass[]=L"CKWT.QuestWalkthrough.1";
enum Control:UINT {Snapshot=65100,Source,Restart,Step,TrueChoice,FalseChoice,Continue,EnterRequested,Status,TraceLabel,EffectsLabel,Trace,Effects};
struct State {HWND window{},owner{};DWORD thread{};W::Engine engine;explicit State(const G::Document& document,std::uint32_t source):engine(document,source){}};
inline std::map<HWND,std::unique_ptr<State>> Windows;
inline State* Get(HWND window){auto it=Windows.find(window);if(it==Windows.end()||!IsWindow(window)||it->second->thread!=GetCurrentThreadId())return nullptr;return it->second.get();}
inline std::wstring NodeName(const G::Node& n){auto text=std::wstring(G::Name(n.kind));if(n.kind==G::NodeKind::Stage)text+=L" "+std::to_wstring(n.index);if(!n.title.empty())text+=L" — "+n.title;return text;}
inline void Refresh(State& s){
    auto status=std::wstring(W::Name(s.engine.Status()))+L"\r\n"+s.engine.Message();
    SetDlgItemTextW(s.window,Status,status.c_str());std::wstring trace;
    for(const auto& item:s.engine.Trace()){auto* node=s.engine.Snapshot().Find(item.node);trace+=(node?NodeName(*node):L"Graph")+L": "+item.text+L"\r\n\r\n";}
    if(s.engine.Status()==W::StopReason::Invalid)for(const auto& diagnostic:s.engine.Diagnostics())if(diagnostic.severity==G::Severity::Error)trace+=L"Validation: "+diagnostic.message+L"\r\n";
    SetDlgItemTextW(s.window,Trace,trace.c_str());auto effects=W::EffectsText(s.engine);SetDlgItemTextW(s.window,Effects,effects.c_str());
    auto phase=s.engine.Status();EnableWindow(GetDlgItem(s.window,Step),phase==W::StopReason::Ready);EnableWindow(GetDlgItem(s.window,TrueChoice),phase==W::StopReason::ConditionChoice);EnableWindow(GetDlgItem(s.window,FalseChoice),phase==W::StopReason::ConditionChoice);EnableWindow(GetDlgItem(s.window,Continue),s.engine.CanContinue());EnableWindow(GetDlgItem(s.window,EnterRequested),phase==W::StopReason::StageRequested&&s.engine.RequestedStageNode()!=0);
}
inline LRESULT CALLBACK Keys(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR){if(m==WM_KEYDOWN){auto owner=GetParent(h);if(w==VK_TAB){auto next=GetNextDlgTabItem(owner,h,GetKeyState(VK_SHIFT)<0);if(next)SetFocus(next);return 0;}if(w==VK_F10){SendMessageW(owner,WM_COMMAND,Step,0);return 0;}if(w=='R'&&GetKeyState(VK_CONTROL)<0){SendMessageW(owner,WM_COMMAND,Restart,0);return 0;}}if(m==WM_SYSCHAR)return SendMessageW(GetParent(h),m,w,l);if(m==WM_NCDESTROY)RemoveWindowSubclass(h,Keys,id);return DefSubclassProc(h,m,w,l);}
inline HWND Child(State& s,const wchar_t* type,const wchar_t* text,DWORD style,Control id){auto window=CreateWindowExW(0,type,text,WS_CHILD|WS_VISIBLE|style,0,0,0,0,s.window,reinterpret_cast<HMENU>(static_cast<UINT_PTR>(id)),GetModuleHandleW(nullptr),nullptr);if(!window)throw std::runtime_error("Cannot create walkthrough control");SendMessageW(window,WM_SETFONT,reinterpret_cast<WPARAM>(GetStockObject(DEFAULT_GUI_FONT)),TRUE);if(style&WS_TABSTOP)SetWindowSubclass(window,Keys,0x57544b59,0);return window;}
inline void Layout(State& s){RECT r{};GetClientRect(s.window,&r);int width=r.right,height=r.bottom;auto put=[&](Control id,int x,int y,int cx,int cy){MoveWindow(GetDlgItem(s.window,id),x,y,(std::max)(0,cx),(std::max)(0,cy),TRUE);};
    put(Snapshot,10,8,width-20,38);put(Source,10,51,(std::max)(200,width-150),240);put(Restart,width-130,51,120,27);int x=10;for(auto pair:{std::pair{Step,100},{TrueChoice,92},{FalseChoice,92},{Continue,190},{EnterRequested,200}}){put(pair.first,x,87,pair.second,28);x+=pair.second+7;}
    put(Status,10,124,width-20,79);int left=(width-30)*3/5;put(TraceLabel,10,211,left,22);put(EffectsLabel,left+20,211,width-left-30,22);put(Trace,10,236,left,height-247);put(Effects,left+20,236,width-left-30,height-247);
}
inline LRESULT Body(HWND h,UINT m,WPARAM w,LPARAM l){auto* s=reinterpret_cast<State*>(GetWindowLongPtrW(h,GWLP_USERDATA));if(m==WM_NCCREATE){s=static_cast<State*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);s->window=h;SetWindowLongPtrW(h,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(s));}if(!s)return DefWindowProcW(h,m,w,l);
    if(m==WM_CREATE){auto label=L"Immutable offline snapshot of "+s->engine.Snapshot().questEditorId+L". Restart reuses this snapshot; close and reopen Walkthrough after graph edits. No game or CK record access.";Child(*s,L"STATIC",label.c_str(),SS_LEFT,Snapshot);
        auto combo=Child(*s,WC_COMBOBOXW,L"",CBS_DROPDOWNLIST|WS_VSCROLL|WS_TABSTOP,Source);int selected=-1;
        for(auto& node:s->engine.Snapshot().nodes)if(node.kind==G::NodeKind::Stage||node.kind==G::NodeKind::Action||node.kind==G::NodeKind::Condition){auto text=NodeName(node);auto row=SendMessageW(combo,CB_ADDSTRING,0,reinterpret_cast<LPARAM>(text.c_str()));SendMessageW(combo,CB_SETITEMDATA,row,node.id);if(node.id==s->engine.Source())selected=static_cast<int>(row);}
        SendMessageW(combo,CB_SETCURSEL,selected,0);for(auto pair:{std::pair{Restart,L"&Restart snapshot"},{Step,L"&Step (F10)"},{TrueChoice,L"&True"},{FalseChoice,L"&False"},{Continue,L"&Continue current fragment"},{EnterRequested,L"&Enter requested stage"}})Child(*s,L"BUTTON",pair.second,BS_PUSHBUTTON|WS_TABSTOP,pair.first);
        Child(*s,L"STATIC",L"",SS_LEFT,Status);Child(*s,L"STATIC",L"Bounded declaration trace (select text to copy)",SS_LEFT,TraceLabel);Child(*s,L"STATIC",L"Requested effects — not observed game state",SS_LEFT,EffectsLabel);auto trace=Child(*s,L"EDIT",L"",WS_BORDER|ES_MULTILINE|ES_READONLY|WS_VSCROLL|ES_AUTOVSCROLL|WS_TABSTOP,Trace);auto effects=Child(*s,L"EDIT",L"",WS_BORDER|ES_MULTILINE|ES_READONLY|WS_VSCROLL|ES_AUTOVSCROLL|WS_TABSTOP,Effects);SendMessageW(trace,EM_LIMITTEXT,4*1024*1024,0);SendMessageW(effects,EM_LIMITTEXT,1024*1024,0);Layout(*s);Refresh(*s);return 0;}
    if(m==WM_SIZE){Layout(*s);return 0;}if(m==WM_GETMINMAXINFO){reinterpret_cast<MINMAXINFO*>(l)->ptMinTrackSize={850,550};return 0;}
    if(m==WM_COMMAND){switch(LOWORD(w)){case Restart:{auto combo=GetDlgItem(h,Source);auto row=SendMessageW(combo,CB_GETCURSEL,0,0);if(row>=0){auto id=SendMessageW(combo,CB_GETITEMDATA,row,0);if(id>0&&id<=UINT32_MAX)s->engine.Restart(static_cast<std::uint32_t>(id));}break;}case Step:s->engine.Step();break;case TrueChoice:s->engine.Choose(true);break;case FalseChoice:s->engine.Choose(false);break;case Continue:s->engine.ContinueCurrentFragment();break;case EnterRequested:s->engine.EnterRequestedStage();break;default:return DefWindowProcW(h,m,w,l);}Refresh(*s);return 0;}
    if(m==WM_KEYDOWN&&w==VK_F10){SendMessageW(h,WM_COMMAND,Step,0);return 0;}
    if(m==WM_SYSCHAR){UINT command=w==L's'?Step:w==L't'?TrueChoice:w==L'f'?FalseChoice:w==L'c'?Continue:w==L'e'?EnterRequested:w==L'r'?Restart:0;if(command){SendMessageW(h,WM_COMMAND,command,0);return 0;}}
    if(m==WM_CLOSE){DestroyWindow(h);return 0;}if(m==WM_NCDESTROY){SetWindowLongPtrW(h,GWLP_USERDATA,0);Windows.erase(h);return DefWindowProcW(h,m,w,l);}return DefWindowProcW(h,m,w,l);
}
inline LRESULT CALLBACK WindowProc(HWND h,UINT m,WPARAM w,LPARAM l){try{return Body(h,m,w,l);}catch(...){if(IsWindow(h))SetDlgItemTextW(h,Status,L"The offline walkthrough operation was refused. No native records or game state were changed.");return m==WM_NCCREATE?FALSE:m==WM_CREATE?-1:0;}}
inline HWND Open(HWND owner,HINSTANCE module,const G::Document& document,std::uint32_t selectedNode,bool show=true){try{if(owner){DWORD pid{};if(!IsWindow(owner)||GetWindowThreadProcessId(owner,&pid)!=GetCurrentThreadId()||pid!=GetCurrentProcessId())return nullptr;}if(Windows.size()>=8)return nullptr;WNDCLASSEXW cls{sizeof(cls)};cls.hInstance=module;cls.lpfnWndProc=WindowProc;cls.lpszClassName=WindowClass;cls.hCursor=LoadCursorW(nullptr,IDC_ARROW);cls.hbrBackground=reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1);if(!RegisterClassExW(&cls)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return nullptr;
    auto state=std::make_unique<State>(document,selectedNode);state->owner=owner;state->thread=GetCurrentThreadId();auto* raw=state.get();auto window=CreateWindowExW(WS_EX_CONTROLPARENT,WindowClass,L"Quest flow walkthrough — offline snapshot",WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,1130,780,owner,nullptr,module,raw);if(!window)return nullptr;try{Windows.emplace(window,std::move(state));}catch(...){DestroyWindow(window);throw;}if(show)ShowWindow(window,SW_SHOWNORMAL);return window;}catch(...){return nullptr;}}
} // namespace CKWTQuestWalkthroughUI
