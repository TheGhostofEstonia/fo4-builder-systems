#include "quest_graph_ui.h"
#include <iostream>
#include <cstdlib>
namespace UI=CKWTQuestGraphUI;
namespace G=CKWTQuestGraph;
static int Checks=0;
#define CHECK(x) do{++Checks;if(!(x)){std::cerr<<"Failure "<<__LINE__<<": "<<#x<<"\n";std::exit(1);}}while(false)
LRESULT CALLBACK OwnerProc(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR){if(m==WM_NCDESTROY){UI::Close(h);RemoveWindowSubclass(h,OwnerProc,id);}return DefSubclassProc(h,m,w,l);}
struct Fixture {
    HWND main{},owner{},graph{};std::filesystem::path folder;int opened{},bound{};
    Fixture(){
        folder=std::filesystem::temp_directory_path()/(L"CKWTGraphUITest_"+std::to_wstring(GetCurrentProcessId()));std::filesystem::create_directories(folder);
        main=CreateWindowExW(0,L"STATIC",L"Hidden graph test main",WS_OVERLAPPED,0,0,600,400,nullptr,nullptr,GetModuleHandleW(nullptr),nullptr);CHECK(main);
        owner=CreateWindowExW(0,L"STATIC",L"Hidden logical quest workbench",WS_OVERLAPPED,0,0,600,400,main,nullptr,GetModuleHandleW(nullptr),nullptr);CHECK(owner);
        CHECK(SetWindowSubclass(owner,OwnerProc,123,0));UI::Callbacks cb;cb.hostWindow=main;cb.openNative=[this](const G::Node&){++opened;};cb.bindCard=[this](const CKWTQuest::Card&){++bound;return true;};
        graph=UI::CreateGraph(owner,GetModuleHandleW(nullptr),L"CKWTGraphUITest",cb,false);CHECK(graph);CHECK(!IsWindowVisible(graph));CHECK(GetWindow(graph,GW_OWNER)==main);CHECK(UI::LogicalOwner(graph)==owner);
    }
    UI::State& S(){auto* state=UI::Get(graph);CHECK(state);return *state;}
    ~Fixture(){if(auto* state=UI::Get(graph)){state->saved=state->history.current;state->propertiesDirty=false;state->closing=true;DestroyWindow(graph);}if(IsWindow(owner))DestroyWindow(owner);if(IsWindow(main))DestroyWindow(main);for(auto name:{L"graph.ckquest",L"blocker"}){std::error_code error;std::filesystem::remove(folder/name,error);}std::error_code error;std::filesystem::remove(folder,error);}
};
void CheckTargetsAndCards(){Fixture f;auto& s=f.S();
    UI::AddKind(s,G::NodeKind::Stage);CHECK(s.history.current.nodes.size()==1);CHECK(s.history.current.nodes[0].entry);
    CKWTQuest::Card stage{CKWTQuest::CardKind::Stage,L"CKWTGraphUITest",20,{},{}};CHECK(UI::AddCard(f.graph,stage));auto stageId=s.primary;
    auto count=s.history.current.nodes.size();CHECK(!UI::AddCard(f.graph,{CKWTQuest::CardKind::Stage,L"OtherQuest",20,{},{}}));CHECK(s.history.current.nodes.size()==count);
    UI::AddKind(s,G::NodeKind::Action);auto actionId=s.primary;CHECK(s.history.current.Find(actionId)->target==0);
    SendDlgItemMessageW(f.graph,UI::LinkKind,CB_SETCURSEL,static_cast<int>(G::EdgeKind::Data),0);CHECK(UI::ConnectNodes(s,stageId,actionId));CHECK(s.history.current.Find(actionId)->target==stageId);
    auto target=GetDlgItem(f.graph,UI::Target);int selected=static_cast<int>(SendMessageW(target,CB_GETCURSEL,0,0));CHECK(selected>0);CHECK(SendMessageW(target,CB_GETITEMDATA,selected,0)==stageId);CHECK(UI::Field(s,UI::Target).find(L"20")!=std::wstring::npos);
    auto renamed=s.history.current;renamed.Find(stageId)->title=L"Depart for the next station";s.history.Commit(std::move(renamed));UI::Refresh(s);CHECK(UI::Field(s,UI::Target).find(L"Depart")!=std::wstring::npos);
    SetDlgItemTextW(f.graph,UI::Title,L"Advance journey");CHECK(s.propertiesDirty);CHECK(UI::ApplyProperties(s));CHECK(s.history.current.Find(actionId)->target==stageId);
    // Bulk native imports must neither retarget the selected action nor overlap.
    CHECK(UI::AddCard(f.graph,{CKWTQuest::CardKind::Stage,L"CKWTGraphUITest",30,{},{}}));auto thirty=s.primary;
    CHECK(s.history.current.Find(actionId)->target==stageId);CHECK(UI::AddCard(f.graph,{CKWTQuest::CardKind::Stage,L"CKWTGraphUITest",40,{},{}}));auto forty=s.primary;
    CHECK(s.history.current.Find(thirty)->x!=s.history.current.Find(forty)->x||s.history.current.Find(thirty)->y!=s.history.current.Find(forty)->y);
    s.primary=actionId;s.selected={actionId};UI::Refresh(s);SendMessageW(f.graph,WM_COMMAND,UI::Bind,0);CHECK(f.bound==0);
    auto next=s.history.current;G::RemoveNodes(next,{stageId});s.history.Commit(std::move(next));UI::Refresh(s);auto retained=s.history.current.Find(actionId)->target;
    SetDlgItemTextW(f.graph,UI::Title,L"Rename after target removal");CHECK(UI::ApplyProperties(s));CHECK(s.history.current.Find(actionId)->target==retained);CHECK(retained!=thirty&&retained!=forty);
    // Malformed CF_UNICODETEXT cannot escape a window callback or change data.
    auto snapshot=s.history.current;std::wstring bad(1,static_cast<wchar_t>(0xd800));CHECK(!UI::PasteText(s,bad));CHECK(s.history.current==snapshot);
    auto aliasReference=CKWTQuest::Card{CKWTQuest::CardKind::Reference,{},0,L"StationCell",L"AttendantRef"};CHECK(UI::AddCard(f.graph,aliasReference));CHECK(s.history.current.Find(s.primary)->kind==G::NodeKind::Alias);
    CHECK(!UI::AddCard(f.owner,aliasReference));CHECK(!UI::AcceptCardDrop(f.owner,POINT{},aliasReference));
}
void CheckTextPersistenceAndHistory(){Fixture f;auto& s=f.S();UI::AddKind(s,G::NodeKind::Note);auto id=s.primary;auto doc=s.history.current;doc.Find(id)->text=std::wstring(65536,L'x');s.history.Commit(std::move(doc));UI::Refresh(s);CHECK(UI::Field(s,UI::Text).size()==65536);
    SetDlgItemTextW(f.graph,UI::Title,L"Title-only edit");CHECK(UI::ApplyProperties(s));CHECK(s.history.current.Find(id)->text.size()==65536);CHECK(s.history.Undo());UI::Refresh(s);CHECK(s.history.current.Find(id)->text.size()==65536);CHECK(s.history.Redo());
    std::wstring error;auto path=f.folder/L"graph.ckquest";CHECK(UI::WriteFile(path,G::Encode(s.history.current),error));auto loaded=UI::ReadFile(path,error);CHECK(loaded&&*loaded==s.history.current);
    // An out-of-range field is refused; it never clears existing text.
    auto before=s.history.current;SetDlgItemTextW(f.graph,UI::Index,L"999999");CHECK(!UI::ApplyProperties(s));CHECK(s.history.current==before);s.propertiesDirty=false;UI::Refresh(s);
    auto shortBody=s.history.current;shortBody.Find(id)->text=L"Recovery body";s.history.Commit(std::move(shortBody));UI::Refresh(s);before=s.history.current;
    std::wstring invalidTitle(257,L'y');SetDlgItemTextW(f.graph,UI::Title,invalidTitle.c_str());CHECK(s.propertiesDirty);SendMessageW(f.graph,WM_COMMAND,UI::Apply,0);CHECK(s.propertiesDirty);CHECK(s.history.current==before);
    wchar_t previous[32768]{};DWORD previousCount=GetEnvironmentVariableW(L"LOCALAPPDATA",previous,32768);CHECK(SetEnvironmentVariableW(L"LOCALAPPDATA",f.folder.c_str()));CHECK(UI::Recover(s));auto recovery=UI::RecoveryPath(s);auto recovered=UI::ReadFile(recovery,error);CHECK(recovered);CHECK(std::any_of(recovered->nodes.begin(),recovered->nodes.end(),[&](const auto& node){return node.kind==G::NodeKind::Note&&node.text.find(invalidTitle)!=std::wstring::npos;}));
    CHECK(SetEnvironmentVariableW(L"LOCALAPPDATA",previousCount?previous:nullptr));std::error_code ignored;std::filesystem::remove(recovery,ignored);std::filesystem::remove(recovery.parent_path(),ignored);std::filesystem::remove(recovery.parent_path().parent_path(),ignored);std::filesystem::remove(recovery.parent_path().parent_path().parent_path(),ignored);s.propertiesDirty=false;UI::Refresh(s);
    s.saved=s.history.current;s.propertiesDirty=false;
}
void CheckFragmentSnapshot(){Fixture f;auto& s=f.S();
    s.history.Reset(G::StationJourneyTemplate(L"CKWTGraphUITest"));s.saved=s.history.current;s.primary=s.history.current.nodes.front().id;s.selected={s.primary};UI::Refresh(s);
    int inserted{};s.callbacks.insertFragment=[&](const std::wstring&,const std::wstring&){++inserted;return true;};
    HWND preview=UI::FragmentPreview(s,false);CHECK(preview&&!IsWindowVisible(preview));
    auto* p=reinterpret_cast<UI::FragmentWindow*>(GetWindowLongPtrW(preview,GWLP_USERDATA));CHECK(p&&UI::CurrentFragment(*p));CHECK(GetDlgItem(preview,4)&&GetDlgItem(preview,6)&&GetDlgItem(preview,8));RECT control{};CHECK(GetWindowRect(GetDlgItem(preview,1),&control)&&control.right>control.left&&control.bottom>control.top);
    CHECK(UI::TextOf(GetDlgItem(preview,1))==p->code);CHECK(!UI::TextOf(GetDlgItem(preview,5)).empty());
    CHECK(!UI::StartPreflight(*p,f.folder));CHECK(!p->job);CHECK(UI::TextOf(GetDlgItem(preview,7)).find(L"unavailable")!=std::wstring::npos);
    SendMessageW(preview,WM_COMMAND,3,0);CHECK(inserted==1);
    SetDlgItemTextW(f.graph,UI::Title,L"Changed after preview");CHECK(!UI::CurrentFragment(*p));
    SendMessageW(preview,WM_COMMAND,3,0);CHECK(inserted==1);CHECK(!UI::StartPreflight(*p,f.folder));CHECK(UI::TextOf(GetDlgItem(preview,7)).find(L"changed")!=std::wstring::npos);
    CHECK(UI::ApplyProperties(s));CHECK(!UI::CurrentFragment(*p));DestroyWindow(preview);CHECK(!IsWindow(preview));
}
void CheckPreflightIntegration(const std::filesystem::path& game){Fixture f;auto& s=f.S();
    auto doc=G::EmptyTemplate(L"CKWTGraphUITest");auto stage=G::AddNode(doc,G::NodeKind::Stage).id;doc.Find(stage)->index=10;auto action=G::AddNode(doc,G::NodeKind::Action).id;doc.Find(action)->action=G::ActionKind::CustomFragment;doc.Find(action)->text=L"Debug.Trace(\"Workbench UI preflight\")";G::AddEdge(doc,stage,action,G::EdgeKind::Flow);
    auto reset=[&](){s.history.Reset(doc);s.saved=doc;s.primary=stage;s.selected={stage};UI::Refresh(s);};reset();
    auto compile=[&](HWND preview){auto* p=reinterpret_cast<UI::FragmentWindow*>(GetWindowLongPtrW(preview,GWLP_USERDATA));CHECK(p);CHECK(UI::StartPreflight(*p,game));auto deadline=GetTickCount64()+35000;while(p->job->GetResult().state==CKWTQuestPreflight::State::Running&&GetTickCount64()<deadline){UI::FinishPreflight(*p);Sleep(10);}CHECK(p->reported);return p;};
    HWND preview=UI::FragmentPreview(s,false);CHECK(preview);auto* p=compile(preview);CHECK(p->job->GetResult().state==CKWTQuestPreflight::State::Succeeded);CHECK(UI::TextOf(GetDlgItem(preview,7)).find(L"passed")!=std::wstring::npos);DestroyWindow(preview);
    doc.Find(action)->text=L"CKWT_NoSuchFunction_ForNodeMapping()";reset();preview=UI::FragmentPreview(s,false);CHECK(preview);p=compile(preview);CHECK(p->job->GetResult().state==CKWTQuestPreflight::State::Failed);
    auto& issues=p->job->GetResult().diagnostics;auto issue=std::find_if(issues.begin(),issues.end(),[&](const auto& item){return item.node==action;});CHECK(issue!=issues.end());CHECK(SendDlgItemMessageW(preview,6,LB_GETCOUNT,0,0)>0);auto at=static_cast<std::size_t>(std::distance(issues.begin(),issue));CHECK(UI::FocusPreflightIssue(*p,at));CHECK(s.primary==action);
    SetDlgItemTextW(f.graph,UI::Title,L"Edit after failed compile");CHECK(!UI::FocusPreflightIssue(*p,at));CHECK(UI::TextOf(GetDlgItem(preview,7)).find(L"changed")!=std::wstring::npos);DestroyWindow(preview);
}
void CheckAdvancedTools(){Fixture f;auto& s=f.S();
    s.history.Reset(G::StationJourneyTemplate(L"CKWTGraphUITest"));s.saved=s.history.current;s.primary=s.history.current.nodes.front().id;s.selected={s.primary};UI::Refresh(s);
    CHECK(GetDlgItem(f.graph,UI::Advanced));auto original=s.history.current;auto callbacks=UI::CaptureToolCallbacks(s);std::wstring error;
    auto next=original;next.nodes.front().x+=300;CHECK(callbacks.apply(next,error));CHECK(s.history.current==next);CHECK(s.history.undo.size()==1);CHECK(s.saved==original);
    CHECK(!callbacks.apply(original,error));CHECK(error.find(L"changed")!=std::wstring::npos);CHECK(!callbacks.focus(original.nodes.front().id,error));CHECK(s.history.Undo());UI::Refresh(s);CHECK(s.history.current==original);
    auto foreign=original;foreign.questEditorId=L"OtherQuest";CHECK(!callbacks.apply(foreign,error));CHECK(s.history.current==original);
    auto malformed=original;malformed.nodes.front().id=0;CHECK(!callbacks.apply(malformed,error));CHECK(s.history.current==original);
    SetDlgItemTextW(f.graph,UI::Title,L"Unapplied inspector edit");CHECK(!callbacks.apply(next,error));CHECK(!callbacks.focus(original.nodes.front().id,error));CHECK(s.propertiesDirty);CHECK(UI::ApplyProperties(s));
    // Each integrated tool opens its own hidden immutable preview; merely
    // opening/closing a review never commits a graph or native edit.
    auto before=s.history.current;auto history=s.history.undo.size();
    for(auto tool:{UI::AdvancedFeature::Impact,UI::AdvancedFeature::Layout,UI::AdvancedFeature::Refactor,UI::AdvancedFeature::Coverage}){HWND window=UI::OpenAdvancedTool(s,tool,false);CHECK(window&&!IsWindowVisible(window));CHECK(s.history.current==before&&s.history.undo.size()==history);CHECK(DestroyWindow(window));}
    auto incoming=before;incoming.nodes.back().title=L"Incoming collaborator note";HWND merge=UI::OpenMergeReview(s,original,incoming,false);CHECK(merge&&!IsWindowVisible(merge));CHECK(s.history.current==before);DestroyWindow(merge);
    // Exercise each mutating UI through the actual shared graph history seam.
    auto transactions=s.history.undo.size();HWND layout=UI::OpenAdvancedTool(s,UI::AdvancedFeature::Layout,false);CHECK(layout);auto* layoutState=CKWTQuestEditingUI::Get(layout);CHECK(layoutState&&layoutState->preview.ok&&!layoutState->preview.changes.empty());CKWTQuestEditingUI::Commit(layout);CHECK(!IsWindow(layout));CHECK(s.history.undo.size()==transactions+1);CHECK(s.history.Undo());UI::Refresh(s);CHECK(s.history.current==before);
    HWND refactor=UI::OpenAdvancedTool(s,UI::AdvancedFeature::Refactor,false);CHECK(refactor);SetDlgItemTextW(refactor,CKWTQuestEditingUI::Value,L"12");auto* editState=CKWTQuestEditingUI::Get(refactor);CHECK(editState);CKWTQuestEditingUI::GeneratePreview(*editState);CHECK(editState->preview.ok);CKWTQuestEditingUI::Commit(refactor);CHECK(!IsWindow(refactor));CHECK(s.history.current.Find(s.primary)->index==12);CHECK(s.history.undo.size()==transactions+1);CHECK(s.history.Undo());UI::Refresh(s);CHECK(s.history.current==before);
    auto conflicting=original;conflicting.nodes.front().title=L"Incoming title selected explicitly";merge=UI::OpenMergeReview(s,original,conflicting,false);CHECK(merge);auto* mergeState=CKWTQuestChangesUI::Get(merge);CHECK(mergeState&&!mergeState->result.ready);CHECK(CKWTQuestChangesUI::ResolveSelected(*mergeState,CKWTQuestChanges::Choice::Incoming));CHECK(CKWTQuestChangesUI::ApplyMerge(*mergeState));CHECK(!IsWindow(merge));CHECK(s.history.current.nodes.front().title==conflicting.nodes.front().title);CHECK(s.history.undo.size()==transactions+1);CHECK(s.history.Undo());UI::Refresh(s);CHECK(s.history.current==before);
    auto closedCallbacks=UI::CaptureToolCallbacks(s);s.closing=true;DestroyWindow(f.graph);CHECK(!closedCallbacks.apply(before,error));CHECK(!closedCallbacks.focus(before.nodes.front().id,error));
}
void CheckNativeComparison(){Fixture f;auto& s=f.S();
    CHECK(GetDlgItem(f.graph,UI::Walkthrough));CHECK(GetDlgItem(f.graph,UI::CompareNative));
    CHECK(UI::AddCard(f.graph,{CKWTQuest::CardKind::Stage,L"CKWTGraphUITest",10,{},{}}));
    CKWTQuestReconcile::Snapshot snapshot; snapshot.questEditorId=L"CKWTGraphUITest";snapshot.kind=CKWTQuest::CardKind::Stage;snapshot.complete=true;
    snapshot.cards={{CKWTQuest::CardKind::Stage,L"CKWTGraphUITest",20,{},{}}};
    int reads{};s.callbacks.readNativePage=[&](std::wstring&)->std::optional<CKWTQuestReconcile::Snapshot>{++reads;return snapshot;};
    HWND report=UI::OpenNativeReview(s,false);CHECK(report&&!IsWindowVisible(report));
    auto* review=reinterpret_cast<UI::NativeReview*>(GetWindowLongPtrW(report,GWLP_USERDATA));CHECK(review);RECT control{};CHECK(GetWindowRect(GetDlgItem(report,1),&control)&&control.right>control.left&&control.bottom>control.top);CHECK(reads==1);CHECK(review->result.graphOnly==1&&review->result.nativeOnly==1);
    auto graphBefore=s.history.current;SendMessageW(report,WM_COMMAND,3,0);CHECK(reads==2);CHECK(s.history.current.nodes.size()==graphBefore.nodes.size()+1);CHECK(review->result.nativeOnly==0);CHECK(s.history.Undo());UI::Refresh(s);CHECK(s.history.current==graphBefore);
    // Report navigation is refused after any source edit; refresh uses a new native read.
    SendDlgItemMessageW(report,1,LB_SETCURSEL,0,0);SendMessageW(report,WM_COMMAND,MAKEWPARAM(1,LBN_DBLCLK),0);CHECK(UI::TextOf(GetDlgItem(report,4)).find(L"changed")!=std::wstring::npos);
    snapshot.cards.clear();CHECK(UI::RefreshNativeReview(*review,false));CHECK(review->snapshot.complete&&review->snapshot.cards.empty());CHECK(review->result.graphOnly==1);
    // A native callback may synchronously close the review or its graph.
    s.callbacks.readNativePage=[&](std::wstring&)->std::optional<CKWTQuestReconcile::Snapshot>{DestroyWindow(report);return snapshot;};
    CHECK(!UI::RefreshNativeReview(*review,false));CHECK(!IsWindow(report));
    s.callbacks.readNativePage=[&](std::wstring&)->std::optional<CKWTQuestReconcile::Snapshot>{s.closing=true;DestroyWindow(f.graph);return snapshot;};
    CHECK(!UI::OpenNativeReview(s,false));CHECK(!UI::Get(f.graph));
}
void CheckForcedCloseFailure(){Fixture f;auto& s=f.S();UI::AddKind(s,G::NodeKind::Note);SetDlgItemTextW(f.graph,UI::Title,L"Uncommitted draft survives owner destruction");CHECK(s.propertiesDirty);
    wchar_t previous[32768]{};DWORD count=GetEnvironmentVariableW(L"LOCALAPPDATA",previous,32768);auto blocker=f.folder/L"blocker";{std::ofstream file(blocker);file<<"not a directory";}
    CHECK(SetEnvironmentVariableW(L"LOCALAPPDATA",blocker.c_str()));CHECK(DestroyWindow(f.owner));CHECK(!IsWindow(f.owner));CHECK(IsWindow(f.graph));auto* retained=UI::Get(f.graph);CHECK(retained&&retained->owner==nullptr);CHECK(!retained->callbacks.openNative&&!retained->callbacks.bindCard);CHECK(retained->propertiesDirty);CHECK(UI::Field(*retained,UI::Title).find(L"survives")!=std::wstring::npos);CHECK(GetWindow(f.graph,GW_OWNER)==nullptr);
    CHECK(SetEnvironmentVariableW(L"LOCALAPPDATA",count?previous:nullptr));CHECK(UI::ApplyProperties(*retained));retained->path=f.folder/L"graph.ckquest";CHECK(UI::SaveDocument(*retained));CHECK(!UI::Dirty(*retained));
}
void CheckBuilders(){
    Fixture f;auto& s=f.S();const auto empty=s.history.current;
    auto sequence=UI::OpenSequence(s,false);CHECK(sequence&&!IsWindowVisible(sequence));
    auto* p=reinterpret_cast<UI::GraphBuilder*>(GetWindowLongPtrW(sequence,GWLP_USERDATA));CHECK(p&&p->sequence);
    CHECK(!UI::ApplyBuilder(*p));CHECK(s.history.current==empty&&s.history.undo.empty());
    CHECK(UI::PreviewBuilder(*p));CHECK(s.history.current==empty&&s.history.undo.empty());CHECK(IsWindowEnabled(GetDlgItem(sequence,UI::BuilderApply)));
    SetDlgItemTextW(sequence,UI::BuilderSource,L"Find the key\r\nOpen the vault");CHECK(!UI::ApplyBuilder(*p));CHECK(!p->proposed);CHECK(s.history.current==empty);
    CHECK(UI::PreviewBuilder(*p));SendMessageW(sequence,WM_COMMAND,MAKEWPARAM(UI::BuilderSource,EN_CHANGE),reinterpret_cast<LPARAM>(GetDlgItem(sequence,UI::BuilderSource)));CHECK(!p->proposed);CHECK(!IsWindowEnabled(GetDlgItem(sequence,UI::BuilderApply)));
    CHECK(UI::PreviewBuilder(*p));auto proposed=*p->proposed;auto ids=p->created;
    CHECK(UI::ApplyBuilder(*p));CHECK(s.history.current==proposed&&s.history.undo.size()==1);CHECK(s.selected.size()==ids.size());CHECK(!UI::ApplyBuilder(*p));
    CHECK(!G::HasErrors(G::Validate(s.history.current)));CHECK(s.history.Undo());UI::Refresh(s);CHECK(s.history.current==empty);CHECK(s.history.Redo());UI::Refresh(s);DestroyWindow(sequence);
    sequence=UI::OpenSequence(s,false);p=reinterpret_cast<UI::GraphBuilder*>(GetWindowLongPtrW(sequence,GWLP_USERDATA));CHECK(UI::PreviewBuilder(*p));
    auto edited=s.history.current;edited.nodes.front().title=L"Changed after preview";s.history.Commit(edited);UI::Refresh(s);CHECK(!UI::ApplyBuilder(*p));CHECK(s.history.current==edited);DestroyWindow(sequence);
    sequence=UI::OpenSequence(s,false);p=reinterpret_cast<UI::GraphBuilder*>(GetWindowLongPtrW(sequence,GWLP_USERDATA));CHECK(UI::PreviewBuilder(*p));
    s.primary=s.history.current.nodes.front().id;s.selected={s.primary};UI::Refresh(s);SetDlgItemTextW(s.window,UI::Title,L"Pending edit");CHECK(!UI::ApplyBuilder(*p));CHECK(s.propertiesDirty);DestroyWindow(sequence);s.propertiesDirty=false;UI::Refresh(s);
    auto block=G::StationJourneyTemplate(L"AnotherQuest");auto window=UI::OpenBlock(s,G::Encode(block),L"Journey block",false);CHECK(window&&!IsWindowVisible(window));
    p=reinterpret_cast<UI::GraphBuilder*>(GetWindowLongPtrW(window,GWLP_USERDATA));CHECK(p&&!p->sequence);const auto before=s.history.current;auto undo=s.history.undo.size();
    SetDlgItemTextW(window,UI::BuilderPrefix,L"Chapter2_");SetDlgItemTextW(window,UI::BuilderStage,L"100");SetDlgItemTextW(window,UI::BuilderObjective,L"100");
    CHECK(UI::PreviewBuilder(*p));CHECK(s.history.current==before);CHECK(UI::TextOf(GetDlgItem(window,UI::BuilderReport),4*1024*1024).find(L"Chapter2_IntroScene")!=std::wstring::npos);
    auto inserted=p->created;CHECK(UI::ApplyBuilder(*p));CHECK(s.history.undo.size()==undo+1);for(const auto& n:before.nodes)CHECK(s.history.current.Find(n.id)&&*s.history.current.Find(n.id)==n);
    CHECK(!G::HasErrors(G::Validate(s.history.current)));CHECK(s.selected.size()==inserted.size());CHECK(f.opened==0&&f.bound==0);CHECK(s.history.Undo());UI::Refresh(s);CHECK(s.history.current==before);DestroyWindow(window);
    window=UI::OpenBlock(s,G::Encode(block),L"Bad input",false);p=reinterpret_cast<UI::GraphBuilder*>(GetWindowLongPtrW(window,GWLP_USERDATA));
    SetDlgItemTextW(window,UI::BuilderSpacing,L"0");CHECK(!UI::PreviewBuilder(*p));CHECK(!UI::ApplyBuilder(*p));CHECK(s.history.current==before);DestroyWindow(window);
    sequence=UI::OpenSequence(s,false);CHECK(sequence);s.saved=s.history.current;s.closing=true;DestroyWindow(f.graph);CHECK(!IsWindow(sequence));
}
void CheckHubAndOutlineFiles(){
    Fixture f;auto& s=f.S();auto before=s.history.current;
    auto hub=UI::OpenHub(s,false);CHECK(hub&&!IsWindowVisible(hub));
    auto* h=reinterpret_cast<UI::Hub*>(GetWindowLongPtrW(hub,GWLP_USERDATA));CHECK(h);
    CHECK(SendDlgItemMessageW(hub,UI::HubList,LB_GETCOUNT,0,0)==std::size(UI::HubActions));
    SetDlgItemTextW(hub,UI::HubSearch,L"investigation");UI::FilterHub(*h);CHECK(SendDlgItemMessageW(hub,UI::HubList,LB_GETCOUNT,0,0)==1);
    CHECK(UI::TextOf(GetDlgItem(hub,UI::HubDescription)).find(L"witnesses")!=std::wstring::npos);
    SetDlgItemTextW(hub,UI::HubSearch,L"no such tool qzx");UI::FilterHub(*h);CHECK(!IsWindowEnabled(GetDlgItem(hub,UI::HubOpen)));
    CHECK(!UI::RunHub(*h,5,false));CHECK(s.history.current==before);CHECK(UI::TextOf(GetDlgItem(hub,UI::HubStatus)).find(L"Select")!=std::wstring::npos);
    for(unsigned action:{0u,2u,3u,4u}){auto window=UI::RunHub(*h,action,false);CHECK(window&&!IsWindowVisible(window));auto* builder=reinterpret_cast<UI::GraphBuilder*>(GetWindowLongPtrW(window,GWLP_USERDATA));CHECK(UI::PreviewBuilder(*builder));CHECK(s.history.current==before);DestroyWindow(window);}
    auto outline=UI::RunHub(*h,1,false);CHECK(outline);auto text=L"stage 10 Find the key — Võti\r\nshow 10 Search the room\r\n";
    SetDlgItemTextW(outline,UI::OutlineText,text);auto path=f.folder/L"outline.txt";CHECK(UI::OutlineFile(outline,true,path));SetDlgItemTextW(outline,UI::OutlineText,L"different");CHECK(UI::OutlineFile(outline,false,path));CHECK(UI::TextOf(GetDlgItem(outline,UI::OutlineText))==text);CHECK(s.history.current==before);
    auto bad=f.folder/L"invalid-utf8.txt";CKWTQuestAuthoring::Write(bad,"\xff\xfe");CHECK(!UI::OutlineFile(outline,false,bad));CHECK(UI::TextOf(GetDlgItem(outline,UI::OutlineText))==text);
    DestroyWindow(outline);std::filesystem::remove(path);std::filesystem::remove(bad);
    auto stale=*h;DestroyWindow(hub);s.saved=s.history.current;s.closing=true;DestroyWindow(f.graph);CHECK(!UI::RunHub(stale,0,false));
}
void CheckBuildout(){Fixture f;auto& s=f.S();
    // Every typed action is offered; quest-level actions disable the target picker.
    CHECK(SendDlgItemMessageW(f.graph,UI::Action,CB_GETCOUNT,0,0)==static_cast<LRESULT>(G::ActionKindCount));
    auto choose=[&](G::ActionKind kind){SendDlgItemMessageW(f.graph,UI::Action,CB_SETCURSEL,static_cast<int>(kind),0);SendMessageW(f.graph,WM_COMMAND,MAKEWPARAM(UI::Action,CBN_SELCHANGE),reinterpret_cast<LPARAM>(GetDlgItem(f.graph,UI::Action)));};
    UI::AddKind(s,G::NodeKind::Action);choose(G::ActionKind::HideObjective);CHECK(IsWindowEnabled(GetDlgItem(f.graph,UI::Target)));
    choose(G::ActionKind::CompleteQuest);CHECK(!IsWindowEnabled(GetDlgItem(f.graph,UI::Target)));CHECK(UI::ApplyProperties(s));CHECK(s.history.current.Find(s.primary)->action==G::ActionKind::CompleteQuest);CHECK(!IsWindowEnabled(GetDlgItem(f.graph,UI::Target)));
    auto empty=G::EmptyTemplate(L"CKWTGraphUITest");s.history.Reset(empty);s.saved=empty;s.primary=0;s.selected.clear();UI::Refresh(s);
    // Outline: Check never edits; Apply is one undo step; re-apply is a no-op; refusals keep the graph.
    HWND outline=UI::OpenOutline(s,false);CHECK(outline&&!IsWindowVisible(outline));
    CHECK(UI::TextOf(GetDlgItem(outline,UI::OutlineText))==CKWTQuestBuildout::OutlineExample);
    auto report=[&]{return UI::TextOf(GetDlgItem(outline,UI::OutlineReport));};
    SendMessageW(outline,WM_COMMAND,UI::OutlineCheck,0);CHECK(s.history.current==empty&&s.history.undo.empty());CHECK(report().find(L"Ready: creates")!=std::wstring::npos);
    SendMessageW(outline,WM_COMMAND,UI::OutlineApply,0);CHECK(s.history.undo.size()==1);CHECK(report().find(L"Applied.")==0);
    const auto applied=s.history.current;CHECK(s.selected.size()==applied.nodes.size());CHECK(!G::HasErrors(G::Validate(applied)));CHECK(UI::Dirty(s));
    SendMessageW(outline,WM_COMMAND,UI::OutlineApply,0);CHECK(s.history.undo.size()==1&&s.history.current==applied);CHECK(report().find(L"Nothing to apply")==0);
    SetDlgItemTextW(outline,UI::OutlineText,L"stage 10\r\nbogus\r\n");SendMessageW(outline,WM_COMMAND,UI::OutlineApply,0);CHECK(s.history.current==applied);CHECK(report().find(L"Line 2: Unknown directive")!=std::wstring::npos);
    SendMessageW(outline,WM_CLOSE,0,0);CHECK(!IsWindow(outline));CHECK(s.outline==L"stage 10\r\nbogus\r\n");
    outline=UI::OpenOutline(s,false);CHECK(UI::TextOf(GetDlgItem(outline,UI::OutlineText))==s.outline);
    SendMessageW(outline,WM_COMMAND,UI::OutlineInsertExample,0);CHECK(UI::TextOf(GetDlgItem(outline,UI::OutlineText))==CKWTQuestBuildout::OutlineExample);DestroyWindow(outline);
    CHECK(s.history.Undo());UI::Refresh(s);CHECK(s.history.current==empty);CHECK(s.history.Redo());UI::Refresh(s);
    // Checklist: generated from the live graph, refreshed on demand, saved as UTF-8 text.
    HWND checklist=UI::OpenAdvancedTool(s,UI::AdvancedFeature::Checklist,false);CHECK(checklist&&!IsWindowVisible(checklist));CHECK(s.history.current==applied);
    auto* review=reinterpret_cast<UI::ChecklistReview*>(GetWindowLongPtrW(checklist,GWLP_USERDATA));CHECK(review);
    CHECK(UI::TextOf(GetDlgItem(checklist,UI::ChecklistText),4*1024*1024)==review->text);CHECK(review->text.find(L"--- Stage 30 — Return with the holotape ---")!=std::wstring::npos);
    auto path=f.folder/L"checklist.txt";CHECK(UI::SaveChecklist(*review,path));
    {std::ifstream file(path,std::ios::binary);std::string bytes((std::istreambuf_iterator<char>(file)),std::istreambuf_iterator<char>());CHECK(bytes.rfind("\xEF\xBB\xBF",0)==0);CHECK(G::FromUtf8(std::string_view(bytes).substr(3))==review->text);}
    std::error_code ignored;std::filesystem::remove(path,ignored);
    auto renamed=s.history.current;for(auto& n:renamed.nodes)if(n.kind==G::NodeKind::Stage&&n.index==10)n.title=L"Renamed opening stage";s.history.Commit(renamed);UI::Refresh(s);
    CHECK(review->text.find(L"Renamed opening stage")==std::wstring::npos);SendMessageW(checklist,WM_COMMAND,UI::ChecklistRefresh,0);CHECK(review->text.find(L"[ ] Stage 10 — Renamed opening stage")!=std::wstring::npos);
    s.primary=s.history.current.nodes.front().id;s.selected={s.primary};UI::Refresh(s);
    SetDlgItemTextW(f.graph,UI::Title,L"Pending inspector edit");CHECK(s.propertiesDirty);CHECK(UI::RefreshChecklist(*review));CHECK(!s.propertiesDirty);CHECK(review->text.find(L"Pending inspector edit")!=std::wstring::npos);
    DestroyWindow(checklist);CHECK(!IsWindow(checklist));
}
bool SaveBitmap(HWND window,const std::filesystem::path& path){HWND foreground=GetForegroundWindow();SetWindowPos(window,HWND_BOTTOM,-30000,-30000,0,0,SWP_NOSIZE|SWP_NOACTIVATE|SWP_SHOWWINDOW);RedrawWindow(window,nullptr,nullptr,RDW_INVALIDATE|RDW_ALLCHILDREN|RDW_UPDATENOW);CHECK(GetForegroundWindow()==foreground);RECT r{};GetWindowRect(window,&r);int width=r.right-r.left,height=r.bottom-r.top;HDC dc=GetDC(nullptr),memory=CreateCompatibleDC(dc);BITMAPINFO info{};info.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);info.bmiHeader.biWidth=width;info.bmiHeader.biHeight=-height;info.bmiHeader.biPlanes=1;info.bmiHeader.biBitCount=32;info.bmiHeader.biCompression=BI_RGB;void* pixels{};HBITMAP bitmap=CreateDIBSection(dc,&info,DIB_RGB_COLORS,&pixels,nullptr,0);if(!bitmap){DeleteDC(memory);ReleaseDC(nullptr,dc);return false;}auto old=SelectObject(memory,bitmap);RECT client{};GetClientRect(window,&client);FillRect(memory,&client,reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1));SendMessageW(window,WM_PRINT,reinterpret_cast<WPARAM>(memory),PRF_CLIENT|PRF_NONCLIENT|PRF_ERASEBKGND|PRF_CHILDREN);bool printed=true;auto* state=UI::Get(window);if(state){POINT point{};MapWindowPoints(state->canvas,window,&point,1);POINT clientOrigin{};ClientToScreen(window,&clientOrigin);point.x+=clientOrigin.x-r.left;point.y+=clientOrigin.y-r.top;SaveDC(memory);SetViewportOrgEx(memory,point.x,point.y,nullptr);RECT canvas{};GetClientRect(state->canvas,&canvas);IntersectClipRect(memory,0,0,canvas.right,canvas.bottom);UI::PaintCanvas(*state,memory,canvas);RestoreDC(memory,-1);}std::ofstream file(path,std::ios::binary);BITMAPFILEHEADER header{};header.bfType=0x4d42;header.bfOffBits=sizeof(header)+sizeof(BITMAPINFOHEADER);header.bfSize=header.bfOffBits+static_cast<DWORD>(width*height*4);file.write(reinterpret_cast<char*>(&header),sizeof(header));file.write(reinterpret_cast<char*>(&info.bmiHeader),sizeof(info.bmiHeader));file.write(static_cast<char*>(pixels),static_cast<std::streamsize>(width)*height*4);bool ok=file.good()&&printed;SelectObject(memory,old);DeleteObject(bitmap);DeleteDC(memory);ReleaseDC(nullptr,dc);return ok;}
void Preview(const wchar_t* path){Fixture f;auto& s=f.S();s.history.Reset(G::StationJourneyTemplate(L"CKWTGraphUITest"));s.saved=s.history.current;s.primary=s.history.current.nodes.front().id;s.selected={s.primary};UI::Refresh(s);CHECK(SaveBitmap(f.graph,path));auto folder=std::filesystem::path(path).parent_path();HWND preview=UI::FragmentPreview(s,false);CHECK(preview);CHECK(SaveBitmap(preview,folder/L"quest-preflight-preview.bmp"));DestroyWindow(preview);s.callbacks.readNativePage=[](std::wstring&)->std::optional<CKWTQuestReconcile::Snapshot>{CKWTQuestReconcile::Snapshot native;native.questEditorId=L"CKWTGraphUITest";native.kind=CKWTQuest::CardKind::Stage;native.complete=true;native.cards={{CKWTQuest::CardKind::Stage,L"CKWTGraphUITest",10,{},{}},{CKWTQuest::CardKind::Stage,L"CKWTGraphUITest",99,{},{}}};return native;};HWND report=UI::OpenNativeReview(s,false);CHECK(report);CHECK(SaveBitmap(report,folder/L"quest-native-comparison-preview.bmp"));DestroyWindow(report);}
void AdvancedPreviews(const std::filesystem::path& folder){Fixture f;auto& s=f.S();
    auto base=G::StationJourneyTemplate(L"CKWTGraphUITest");s.history.Reset(base);s.saved=base;s.primary=base.nodes.front().id;s.selected={s.primary};
    auto changed=base;changed.nodes.front().title=L"Meet the station attendant";for(auto& n:changed.nodes)if(n.kind==G::NodeKind::Objective)n.index=15;s.history.Commit(changed);UI::Refresh(s);
    for(auto item:{std::pair{UI::AdvancedFeature::Impact,L"quest-impact-preview.bmp"},{UI::AdvancedFeature::Layout,L"quest-layout-preview.bmp"},{UI::AdvancedFeature::Refactor,L"quest-refactor-preview.bmp"}}){auto window=UI::OpenAdvancedTool(s,item.first,false);CHECK(window);CHECK(SaveBitmap(window,folder/item.second));DestroyWindow(window);}
    auto incoming=base;incoming.nodes.front().title=L"Ask the attendant about train service";auto merge=UI::OpenMergeReview(s,base,incoming,false);CHECK(merge);CHECK(SaveBitmap(merge,folder/L"quest-merge-preview.bmp"));DestroyWindow(merge);
    auto coverageDoc=G::EmptyTemplate(L"CKWTGraphUITest");auto start=G::AddNode(coverageDoc,G::NodeKind::Stage).id;coverageDoc.Find(start)->index=10;auto objective=G::AddNode(coverageDoc,G::NodeKind::Objective).id;coverageDoc.Find(objective)->index=10;auto condition=G::AddNode(coverageDoc,G::NodeKind::Condition).id;coverageDoc.Find(condition)->text=L"GetStageDone(5)";
    auto complete=G::AddNode(coverageDoc,G::NodeKind::Action).id;coverageDoc.Find(complete)->action=G::ActionKind::CompleteObjective;coverageDoc.Find(complete)->target=objective;auto fail=G::AddNode(coverageDoc,G::NodeKind::Action).id;coverageDoc.Find(fail)->action=G::ActionKind::FailObjective;coverageDoc.Find(fail)->target=objective;G::AddEdge(coverageDoc,start,condition);G::AddEdge(coverageDoc,condition,complete,G::EdgeKind::True);G::AddEdge(coverageDoc,condition,fail,G::EdgeKind::False);
    s.history.Reset(coverageDoc);s.saved=coverageDoc;s.primary=start;s.selected={start};UI::Refresh(s);auto coverage=UI::OpenAdvancedTool(s,UI::AdvancedFeature::Coverage,false);CHECK(coverage);
    for(int i=0;i<30;++i){MSG message{};while(PeekMessageW(&message,nullptr,0,0,PM_REMOVE)){TranslateMessage(&message);DispatchMessageW(&message);}Sleep(10);}CHECK(SaveBitmap(coverage,folder/L"quest-coverage-preview.bmp"));DestroyWindow(coverage);
    auto empty=G::EmptyTemplate(L"CKWTGraphUITest");s.history.Reset(empty);s.saved=empty;s.primary=0;s.selected.clear();UI::Refresh(s);
    auto hub=UI::OpenHub(s,false);CHECK(hub);CHECK(SaveBitmap(hub,folder/L"quest-tool-launcher.bmp"));DestroyWindow(hub);
    auto sequence=UI::OpenSequence(s,false);CHECK(sequence);CheckDlgButton(sequence,UI::BuilderFailure,BST_CHECKED);SendMessageW(sequence,WM_COMMAND,UI::BuilderPreview,0);CHECK(SaveBitmap(sequence,folder/L"quest-sequence-preview.bmp"));DestroyWindow(sequence);
    auto instance=UI::OpenBlock(s,G::Encode(G::StationJourneyTemplate(L"ExampleQuest")),L"Reusable station chapter",false);CHECK(instance);SetDlgItemTextW(instance,UI::BuilderPrefix,L"Chapter2_");SendMessageW(instance,WM_COMMAND,UI::BuilderPreview,0);CHECK(SaveBitmap(instance,folder/L"quest-block-preview.bmp"));DestroyWindow(instance);
    auto outline=UI::OpenOutline(s,false);CHECK(outline);SendMessageW(outline,WM_COMMAND,UI::OutlineCheck,0);CHECK(SaveBitmap(outline,folder/L"quest-outline-preview.bmp"));SendMessageW(outline,WM_COMMAND,UI::OutlineApply,0);DestroyWindow(outline);
    CHECK(SaveBitmap(f.graph,folder/L"quest-outline-graph-preview.bmp"));
    auto checklist=UI::OpenAdvancedTool(s,UI::AdvancedFeature::Checklist,false);CHECK(checklist);CHECK(SaveBitmap(checklist,folder/L"quest-checklist-preview.bmp"));DestroyWindow(checklist);
}
int wmain(int argc,wchar_t** argv){INITCOMMONCONTROLSEX init{sizeof(init),ICC_LISTVIEW_CLASSES|ICC_TAB_CLASSES};CHECK(InitCommonControlsEx(&init));CheckTargetsAndCards();CheckTextPersistenceAndHistory();CheckFragmentSnapshot();CheckAdvancedTools();CheckNativeComparison();CheckForcedCloseFailure();CheckBuildout();CheckBuilders();CheckHubAndOutlineFiles();if(argc==2){Preview(argv[1]);AdvancedPreviews(std::filesystem::path(argv[1]).parent_path());}if(argc==3&&std::wstring_view(argv[1])==L"--compiler")CheckPreflightIntegration(argv[2]);CHECK(UI::Windows.empty());std::cout<<Checks<<" quest graph UI checks passed\n";return 0;}



