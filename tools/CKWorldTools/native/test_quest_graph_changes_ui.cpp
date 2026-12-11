#include "quest_graph_changes_ui.h"
#include <cstdio>
#include <cstdlib>
namespace UI=CKWTQuestChangesUI;namespace G=CKWTQuestGraph;namespace C=CKWTQuestChanges;
namespace {unsigned checks{};void Check(bool value,int line){++checks;if(!value){std::fprintf(stderr,"FAIL line %d\n",line);std::exit(1);}}
#define CHECK(...) Check((__VA_ARGS__),__LINE__)
std::wstring Text(HWND h){int size=GetWindowTextLengthW(h);std::wstring text(static_cast<std::size_t>(size)+1,L'\0');GetWindowTextW(h,text.data(),size+1);text.resize(static_cast<std::size_t>(size));return text;}
G::Document Base(){auto d=G::EmptyTemplate(L"ChangesUITest");auto stage=G::AddNode(d,G::NodeKind::Stage).id;auto objective=G::AddNode(d,G::NodeKind::Objective).id;auto action=G::AddNode(d,G::NodeKind::Action).id;d.Find(action)->action=G::ActionKind::ShowObjective;d.Find(action)->target=objective;CHECK(G::AddEdge(d,stage,action));return d;}
struct Fixture {HWND owner{};Fixture(){owner=CreateWindowExW(0,L"STATIC",L"Hidden changes test owner",WS_OVERLAPPED,0,0,1100,800,nullptr,nullptr,GetModuleHandleW(nullptr),nullptr);CHECK(owner&&!IsWindowVisible(owner));}~Fixture(){if(IsWindow(owner))CHECK(DestroyWindow(owner));CHECK(UI::Windows.empty());}};
void CheckLayout(HWND window){CHECK(window&&!IsWindowVisible(window));for(auto id:{UI::Items,UI::Details,UI::Status,UI::FocusButton,UI::CloseButton}){RECT r{};CHECK(GetWindowRect(GetDlgItem(window,id),&r)&&r.right>r.left&&r.bottom>r.top);}CHECK(GetWindowLongPtrW(GetDlgItem(window,UI::Items),GWL_STYLE)&WS_TABSTOP);}
void ImpactAndSafeLookup(){Fixture f;auto base=Base(),current=base;current.Find(2)->index=15;int calls{};auto window=UI::OpenImpact(f.owner,GetModuleHandleW(nullptr),base,current,[&](std::uint32_t id,std::wstring&){++calls;CHECK(id!=0);return true;},false);CheckLayout(window);auto* s=UI::Get(window);CHECK(s&&!s->merge&&!s->rows.empty());CHECK(UI::FocusSelected(*s));CHECK(calls==1);CHECK(Text(GetDlgItem(window,UI::Details)).find(L"SAVED")!=std::wstring::npos);
    // Registered lookup never interprets unrelated/reused window userdata.
    SetWindowLongPtrW(f.owner,GWLP_USERDATA,1);CHECK(!UI::Get(f.owner));SetWindowLongPtrW(f.owner,GWLP_USERDATA,0);CHECK(DestroyWindow(window));CHECK(!UI::Get(window));
}
void ImpactUnavailableBoth(){Fixture f;auto base=Base();base.Find(3)->target=0;auto current=base;current.Find(3)->text=L"Changed draft notes";
    auto window=UI::OpenImpact(f.owner,GetModuleHandleW(nullptr),base,current,{},false);CHECK(window);auto* s=UI::Get(window);CHECK(s);
    CHECK(std::any_of(s->impact.roots.begin(),s->impact.roots.end(),[](const auto& root){return !root.conservative&&!root.beforeOk&&!root.afterOk;}));
    auto row=std::find_if(s->rows.begin(),s->rows.end(),[](const auto& item){return item.summary.starts_with(L"Fragment root 1:");});CHECK(row!=s->rows.end());
    CHECK(row->summary.find(L"Generation unavailable before and after")!=std::wstring::npos);CHECK(row->summary.find(L"unchanged")==std::wstring::npos);
    CHECK(row->detail.find(L"Saved generation: unavailable")!=std::wstring::npos&&row->detail.find(L"Current generation: unavailable")!=std::wstring::npos);
    SendDlgItemMessageW(window,UI::Items,LB_SETCURSEL,std::distance(s->rows.begin(),row),0);UI::Selection(*s);CHECK(Text(GetDlgItem(window,UI::Details)).find(L"source equality not established")!=std::wstring::npos);CHECK(DestroyWindow(window));
}
void ResolveApplyAndRefuse(){Fixture f;auto base=Base(),local=base,incoming=base;local.Find(1)->title=L"Local";incoming.Find(1)->title=L"Incoming";auto untouched=local;int commits{};G::Document applied;
    auto window=UI::OpenMerge(f.owner,GetModuleHandleW(nullptr),base,local,incoming,[&](const G::Document& document,std::wstring& error){++commits;if(commits==1){error=L"Source snapshot changed; refused";return false;}applied=document;return true;},{},false);CheckLayout(window);auto* s=UI::Get(window);CHECK(s&&s->merge&&s->result.unresolved==1&&!s->result.ready);CHECK(!IsWindowEnabled(GetDlgItem(window,UI::ApplyButton)));CHECK(!UI::ApplyMerge(*s)&&commits==0);CHECK(UI::ResolveSelected(*s,C::Choice::Incoming));CHECK(s->result.ready);CHECK(Text(GetDlgItem(window,UI::Preview)).find(L"Incoming")!=std::wstring::npos);CHECK(UI::ResolveSelected(*s,C::Choice::Unresolved)&&!s->result.ready);CHECK(UI::ResolveSelected(*s,C::Choice::Incoming));CHECK(!UI::ApplyMerge(*s)&&IsWindow(window));CHECK(Text(GetDlgItem(window,UI::Status)).find(L"refused")!=std::wstring::npos);CHECK(UI::ApplyMerge(*s)&&!IsWindow(window));CHECK(commits==2&&applied.Find(1)->title==L"Incoming"&&local==untouched);
}
void CallbackDestroys(bool apply,bool owner,bool success){Fixture f;auto base=Base(),incoming=base;incoming.Find(1)->title=L"Change";HWND window{};int calls{};
    UI::Apply commit=[&](const G::Document&,std::wstring& error){++calls;CHECK(DestroyWindow(owner?f.owner:window));error=L"Closed during callback";return success;};
    UI::Focus focus=[&](std::uint32_t,std::wstring& error){++calls;CHECK(DestroyWindow(owner?f.owner:window));error=L"Closed during callback";return success;};
    window=apply?UI::OpenMerge(f.owner,GetModuleHandleW(nullptr),base,base,incoming,commit,focus,false):UI::OpenImpact(f.owner,GetModuleHandleW(nullptr),base,incoming,focus,false);CHECK(window);auto* s=UI::Get(window);CHECK(s);const bool result=apply?UI::ApplyMerge(*s):UI::FocusSelected(*s);CHECK(result==success&&calls==1&&!IsWindow(window));CHECK(!UI::Get(window));
}
void KeyboardAndInvalid(){Fixture f;auto base=Base(),local=base,incoming=base;local.Find(1)->title=L"Local";incoming.Find(1)->title=L"Incoming";auto window=UI::OpenMerge(f.owner,GetModuleHandleW(nullptr),base,local,incoming,[](const G::Document&,std::wstring&){return true;},{},false);CHECK(window);SendMessageW(window,WM_SYSCHAR,L'i',0);CHECK(UI::Get(window)->result.ready);SendMessageW(window,WM_SYSCHAR,L'u',0);CHECK(!UI::Get(window)->result.ready);SendMessageW(window,WM_SYSCHAR,L'l',0);CHECK(UI::Get(window)->result.document.Find(1)->title==L"Local");SendMessageW(window,WM_SYSCHAR,L'a',0);CHECK(!IsWindow(window));
    incoming.questEditorId=L"OtherQuest";window=UI::OpenMerge(f.owner,GetModuleHandleW(nullptr),base,local,incoming,[](const G::Document&,std::wstring&){return true;},{},false);CHECK(window&&!UI::Get(window)->result.ready);CHECK(!UI::ApplyMerge(*UI::Get(window)));CHECK(!IsWindowEnabled(GetDlgItem(window,UI::ApplyButton)));SendMessageW(window,WM_CLOSE,0,0);CHECK(!IsWindow(window));
}
}
int main(){INITCOMMONCONTROLSEX common{sizeof(common),ICC_LISTVIEW_CLASSES|ICC_TAB_CLASSES};CHECK(InitCommonControlsEx(&common));ImpactAndSafeLookup();ImpactUnavailableBoth();ResolveApplyAndRefuse();for(bool apply:{false,true})for(bool owner:{false,true})for(bool success:{false,true})CallbackDestroys(apply,owner,success);KeyboardAndInvalid();std::printf("Quest changes native UI: %u checks passed; no visible window/native CK launch or record writes\n",checks);}
