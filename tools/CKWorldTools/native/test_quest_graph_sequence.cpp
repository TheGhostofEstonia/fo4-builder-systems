#include "quest_graph_sequence.h"
#include <cstdio>
#include <cstdlib>
namespace G=CKWTQuestGraph;namespace S=CKWTQuestSequence;
namespace {
int checks{};
#define CHECK(...) do{++checks;if(!(__VA_ARGS__)){std::fprintf(stderr,"Sequence failure at line %d\n",__LINE__);std::exit(1);}}while(false)
const G::Node* Indexed(const G::Document& d,G::NodeKind kind,unsigned index){for(const auto& n:d.nodes)if(n.kind==kind&&n.index==index)return &n;return nullptr;}
bool Has(const std::wstring& text,std::wstring_view part){return text.find(part)!=std::wstring::npos;}
bool Issue(const CKWTQuestBuildout::OutlineResult& r,std::wstring_view part){return std::any_of(r.issues.begin(),r.issues.end(),[&](const auto& issue){return Has(issue.message,part);});}
void Sequence(){
    const auto empty=G::EmptyTemplate(L"QS_Sequence");const auto before=empty;
    S::Options options;options.failure=true;
    auto r=S::Build(empty,L"  Meet the informant  \r\n\r\nRecover the holotape\nReturn to the informant\n",options);
    CHECK(r.ok&&r.issues.empty()&&r.reused==0&&empty==before);CHECK(r.created.size()==17&&r.document.nodes.size()==17);
    CHECK(!G::HasErrors(G::Validate(r.document)));CHECK(G::Decode(G::Encode(r.document))==r.document);
    auto first=Indexed(r.document,G::NodeKind::Stage,10),second=Indexed(r.document,G::NodeKind::Stage,20),third=Indexed(r.document,G::NodeKind::Stage,30);
    auto success=Indexed(r.document,G::NodeKind::Stage,40),failure=Indexed(r.document,G::NodeKind::Stage,50);
    CHECK(first&&second&&third&&success&&failure);CHECK(first->entry&&!second->entry&&!failure->entry);CHECK(success->terminal&&failure->terminal&&!third->terminal);
    CHECK(first->title==L"Meet the informant");CHECK(Indexed(r.document,G::NodeKind::Objective,30)->title==L"Return to the informant");
    CHECK(G::CompileFragment(r.document,first->id).code.ends_with(L"SetObjectiveDisplayed(10, true)\r\n"));
    CHECK(G::CompileFragment(r.document,second->id).code.ends_with(L"SetObjectiveCompleted(10, true)\r\nSetObjectiveDisplayed(20, true)\r\n"));
    CHECK(G::CompileFragment(r.document,success->id).code.ends_with(L"SetObjectiveCompleted(30, true)\r\nCompleteQuest()\r\n"));
    CHECK(G::CompileFragment(r.document,failure->id).code.ends_with(L"FailAllObjectives()\r\nStop()\r\n"));
    for(const auto& edge:r.document.edges)CHECK(edge.to!=failure->id);
    for(const auto& node:r.document.nodes)CHECK(node.kind!=G::NodeKind::Action||node.action!=G::ActionKind::SetStage);
    // Applying a sequence is one history transaction; the model never mutates its input.
    G::History history;history.Reset(empty);CHECK(history.Commit(r.document));CHECK(history.Undo()&&history.current==empty);CHECK(history.Redo()&&history.current==r.document);
    auto collision=S::Build(r.document,L"A new task",options);CHECK(!collision.ok&&collision.document==r.document&&collision.created.empty());CHECK(Issue(collision,L"Stage 10 already exists"));CHECK(Issue(collision,L"Objective 10 already exists"));
}
void EndingsAndExisting(){
    auto existing=G::EmptyTemplate(L"QS_Existing");auto old=G::AddNode(existing,G::NodeKind::Stage).id;existing.Find(old)->title=L"Keep me";auto before=existing;
    S::Options o;o.stageStart=100;o.objectiveStart=200;o.spacing=5;o.success=false;o.failure=true;
    auto r=S::Build(existing,L"Task A\nTask B",o);CHECK(r.ok&&existing==before&&r.created.size()==10);CHECK(*r.document.Find(old)==*before.Find(old));
    CHECK(!Indexed(r.document,G::NodeKind::Stage,100)->entry);CHECK(!Indexed(r.document,G::NodeKind::Stage,105)->terminal);CHECK(Indexed(r.document,G::NodeKind::Stage,110)->terminal);
    auto failure=Indexed(r.document,G::NodeKind::Stage,110);for(const auto& e:r.document.edges)CHECK(e.to!=failure->id);
    CHECK(G::CompileFragment(r.document,Indexed(r.document,G::NodeKind::Stage,105)->id).code.ends_with(L"SetObjectiveCompleted(200, true)\r\nSetObjectiveDisplayed(205, true)\r\n"));
    o.failure=false;auto open=S::Build(existing,L"Only task",o);CHECK(open.ok&&open.created.size()==3);CHECK(!Indexed(open.document,G::NodeKind::Stage,100)->terminal);
    o.success=true;auto complete=S::Build(existing,L"Only task",o);CHECK(complete.ok&&complete.created.size()==6);CHECK(Indexed(complete.document,G::NodeKind::Stage,105)->terminal);
    // A nonempty graph with no entry gains exactly one entry, using the existing node rule.
    existing.Find(old)->entry=false;r=S::Build(existing,L"Task",o);CHECK(r.ok&&Indexed(r.document,G::NodeKind::Stage,100)->entry);
}
void Bounds(){
    const auto empty=G::EmptyTemplate(L"QS_Bounds");
    CHECK(!S::Build(empty,L"\r\n \n\t").ok);CHECK(!S::Build(empty,std::wstring(257,L'x')).ok);
    CHECK(!S::Build(empty,L"Bad\ttitle").ok);CHECK(!S::Build(empty,std::wstring_view(L"Bad\0title",9)).ok);
    CHECK(!S::Build(empty,std::wstring(CKWTQuestBuildout::MaxOutlineCharacters+1,L' ')).ok);
    CHECK(!S::Build(empty,std::wstring(CKWTQuestBuildout::MaxOutlineLines,L'\n')).ok);
    std::wstring tooMany;for(std::size_t i=0;i<=S::MaxTasks;++i)tooMany+=L"Task\n";CHECK(!S::Build(empty,tooMany).ok);
    S::Options o;o.spacing=0;CHECK(!S::Build(empty,L"Task",o).ok);o.spacing=UINT32_MAX;CHECK(!S::Build(empty,L"Task",o).ok);
    o={};o.stageStart=65535;CHECK(!S::Build(empty,L"Task",o).ok);o.stageStart=UINT32_MAX;CHECK(!S::Build(empty,L"Task",o).ok);
    o={};o.objectiveStart=65536;CHECK(!S::Build(empty,L"Task",o).ok);o.objectiveStart=65535;auto edge=S::Build(empty,L"Task",o);CHECK(edge.ok&&Indexed(edge.document,G::NodeKind::Objective,65535));
    CHECK(!S::Build(empty,L"Task A\nTask B",o).ok);
    o={};o.stageStart=65534;o.success=false;CHECK(S::Build(empty,L"Task",o).ok);o.success=true;CHECK(!S::Build(empty,L"Task",o).ok);
    o={};o.stageStart=65533;o.spacing=1;o.failure=true;CHECK(!S::Build(empty,L"Task",o).ok);o.stageStart=65532;CHECK(S::Build(empty,L"Task",o).ok);
    auto full=empty;while(full.nodes.size()<G::MaxNodes-2)G::AddNode(full,G::NodeKind::Note);auto refused=S::Build(full,L"Task");CHECK(!refused.ok&&refused.document==full&&refused.created.empty()&&Issue(refused,L"capacity"));
    auto ids=empty;ids.nextId=UINT32_MAX-2;refused=S::Build(ids,L"Task");CHECK(!refused.ok&&refused.document==ids&&Issue(refused,L"capacity"));
    auto malformed=empty;malformed.questEditorId=L"bad id";CHECK(!S::Build(malformed,L"Task").ok);
    // Error lines refer to the task list, including ignored blank lines.
    auto collision=empty;G::AddNode(collision,G::NodeKind::Stage).index=20;refused=S::Build(collision,L"First\n\nSecond");CHECK(!refused.ok);CHECK(std::any_of(refused.issues.begin(),refused.issues.end(),[](const auto& i){return i.line==3&&Has(i.message,L"Stage 20");}));
    std::wstring maximum;for(std::size_t i=0;i<S::MaxTasks;++i)maximum+=L"Task "+std::to_wstring(i+1)+L"\n";
    auto largest=S::Build(empty,maximum);CHECK(largest.ok&&largest.created.size()==S::MaxTasks*4+2);CHECK(!G::HasErrors(G::Validate(largest.document)));CHECK(G::Decode(G::Encode(largest.document))==largest.document);
}
}
int main(){Sequence();EndingsAndExisting();Bounds();std::printf("Quest sequence: %d checks passed\n",checks);return 0;}
