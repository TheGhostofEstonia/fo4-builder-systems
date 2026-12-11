#include "quest_graph_coverage_ui.h"
#include <cstdio>
#include <cstdlib>
namespace U=CKWTQuestCoverageUI;namespace G=CKWTQuestGraph;namespace C=CKWTQuestCoverage;
namespace {
int checks{};
#define CHECK(...) do{++checks;if(!(__VA_ARGS__)){std::fprintf(stderr,"Coverage UI failure at line %d\n",__LINE__);std::exit(1);}}while(false)
std::wstring Text(HWND h){auto size=GetWindowTextLengthW(h);std::wstring out(static_cast<std::size_t>(size)+1,L'\0');GetWindowTextW(h,out.data(),size+1);out.resize(size);return out;}
void Wait(HWND h){const auto until=GetTickCount64()+5000;while(GetTickCount64()<until){auto* s=U::Get(h);CHECK(s);SendMessageW(h,WM_TIMER,1,0);if(s->result&&s->populated==s->result->branches.size())return;Sleep(2);}CHECK(false);}
struct Fixture {G::Document d;std::uint32_t source{},condition{},outside{};};
Fixture Build(){Fixture f{G::EmptyTemplate(L"CoverageUIFixture")};f.source=G::AddNode(f.d,G::NodeKind::Stage).id;auto obj=G::AddNode(f.d,G::NodeKind::Objective).id;f.condition=G::AddNode(f.d,G::NodeKind::Condition).id;f.d.Find(f.condition)->text=L"GetStage() > 0";f.outside=G::AddNode(f.d,G::NodeKind::Condition).id;f.d.Find(f.outside)->text=L"NativeCondition";auto action=G::AddNode(f.d,G::NodeKind::Action).id;f.d.Find(action)->action=G::ActionKind::ShowObjective;f.d.Find(action)->target=obj;CHECK(G::AddEdge(f.d,f.source,f.condition));CHECK(G::AddEdge(f.d,f.condition,action,G::EdgeKind::True));return f;}
}
int main(){
    INITCOMMONCONTROLSEX controls{sizeof(controls),ICC_WIN95_CLASSES};CHECK(InitCommonControlsEx(&controls));auto module=GetModuleHandleW(nullptr);auto foreground=GetForegroundWindow();
    auto owner=CreateWindowExW(0,L"STATIC",L"Coverage hidden owner",WS_OVERLAPPED,0,0,600,400,nullptr,nullptr,module,nullptr);CHECK(owner);auto f=Build();const auto snapshot=f.d;std::uint32_t focused{};bool stale=false;
    auto callback=[&](std::uint32_t id,std::wstring& error){if(stale){error=L"Graph snapshot changed; reopen coverage.";return false;}focused=id;return true;};
    auto h=U::Open(owner,module,f.d,f.source,callback,false);CHECK(h);CHECK(!IsWindowVisible(h));CHECK(GetForegroundWindow()==foreground);CHECK(GetWindow(h,GW_OWNER)==owner);CHECK(U::Get(h));CHECK(!U::Get(owner));
    for(auto id:{U::Summary,U::RowsLabel,U::Rows,U::WitnessLabel,U::Witness,U::TraceLabel,U::Trace,U::Detail,U::FocusBranch,U::FocusTrace,U::Cancel,U::Status}){RECT bounds{};CHECK(GetWindowRect(GetDlgItem(h,id),&bounds));CHECK(bounds.right>bounds.left&&bounds.bottom>bounds.top);}
    CHECK(GetNextDlgTabItem(h,GetDlgItem(h,U::Summary),FALSE)==GetDlgItem(h,U::Rows));
    f.d.Find(f.condition)->text=L"ChangedAfterOpening";CHECK(U::Get(h)->job->Snapshot()==snapshot);Wait(h);auto* s=U::Get(h);CHECK(s->result->state==C::State::Complete);CHECK(s->result->scenarios.size()==2);CHECK(SendDlgItemMessageW(h,U::Rows,LB_GETCOUNT,0,0)==4);CHECK(SendDlgItemMessageW(h,U::Witness,CB_GETCOUNT,0,0)==2);CHECK(!IsWindowEnabled(GetDlgItem(h,U::Cancel)));CHECK(IsWindowEnabled(GetDlgItem(h,U::FocusBranch)));
    CHECK(Text(GetDlgItem(h,U::Summary)).find(L"CoverageUIFixture")!=std::wstring::npos);CHECK(Text(GetDlgItem(h,U::Summary)).find(L"not Boolean feasibility")!=std::wstring::npos);CHECK(Text(GetDlgItem(h,U::Detail)).find(L"Manual choices")!=std::wstring::npos);
    SendMessageW(GetDlgItem(h,U::Rows),WM_KEYDOWN,VK_RETURN,0);CHECK(focused==f.condition);
    focused=0;SendMessageW(GetDlgItem(h,U::Trace),WM_KEYDOWN,VK_RETURN,0);CHECK(focused!=0);
    stale=true;SendMessageW(h,WM_COMMAND,U::FocusBranch,0);CHECK(Text(GetDlgItem(h,U::Status)).find(L"snapshot changed")!=std::wstring::npos);stale=false;
    SendDlgItemMessageW(h,U::Rows,LB_SETCURSEL,2,0);SendMessageW(h,WM_COMMAND,MAKEWPARAM(U::Rows,LBN_SELCHANGE),0);CHECK(Text(GetDlgItem(h,U::Detail)).find(L"no explicit executable route")!=std::wstring::npos);CHECK(SendDlgItemMessageW(h,U::Witness,CB_GETCURSEL,0,0)==CB_ERR);CHECK(!IsWindowEnabled(GetDlgItem(h,U::FocusTrace)));
    focused=0;SendMessageW(GetDlgItem(h,U::Rows),WM_SYSCHAR,L'b',0);CHECK(focused==f.outside);SendDlgItemMessageW(h,U::Witness,CB_SETCURSEL,1,0);SendMessageW(h,WM_COMMAND,MAKEWPARAM(U::Witness,CBN_SELCHANGE),0);CHECK(IsWindowEnabled(GetDlgItem(h,U::FocusTrace)));CHECK(Text(GetDlgItem(h,U::Detail)).find(L"True")!=std::wstring::npos);
    // Navigation callback is allowed to destroy its own window; no State may be
    // read afterward, including when a parent generation invalidates all panels.
    auto self=U::Open(owner,module,snapshot,snapshot.nodes[0].id,[](std::uint32_t,std::wstring&){return true;},false);CHECK(self);Wait(self);U::Get(self)->focus=[self](std::uint32_t,std::wstring&){DestroyWindow(self);return false;};SendMessageW(self,WM_COMMAND,U::FocusBranch,0);CHECK(!IsWindow(self));
    SendMessageW(GetDlgItem(h,U::Rows),WM_KEYDOWN,VK_ESCAPE,0);CHECK(!IsWindow(h));CHECK(U::Windows.empty());
    auto invalid=snapshot;CHECK(G::AddEdge(invalid,invalid.nodes[2].id,invalid.nodes[2].id,G::EdgeKind::True));h=U::Open(owner,module,invalid,invalid.nodes[0].id,{},false);CHECK(h);Wait(h);CHECK(U::Get(h)->result->state==C::State::Invalid);CHECK(Text(GetDlgItem(h,U::Summary)).find(L"INVALID")!=std::wstring::npos);CHECK(!IsWindowEnabled(GetDlgItem(h,U::FocusBranch)));CHECK(DestroyWindow(h));
    auto large=snapshot;while(large.nodes.size()<G::MaxNodes){auto& n=G::AddNode(large,G::NodeKind::Note);n.text=std::wstring(1700,L'x');}auto begin=GetTickCount64();h=U::Open(owner,module,large,large.nodes[0].id,{},false);CHECK(h);SendMessageW(h,WM_COMMAND,U::Cancel,0);CHECK(Text(GetDlgItem(h,U::Status)).find(L"Cancellation requested")!=std::wstring::npos);CHECK(DestroyWindow(owner));auto closed=GetTickCount64()-begin;CHECK(!IsWindow(h)&&U::Windows.empty());CHECK(closed<2000);CHECK(GetForegroundWindow()==foreground);
    std::printf("Coverage hidden UI owner close including snapshot copy: %llu ms\n",static_cast<unsigned long long>(closed));std::printf("Quest graph coverage UI: %d checks passed\n",checks);
}
