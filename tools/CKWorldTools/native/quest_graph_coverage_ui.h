#pragma once
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <commctrl.h>
#include <functional>
#include "quest_graph_coverage.h"
#pragma comment(lib,"comctl32.lib")
#pragma comment(lib,"user32.lib")
#pragma comment(lib,"gdi32.lib")

namespace CKWTQuestCoverageUI {
namespace G=CKWTQuestGraph;namespace C=CKWTQuestCoverage;
inline constexpr wchar_t WindowClass[]=L"CKWTQuestCoverage4";
enum Control {Summary=7101,RowsLabel,Rows,WitnessLabel,Witness,TraceLabel,Trace,Detail,FocusBranch,FocusTrace,Cancel,Status};
using Focus=std::function<bool(std::uint32_t,std::wstring&)>;
struct State {
    HWND window{},owner{};DWORD thread{};Focus focus;std::unique_ptr<C::Job> job;
    const C::Result* result{};std::size_t populated{};bool presented{};
    State(const G::Document& d,std::uint32_t source,Focus fn):focus(std::move(fn)),job(std::make_unique<C::Job>(d,source)){}
};
inline std::map<HWND,std::unique_ptr<State>> Windows;
inline State* Get(HWND h){auto it=Windows.find(h);return it!=Windows.end()&&IsWindow(h)&&it->second->thread==GetCurrentThreadId()?it->second.get():nullptr;}
inline std::wstring NodeName(const State& s,std::uint32_t id){auto n=s.job->Snapshot().Find(id);if(!n)return L"Graph";auto text=std::wstring(G::Name(n->kind))+L" #"+std::to_wstring(id);if(n->kind==G::NodeKind::Stage||n->kind==G::NodeKind::Objective)text+=L" ("+std::to_wstring(n->index)+L")";if(!n->title.empty()){auto title=n->title.substr(0,60);text+=L" "+title;}return text;}
inline std::size_t Selection(HWND h,Control c){auto n=SendDlgItemMessageW(h,c,c==Witness?CB_GETCURSEL:LB_GETCURSEL,0,0);return n<0?SIZE_MAX:static_cast<std::size_t>(n);}
inline void RefreshTrace(State& s){
    SendDlgItemMessageW(s.window,Trace,LB_RESETCONTENT,0,0);auto index=Selection(s.window,Witness);std::wstring detail;
    if(s.result&&index<s.result->scenarios.size()){
        const auto& scenario=s.result->scenarios[index];detail=scenario.message+L"\r\n";
        if(scenario.nativeUnknown)detail+=L"Native outcomes/events remain UNKNOWN. Only remaining current-fragment declarations were continued.\r\n";
        if(!scenario.conflictingObjectives.empty()){detail+=L"AUTHORING REVIEW — both completion and failure requested for objectives: ";for(auto objective:scenario.conflictingObjectives)detail+=std::to_wstring(objective)+L" ";detail+=L"\r\n";}
        detail+=L"Manual choices (independent assumptions; no expression was evaluated):\r\n";
        for(const auto& choice:scenario.choices)detail+=L"  "+NodeName(s,choice.node)+L" occurrence "+std::to_wstring(choice.occurrence)+(choice.value?L" = True\r\n":L" = False\r\n");
        for(const auto& row:scenario.trace){auto text=NodeName(s,row.node)+L": "+row.text;auto at=SendDlgItemMessageW(s.window,Trace,LB_ADDSTRING,0,reinterpret_cast<LPARAM>(text.c_str()));if(at>=0)SendDlgItemMessageW(s.window,Trace,LB_SETITEMDATA,at,row.node);}
        if(!scenario.trace.empty())SendDlgItemMessageW(s.window,Trace,LB_SETCURSEL,0,0);
        if(scenario.traceTruncated)detail+=L"Witness text cap reached; the trace above is partial.\r\n";
    }
    SetDlgItemTextW(s.window,Detail,detail.c_str());EnableWindow(GetDlgItem(s.window,FocusTrace),s.result&&index<s.result->scenarios.size()&&!s.result->scenarios[index].trace.empty());
}
inline void SelectBranch(State& s){auto index=Selection(s.window,Rows);if(!s.result||index>=s.result->branches.size())return;const auto& row=s.result->branches[index];
    if(row.witness<s.result->scenarios.size()){SendDlgItemMessageW(s.window,Witness,CB_SETCURSEL,row.witness,0);RefreshTrace(s);}
    else {SendDlgItemMessageW(s.window,Witness,CB_SETCURSEL,static_cast<WPARAM>(-1),0);RefreshTrace(s);auto text=row.visit==C::Visit::Unreachable?L"This condition has no explicit executable route from the selected source. Native events/stage scheduling are outside this analysis.":L"No witness was retained for this occurrence. Custom source, bounds, cancellation or pending scenario combinations can leave it unknown. This does not prove the branch impossible.";SetDlgItemTextW(s.window,Detail,text);}
}
inline void Navigate(State& s,bool trace){
    std::uint32_t node{};if(trace){auto at=Selection(s.window,Trace);if(at!=SIZE_MAX){auto value=SendDlgItemMessageW(s.window,Trace,LB_GETITEMDATA,at,0);if(value>0&&value<=UINT32_MAX)node=static_cast<std::uint32_t>(value);}}
    else {auto at=Selection(s.window,Rows);if(s.result&&at<s.result->branches.size())node=s.result->branches[at].node;}
    if(!node||!s.focus)return;auto callback=s.focus;auto h=s.window;auto original=&s;std::wstring error;const bool ok=callback(node,error);
    if(Get(h)==original)SetDlgItemTextW(h,Status,ok?L"Graph node selected in the unchanged authoring snapshot.":error.empty()?L"Navigation refused: the graph snapshot or owning quest changed.":error.c_str());
}
inline void Poll(State& s){
    if(!s.result)s.result=s.job->Poll();if(!s.result)return;
    if(!s.presented){s.presented=true;auto summary=L"Immutable snapshot: "+s.job->Snapshot().questEditorId+L"; source #"+std::to_wstring(s.result->source)+L". Close and reopen after graph edits.\r\n"+s.result->summary;for(const auto& diagnostic:s.result->diagnostics){summary+=L"\r\nValidation node "+std::to_wstring(diagnostic.node)+L": "+diagnostic.message;if(summary.size()>120000){summary+=L"\r\n[Additional diagnostics omitted]";break;}}SetDlgItemTextW(s.window,Summary,summary.c_str());
        for(std::size_t i=0;i<s.result->scenarios.size();++i){const auto& scenario=s.result->scenarios[i];auto text=L"Scenario "+std::to_wstring(i+1)+L" — "+std::wstring(CKWTQuestWalkthrough::Name(scenario.stop))+L", "+std::to_wstring(scenario.steps)+L" steps, "+std::to_wstring(scenario.choices.size())+L" choices";if(!scenario.conflictingObjectives.empty())text+=L" — objective review";SendDlgItemMessageW(s.window,Witness,CB_ADDSTRING,0,reinterpret_cast<LPARAM>(text.c_str()));}
        EnableWindow(GetDlgItem(s.window,Cancel),FALSE);if(!s.result->scenarios.empty()){SendDlgItemMessageW(s.window,Witness,CB_SETCURSEL,0,0);RefreshTrace(s);}}
    // Bound list population per UI tick too; a maximum-size report stays usable.
    const auto end=(std::min)(s.populated+256,s.result->branches.size());
    for(;s.populated<end;++s.populated){const auto& row=s.result->branches[s.populated];auto text=NodeName(s,row.node)+L" / occurrence "+std::to_wstring(row.occurrence)+(row.value?L" True":L" False")+(row.target?L" → #"+std::to_wstring(row.target):L" (empty branch)")+L" — "+std::wstring(C::Name(row.visit));SendDlgItemMessageW(s.window,Rows,LB_ADDSTRING,0,reinterpret_cast<LPARAM>(text.c_str()));}
    const bool done=s.populated==s.result->branches.size();auto status=done?L"Read-only snapshot. Enter/double-click navigates a row; F6 switches lists; Escape closes.":L"Populating coverage rows: "+std::to_wstring(s.populated)+L" / "+std::to_wstring(s.result->branches.size());SetDlgItemTextW(s.window,Status,status.c_str());
    EnableWindow(GetDlgItem(s.window,FocusBranch),s.populated>0);if(s.populated&&Selection(s.window,Rows)==SIZE_MAX){SendDlgItemMessageW(s.window,Rows,LB_SETCURSEL,0,0);SelectBranch(s);}if(done)KillTimer(s.window,1);
}
inline LRESULT CALLBACK Keys(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR){if(m==WM_KEYDOWN){auto parent=GetParent(h);if(w==VK_TAB){auto next=GetNextDlgTabItem(parent,h,GetKeyState(VK_SHIFT)<0);if(next)SetFocus(next);return 0;}if(w==VK_ESCAPE){SendMessageW(parent,WM_CLOSE,0,0);return 0;}if(w==VK_F6){auto next=GetDlgItem(parent,GetDlgCtrlID(h)==Rows?Trace:Rows);if(next)SetFocus(next);return 0;}if(w==VK_RETURN&&(GetDlgCtrlID(h)==Rows||GetDlgCtrlID(h)==Trace)){SendMessageW(parent,WM_COMMAND,GetDlgCtrlID(h)==Rows?FocusBranch:FocusTrace,0);return 0;}}
    if(m==WM_SYSCHAR)return SendMessageW(GetParent(h),m,w,l);if(m==WM_NCDESTROY)RemoveWindowSubclass(h,Keys,id);return DefSubclassProc(h,m,w,l);}
inline HWND Child(State& s,const wchar_t* type,const wchar_t* title,DWORD style,Control id){auto h=CreateWindowExW(0,type,title,WS_CHILD|WS_VISIBLE|style,0,0,0,0,s.window,reinterpret_cast<HMENU>(static_cast<UINT_PTR>(id)),GetModuleHandleW(nullptr),nullptr);if(!h)throw std::runtime_error("Cannot create coverage control");SendMessageW(h,WM_SETFONT,reinterpret_cast<WPARAM>(GetStockObject(DEFAULT_GUI_FONT)),TRUE);if(style&WS_TABSTOP)SetWindowSubclass(h,Keys,0x434f564b,0);return h;}
inline void Layout(State& s){RECT r{};GetClientRect(s.window,&r);const int width=r.right,height=r.bottom,left=(width-30)*45/100,right=width-left-30;
    const auto put=[&](Control id,int x,int y,int cx,int cy){MoveWindow(GetDlgItem(s.window,id),x,y,(std::max)(cx,0),(std::max)(cy,0),TRUE);};
    put(Summary,10,10,width-20,116);put(RowsLabel,10,134,left,22);put(WitnessLabel,left+20,134,right,22);put(Rows,10,160,left,height-244);put(Witness,left+20,160,right,300);put(TraceLabel,left+20,196,right,22);const int traceHeight=(height-310)*3/5;put(Trace,left+20,222,right,traceHeight);put(Detail,left+20,232+traceHeight,right,height-316-traceHeight);
    put(FocusBranch,10,height-75,172,28);put(FocusTrace,190,height-75,174,28);put(Cancel,width-160,height-75,150,28);put(Status,10,height-39,width-20,30);
}
inline LRESULT Body(HWND h,UINT m,WPARAM w,LPARAM l){auto* s=reinterpret_cast<State*>(GetWindowLongPtrW(h,GWLP_USERDATA));if(m==WM_NCCREATE){s=static_cast<State*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);s->window=h;SetWindowLongPtrW(h,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(s));}if(!s)return DefWindowProcW(h,m,w,l);
    if(m==WM_CREATE){auto summary=Child(*s,L"EDIT",L"Analyzing one immutable snapshot on a cancellable worker. No game state, native records or script execution.",ES_MULTILINE|ES_READONLY|WS_BORDER|WS_VSCROLL|WS_TABSTOP,Summary);SendMessageW(summary,EM_LIMITTEXT,131072,0);
        Child(*s,L"STATIC",L"Branch-edge occurrences and witness coverage",SS_LEFT,RowsLabel);auto rows=Child(*s,L"LISTBOX",L"",LBS_NOTIFY|LBS_NOINTEGRALHEIGHT|WS_BORDER|WS_VSCROLL|WS_HSCROLL|WS_TABSTOP,Rows);SendMessageW(rows,LB_SETHORIZONTALEXTENT,1800,0);
        Child(*s,L"STATIC",L"Witness scenario (manual assumptions)",SS_LEFT,WitnessLabel);Child(*s,WC_COMBOBOXW,L"",CBS_DROPDOWNLIST|WS_VSCROLL|WS_TABSTOP,Witness);Child(*s,L"STATIC",L"Declaration trace — native boundaries stay unknown",SS_LEFT,TraceLabel);auto trace=Child(*s,L"LISTBOX",L"",LBS_NOTIFY|LBS_NOINTEGRALHEIGHT|WS_BORDER|WS_VSCROLL|WS_HSCROLL|WS_TABSTOP,Trace);SendMessageW(trace,LB_SETHORIZONTALEXTENT,2200,0);
        auto detail=Child(*s,L"EDIT",L"",ES_MULTILINE|ES_READONLY|WS_BORDER|WS_VSCROLL|WS_TABSTOP,Detail);SendMessageW(detail,EM_LIMITTEXT,131072,0);
        Child(*s,L"BUTTON",L"Focus &branch node",BS_PUSHBUTTON|WS_TABSTOP,FocusBranch);Child(*s,L"BUTTON",L"Focus &witness step",BS_PUSHBUTTON|WS_TABSTOP,FocusTrace);Child(*s,L"BUTTON",L"&Cancel analysis",BS_PUSHBUTTON|WS_TABSTOP,Cancel);Child(*s,L"STATIC",L"Working — close or Cancel to stop safely.",SS_LEFT,Status);EnableWindow(GetDlgItem(h,FocusBranch),FALSE);EnableWindow(GetDlgItem(h,FocusTrace),FALSE);Layout(*s);if(!SetTimer(h,1,30,nullptr))return -1;return 0;}
    if(m==WM_TIMER&&w==1){Poll(*s);return 0;}if(m==WM_SIZE){Layout(*s);return 0;}if(m==WM_GETMINMAXINFO){reinterpret_cast<MINMAXINFO*>(l)->ptMinTrackSize={1040,680};return 0;}
    if(m==WM_COMMAND){const auto id=LOWORD(w),notify=HIWORD(w);if(id==FocusBranch||id==FocusTrace){Navigate(*s,id==FocusTrace);return 0;}if(id==Cancel){s->job->Cancel();SetDlgItemTextW(h,Status,L"Cancellation requested; partial results will remain marked.");return 0;}if(id==Rows&&(notify==LBN_SELCHANGE||notify==LBN_DBLCLK)){SelectBranch(*s);if(notify==LBN_DBLCLK)Navigate(*s,false);return 0;}if(id==Trace&&notify==LBN_DBLCLK){Navigate(*s,true);return 0;}if(id==Witness&&notify==CBN_SELCHANGE){RefreshTrace(*s);return 0;}}
    if(m==WM_SYSCHAR){if(w==L'b')Navigate(*s,false);else if(w==L'w')Navigate(*s,true);else if(w==L'c')SendMessageW(h,WM_COMMAND,Cancel,0);return 0;}
    if(m==WM_KEYDOWN&&w==VK_ESCAPE){DestroyWindow(h);return 0;}if(m==WM_CLOSE){DestroyWindow(h);return 0;}if(m==WM_NCDESTROY){KillTimer(h,1);SetWindowLongPtrW(h,GWLP_USERDATA,0);Windows.erase(h);return DefWindowProcW(h,m,w,l);}return DefWindowProcW(h,m,w,l);
}
inline LRESULT CALLBACK Proc(HWND h,UINT m,WPARAM w,LPARAM l){try{return Body(h,m,w,l);}catch(...){if(IsWindow(h))SetDlgItemTextW(h,Status,L"Coverage operation refused. The graph and native/game data remain unchanged.");return m==WM_NCCREATE?FALSE:m==WM_CREATE?-1:0;}}
inline HWND Open(HWND owner,HINSTANCE module,const G::Document& document,std::uint32_t selectedNode,Focus focus,bool show=true){try{if(owner){DWORD pid{};if(!IsWindow(owner)||GetWindowThreadProcessId(owner,&pid)!=GetCurrentThreadId()||pid!=GetCurrentProcessId())return nullptr;}if(Windows.size()>=8)return nullptr;if(!module)module=GetModuleHandleW(nullptr);WNDCLASSEXW cls{sizeof(cls)};cls.hInstance=module;cls.lpfnWndProc=Proc;cls.lpszClassName=WindowClass;cls.hCursor=LoadCursorW(nullptr,IDC_ARROW);cls.hbrBackground=reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1);if(!RegisterClassExW(&cls)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return nullptr;
    auto state=std::make_unique<State>(document,selectedNode,std::move(focus));state->owner=owner;state->thread=GetCurrentThreadId();auto* raw=state.get();auto h=CreateWindowExW(WS_EX_CONTROLPARENT,WindowClass,L"Quest branch coverage — manual declaration witnesses",WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,1260,850,owner,nullptr,module,raw);if(!h)return nullptr;try{Windows.emplace(h,std::move(state));}catch(...){DestroyWindow(h);throw;}if(show)ShowWindow(h,SW_SHOWNORMAL);return h;
}catch(...){return nullptr;}}
} // namespace CKWTQuestCoverageUI
