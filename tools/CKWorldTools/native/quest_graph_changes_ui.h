// Native review panels; they own snapshots and call the host only on explicit actions.
#pragma once
#include <windows.h>
#include <commctrl.h>
#include <functional>
#include <memory>
#include "quest_graph_changes.h"

namespace CKWTQuestChangesUI {
namespace G=CKWTQuestGraph;namespace C=CKWTQuestChanges;
using Apply=std::function<bool(const G::Document&,std::wstring&)>;
using Focus=std::function<bool(std::uint32_t,std::wstring&)>;
enum Control:UINT {Items=65100,Details,Preview,Status,Heading,Local,Incoming,Reset,ApplyButton,FocusButton,CloseButton,PreviewLabel};
inline constexpr wchar_t WindowClass[]=L"CKWT.QuestGraph.Changes.1";
struct Row {std::uint32_t node{};std::wstring summary,detail;};
struct State {
    HWND window{},owner{};HINSTANCE module{};DWORD thread{};std::uint64_t generation{};
    bool merge{},filling{};C::Impact impact;C::MergePlan plan;C::MergeResult result;C::Decisions decisions;
    std::vector<Row> rows;Apply apply;Focus focus;
};
inline std::map<HWND,std::unique_ptr<State>> Windows;
inline std::uint64_t NextGeneration{};
inline State* Get(HWND window){auto it=Windows.find(window);if(it==Windows.end()||it->second->window!=window||it->second->thread!=GetCurrentThreadId()||!IsWindow(window))return nullptr;DWORD pid{};wchar_t name[80]{};if(GetWindowThreadProcessId(window,&pid)!=GetCurrentThreadId()||pid!=GetCurrentProcessId()||!GetClassNameW(window,name,80)||wcscmp(name,WindowClass))return nullptr;return it->second.get();}
inline void Say(HWND window,const std::wstring& message){if(Get(window))SetDlgItemTextW(window,Status,message.c_str());}
inline std::wstring ChoiceName(C::Choice choice){return choice==C::Choice::Local?L"Local":choice==C::Choice::Incoming?L"Incoming":L"UNRESOLVED";}
inline std::wstring FullPreview(const G::Document& document){
    std::wstring text=L"Quest: "+document.questEditorId+L"\r\nNext stable ID: "+std::to_wstring(document.nextId)+L"\r\n\r\nNODES (paint order)\r\n";
    for(const auto& n:document.nodes)text+=C::Detail::NodeText(&n)+L"\r\n--------------------------------\r\n";
    text+=L"\r\nLINKS (ordered by source and output kind; order within each output is preserved)\r\n";
    for(const auto& e:document.edges)text+=C::Detail::EdgeText(&e)+L"\r\n";
    return text;
}
inline void Selection(State& s){
    const auto row=SendDlgItemMessageW(s.window,Items,LB_GETCURSEL,0,0);std::wstring detail;
    if(row>=0&&static_cast<std::size_t>(row)<s.rows.size())detail=s.rows[static_cast<std::size_t>(row)].detail;
    SetDlgItemTextW(s.window,Details,detail.c_str());
    bool selected=row>=0&&static_cast<std::size_t>(row)<s.rows.size();
    EnableWindow(GetDlgItem(s.window,FocusButton),selected&&s.rows[static_cast<std::size_t>(row)].node&&static_cast<bool>(s.focus));
    for(auto id:{Local,Incoming,Reset})EnableWindow(GetDlgItem(s.window,id),s.merge&&selected&&static_cast<std::size_t>(row)<s.result.conflicts.size());
}
inline void Refresh(State& s,const std::wstring& selectedKey={}){
    s.filling=true;s.rows.clear();
    if(s.merge){
        s.result=C::ResolveMerge(s.plan,s.decisions);
        for(const auto& c:s.result.conflicts)s.rows.push_back({c.node,L"["+ChoiceName(c.choice)+L"] "+c.field+(c.node?L" — node "+std::to_wstring(c.node):L""),
            L"Decision: "+ChoiceName(c.choice)+L"\r\n"+c.field+L"\r\nKey: "+c.key+L"\r\n\r\nBASE\r\n"+c.base+L"\r\n\r\nLOCAL\r\n"+c.local+L"\r\n\r\nINCOMING\r\n"+c.incoming});
        for(const auto& b:s.result.blockers)s.rows.push_back({0,L"BLOCKED: "+b,b});
        for(const auto& issue:s.result.diagnostics)s.rows.push_back({issue.node,L"Draft validation: "+issue.message,issue.message+L"\r\nNative record configuration and compiler checks remain separate."});
        SetDlgItemTextW(s.window,Preview,FullPreview(s.result.document).c_str());
        std::wstring status=s.plan.ok?L"Unresolved decisions: "+std::to_wstring(s.result.unresolved)+L". Structural/dependency blockers: "+std::to_wstring(s.result.blockers.size())+L". ":s.plan.error;
        status+=s.result.ready?L"Ready for one guarded graph-history commit. Native CK records are unchanged. Review draft validation separately.":L"Resolve decisions and align dependency identities before applying. The full preview preserves incomplete semantic drafts; no native record is written.";
        SetDlgItemTextW(s.window,Status,status.c_str());EnableWindow(GetDlgItem(s.window,ApplyButton),s.result.ready&&static_cast<bool>(s.apply));
    }else{
        for(const auto& c:s.impact.changes)s.rows.push_back({c.node,(c.layout?L"Layout: ":L"Change: ")+c.field+(c.node?L" — node "+std::to_wstring(c.node):L""),L"Field: "+c.field+L"\r\n\r\nSAVED / BASE\r\n"+c.before+L"\r\n\r\nCURRENT\r\n"+c.after});
        for(const auto& root:s.impact.roots){
            const wchar_t* status=root.conservative?L"Dependency affected; code comparison uninspected (budget)":
                !root.beforeOk&&!root.afterOk?L"Generation unavailable before and after; source equality not established":
                !root.beforeOk?L"Generation unavailable before; available after":
                !root.afterOk?L"Generation available before; unavailable after":
                root.codeChanged?L"Generated fragment changed":L"Dependency affected; generated fragment text unchanged";
            std::wstring validity=root.conservative?L"Saved/current generation validity was not inspected within the comparison budget.":
                L"Saved generation: "+std::wstring(root.beforeOk?L"available":L"unavailable")+L"\r\nCurrent generation: "+std::wstring(root.afterOk?L"available":L"unavailable");
            s.rows.push_back({root.node,L"Fragment root "+std::to_wstring(root.node)+L": "+status,L"Fragment root "+std::to_wstring(root.node)+L"\r\n"+status+L"\r\n"+validity+L"\r\nNative property assignment remains outside this report. External scripts, Story Manager, native events and arbitrary custom-source dependencies are not inferred."});
        }
        for(const auto& issue:s.impact.diagnostics)s.rows.push_back({issue.node,L"Current draft validation: "+issue.message,issue.message});
        SetDlgItemTextW(s.window,Status,s.impact.ok?(L"Saved/current immutable snapshots. "+std::to_wstring(s.impact.changes.size())+L" field/link changes; "+std::to_wstring(s.impact.roots.size())+L" affected fragment roots. Layout is separate. At most eight small-fragment source comparisons; larger roots remain explicitly uninspected.").c_str():s.impact.error.c_str());
    }
    SendDlgItemMessageW(s.window,Items,LB_RESETCONTENT,0,0);int selected=s.rows.empty()?-1:0;
    for(std::size_t n=0;n<s.rows.size();++n){SendDlgItemMessageW(s.window,Items,LB_ADDSTRING,0,reinterpret_cast<LPARAM>(s.rows[n].summary.c_str()));if(s.merge&&n<s.result.conflicts.size()&&s.result.conflicts[n].key==selectedKey)selected=static_cast<int>(n);}
    SendDlgItemMessageW(s.window,Items,LB_SETCURSEL,static_cast<WPARAM>(selected),0);s.filling=false;Selection(s);
}
inline bool ResolveSelected(State& s,C::Choice choice){if(!s.merge)return false;const auto row=SendDlgItemMessageW(s.window,Items,LB_GETCURSEL,0,0);if(row<0||static_cast<std::size_t>(row)>=s.result.conflicts.size())return false;auto key=s.result.conflicts[static_cast<std::size_t>(row)].key;if(choice==C::Choice::Unresolved)s.decisions.erase(key);else if(choice==C::Choice::Local||choice==C::Choice::Incoming)s.decisions[key]=choice;else return false;Refresh(s,key);return true;}
inline bool ApplyMerge(State& s){
    if(!s.merge||!s.result.ready||!s.apply)return false;
    const auto window=s.window;const auto generation=s.generation;auto callback=s.apply;const auto document=s.result.document;std::wstring error;
    const bool applied=callback(document,error); // May synchronously destroy this review or its owner.
    if(auto* live=Get(window);live&&live->generation==generation){if(applied)DestroyWindow(window);else Say(window,error.empty()?L"The source graph changed. Reopen merge review from its current snapshot.":error);}
    return applied;
}
inline bool FocusSelected(State& s){
    const auto selected=SendDlgItemMessageW(s.window,Items,LB_GETCURSEL,0,0);if(selected<0||static_cast<std::size_t>(selected)>=s.rows.size()||!s.rows[static_cast<std::size_t>(selected)].node||!s.focus)return false;
    const auto node=s.rows[static_cast<std::size_t>(selected)].node;const auto window=s.window;const auto generation=s.generation;auto callback=s.focus;std::wstring error;const bool focused=callback(node,error);
    if(auto* live=Get(window);live&&live->generation==generation&&!focused)Say(window,error.empty()?L"The source graph changed or this node was removed. Reopen the report.":error);
    return focused;
}
inline void Layout(State& s){RECT r{};GetClientRect(s.window,&r);int width=r.right,height=r.bottom,left=(std::max)(260,width*2/5);const int top=58,bottom=height-116,split=s.merge?top+(bottom-top)/2:bottom;
    auto put=[&](Control id,int x,int y,int cx,int cy){MoveWindow(GetDlgItem(s.window,id),x,y,(std::max)(0,cx),(std::max)(0,cy),TRUE);};
    put(Heading,12,10,width-24,42);put(Items,12,top,left-18,split-top);put(Details,left,top,width-left-12,split-top);
    if(s.merge){put(PreviewLabel,12,split+8,width-24,22);put(Preview,12,split+32,width-24,bottom-split-32);}
    int x=12;for(auto pair:{std::pair{Local,120},{Incoming,130},{Reset,110}}){if(s.merge){put(pair.first,x,height-105,pair.second,28);x+=pair.second+8;}}
    put(FocusButton,x,height-105,140,28);x+=148;if(s.merge){put(ApplyButton,x,height-105,155,28);x+=163;}put(CloseButton,x,height-105,95,28);put(Status,12,height-68,width-24,60);
}
inline LRESULT CALLBACK Keys(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR){
    if(m==WM_KEYDOWN){auto owner=GetParent(h);if(w==VK_TAB){auto next=GetNextDlgTabItem(owner,h,GetKeyState(VK_SHIFT)<0);if(next)SetFocus(next);return 0;}if(w==VK_ESCAPE){SendMessageW(owner,WM_CLOSE,0,0);return 0;}if(w==VK_RETURN&&GetKeyState(VK_CONTROL)<0){SendMessageW(owner,WM_COMMAND,ApplyButton,0);return 0;}}
    if(m==WM_SYSCHAR)return SendMessageW(GetParent(h),m,w,l);if(m==WM_NCDESTROY)RemoveWindowSubclass(h,Keys,id);return DefSubclassProc(h,m,w,l);
}
inline HWND Child(State& s,const wchar_t* kind,const wchar_t* text,DWORD style,Control id){auto h=CreateWindowExW(0,kind,text,WS_CHILD|WS_VISIBLE|style,0,0,0,0,s.window,reinterpret_cast<HMENU>(static_cast<UINT_PTR>(id)),s.module,nullptr);if(!h)throw std::runtime_error("Cannot create workspace review control");SendMessageW(h,WM_SETFONT,reinterpret_cast<WPARAM>(GetStockObject(DEFAULT_GUI_FONT)),TRUE);if(style&WS_TABSTOP)SetWindowSubclass(h,Keys,0x4348474b,0);return h;}
inline LRESULT Body(HWND h,UINT m,WPARAM w,LPARAM l){auto* s=reinterpret_cast<State*>(GetWindowLongPtrW(h,GWLP_USERDATA));if(m==WM_NCCREATE){s=static_cast<State*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);s->window=h;SetWindowLongPtrW(h,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(s));}if(!s)return DefWindowProcW(h,m,w,l);
    if(m==WM_CREATE){Child(*s,L"STATIC",s->merge?L"Three-way workspace merge: explicit base + local + incoming. Resolve each conflict and inspect the complete preview before applying.":L"Saved versus current change impact. Stable IDs describe this authoring workspace; external scripts and native CK events remain outside the comparison.",SS_LEFT,Heading);
        Child(*s,L"LISTBOX",L"",WS_BORDER|LBS_NOTIFY|LBS_NOINTEGRALHEIGHT|WS_VSCROLL|WS_HSCROLL|WS_TABSTOP,Items);
        for(auto id:{Details,Preview})if(id==Details||s->merge){auto edit=Child(*s,L"EDIT",L"",WS_BORDER|ES_MULTILINE|ES_READONLY|ES_AUTOVSCROLL|WS_VSCROLL|WS_HSCROLL|WS_TABSTOP,id);SendMessageW(edit,EM_LIMITTEXT,32*1024*1024,0);}
        if(s->merge){Child(*s,L"STATIC",L"Full merged workspace preview (unresolved fields temporarily show Local; Apply remains disabled)",SS_LEFT,PreviewLabel);for(auto pair:{std::pair{Local,L"Use &Local"},{Incoming,L"Use &Incoming"},{Reset,L"&Unresolve"},{ApplyButton,L"&Apply merge"}})Child(*s,L"BUTTON",pair.second,BS_PUSHBUTTON|WS_TABSTOP,pair.first);}
        Child(*s,L"BUTTON",L"&Focus graph node",BS_PUSHBUTTON|WS_TABSTOP,FocusButton);Child(*s,L"BUTTON",L"&Close",BS_PUSHBUTTON|WS_TABSTOP,CloseButton);Child(*s,L"STATIC",L"",SS_LEFT,Status);Layout(*s);Refresh(*s);return 0;}
    if(m==WM_SIZE){Layout(*s);return 0;}if(m==WM_GETMINMAXINFO){reinterpret_cast<MINMAXINFO*>(l)->ptMinTrackSize={920,650};return 0;}
    if(m==WM_COMMAND){if(s->filling)return 0;switch(LOWORD(w)){case Local:ResolveSelected(*s,C::Choice::Local);return 0;case Incoming:ResolveSelected(*s,C::Choice::Incoming);return 0;case Reset:ResolveSelected(*s,C::Choice::Unresolved);return 0;case ApplyButton:ApplyMerge(*s);return 0;case FocusButton:FocusSelected(*s);return 0;case CloseButton:DestroyWindow(h);return 0;case Items:if(HIWORD(w)==LBN_DBLCLK)FocusSelected(*s);else if(HIWORD(w)==LBN_SELCHANGE)Selection(*s);return 0;default:break;}}
    if(m==WM_SYSCHAR){UINT id=w==L'l'?Local:w==L'i'?Incoming:w==L'u'?Reset:w==L'a'?ApplyButton:w==L'f'?FocusButton:w==L'c'?CloseButton:0;if(id){SendMessageW(h,WM_COMMAND,id,0);return 0;}}
    if(m==WM_CLOSE){DestroyWindow(h);return 0;}if(m==WM_NCDESTROY){SetWindowLongPtrW(h,GWLP_USERDATA,0);Windows.erase(h);return DefWindowProcW(h,m,w,l);}return DefWindowProcW(h,m,w,l);
}
inline LRESULT CALLBACK WindowProc(HWND h,UINT m,WPARAM w,LPARAM l){try{return Body(h,m,w,l);}catch(...){if(IsWindow(h))SetDlgItemTextW(h,Status,L"The review operation could not complete. The source graph and native records were not changed.");return m==WM_NCCREATE?FALSE:m==WM_CREATE?-1:0;}}
inline HWND Open(HWND owner,HINSTANCE module,std::unique_ptr<State> state,bool show){
    try{if(owner){DWORD pid{};if(!IsWindow(owner)||GetWindowThreadProcessId(owner,&pid)!=GetCurrentThreadId()||pid!=GetCurrentProcessId())return nullptr;}if(Windows.size()>=8)return nullptr;
        WNDCLASSEXW cls{sizeof(cls)};cls.hInstance=module;cls.lpfnWndProc=WindowProc;cls.lpszClassName=WindowClass;cls.hCursor=LoadCursorW(nullptr,IDC_ARROW);cls.hbrBackground=reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1);if(!RegisterClassExW(&cls)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return nullptr;
        state->owner=owner;state->module=module;state->thread=GetCurrentThreadId();state->generation=++NextGeneration;auto* raw=state.get();auto window=CreateWindowExW(WS_EX_CONTROLPARENT,WindowClass,state->merge?L"Quest workspace merge review":L"Quest workspace change impact",WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,1160,800,owner,nullptr,module,raw);if(!window)return nullptr;
        try{Windows.emplace(window,std::move(state));}catch(...){DestroyWindow(window);throw;}if(show)ShowWindow(window,SW_SHOWNORMAL);return window;
    }catch(...){return nullptr;}
}
inline HWND OpenImpact(HWND owner,HINSTANCE module,const G::Document& base,const G::Document& current,Focus focus,bool show=true){try{auto s=std::make_unique<State>();s->impact=C::Compare(base,current);s->focus=std::move(focus);return Open(owner,module,std::move(s),show);}catch(...){return nullptr;}}
inline HWND OpenMerge(HWND owner,HINSTANCE module,const G::Document& base,const G::Document& local,const G::Document& incoming,Apply apply,Focus focus,bool show=true){try{auto s=std::make_unique<State>();s->merge=true;s->plan=C::PrepareMerge(base,local,incoming);s->apply=std::move(apply);s->focus=std::move(focus);return Open(owner,module,std::move(s),show);}catch(...){return nullptr;}}
} // namespace CKWTQuestChangesUI
