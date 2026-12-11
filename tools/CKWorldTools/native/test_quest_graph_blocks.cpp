#include "quest_graph_blocks.h"
#include <cstdio>
#include <cstdlib>
namespace G=CKWTQuestGraph;namespace B=CKWTQuestBlocks;
namespace {
int checks{};
#define CHECK(...) do{++checks;if(!(__VA_ARGS__)){std::fprintf(stderr,"Block instancing failure at line %d\n",__LINE__);std::exit(1);}}while(false)
bool Has(const std::wstring& text,std::wstring_view part){return text.find(part)!=std::wstring::npos;}
std::vector<std::uint32_t> All(const G::Document& d){std::vector<std::uint32_t> ids;for(const auto& n:d.nodes)ids.push_back(n.id);return ids;}
std::uint32_t Node(G::Document& d,G::NodeKind kind,unsigned index,std::wstring binding={}){auto id=G::AddNode(d,kind).id;d.Find(id)->index=static_cast<std::uint16_t>(index);if(!binding.empty())d.Find(id)->binding=std::move(binding);return id;}
std::uint32_t Action(G::Document& d,std::uint32_t parent,G::ActionKind kind,std::uint32_t target=0){auto id=G::AddNode(d,G::NodeKind::Action).id;d.Find(id)->action=kind;d.Find(id)->target=target;CHECK(G::AddEdge(d,parent,id));return id;}
G::Document Example(){
    auto d=G::EmptyTemplate(L"QB_Block");auto s10=Node(d,G::NodeKind::Stage,10),s20=Node(d,G::NodeKind::Stage,20),o10=Node(d,G::NodeKind::Objective,10);
    auto alias=Node(d,G::NodeKind::Alias,0,L"Guard"),scene=Node(d,G::NodeKind::Scene,0,L"Meeting");
    Action(d,s10,G::ActionKind::ShowObjective,o10);Action(d,s10,G::ActionKind::SetStage,s20);Action(d,s10,G::ActionKind::StartScene,scene);
    auto force=Action(d,s10,G::ActionKind::ForceAliasTo,alias);d.Find(force)->binding=L"GuardRef";
    auto condition=Node(d,G::NodeKind::Condition,0);d.Find(condition)->text=L"Alias_Guard.GetActorReference().IsDead()";CHECK(G::AddEdge(d,s20,condition));
    auto complete=Node(d,G::NodeKind::Action,0);d.Find(complete)->action=G::ActionKind::CompleteQuest;CHECK(G::AddEdge(d,condition,complete,G::EdgeKind::False));
    d.Find(s20)->terminal=true;CHECK(!G::HasErrors(G::Validate(d)));return d;
}
void CorrectCopy(){
    const auto block=Example();const auto bytes=G::Encode(block);
    auto destination=G::EmptyTemplate(L"QB_Destination");auto oldStage=Node(destination,G::NodeKind::Stage,100),oldObjective=Node(destination,G::NodeKind::Objective,100);
    auto oldAlias=Node(destination,G::NodeKind::Alias,0,L"Guard");(void)oldAlias;
    auto original=destination;B::Options options;options.prefix=L"Chapter2_";
    auto p=B::Instantiate(destination,bytes,options);CHECK(p.ok&&p.created.size()==block.nodes.size());CHECK(destination==original);CHECK(p.document.questEditorId==original.questEditorId);
    for(const auto& n:original.nodes)CHECK(*p.document.Find(n.id)==n);CHECK(p.document.edges.size()==block.edges.size());CHECK(p.document.Find(oldStage)->index==100&&p.document.Find(oldObjective)->index==100);
    CHECK(!G::HasErrors(G::Validate(p.document)));CHECK(G::Decode(G::Encode(p.document))==p.document);
    auto first=p.document.Find(p.created[0]),second=p.document.Find(p.created[1]),objective=p.document.Find(p.created[2]),alias=p.document.Find(p.created[3]);
    CHECK(first->index==110&&second->index==120&&objective->index==110);CHECK(alias->index==1&&alias->binding==L"Chapter2_Guard");
    CHECK(!first->entry&&!second->entry);CHECK(second->terminal);
    auto fragment=G::CompileFragment(p.document,first->id);CHECK(fragment.ok);
    CHECK(Has(fragment.code,L"SetObjectiveDisplayed(110, true)"));CHECK(Has(fragment.code,L"SetStage(120)"));CHECK(Has(fragment.code,L"Chapter2_Meeting.Start()"));CHECK(Has(fragment.code,L"Alias_Chapter2_Guard.ForceRefTo(Chapter2_GuardRef)"));
    CHECK(Has(G::CompileFragment(p.document,second->id).code,L"If Alias_Chapter2_Guard.GetActorReference().IsDead()"));
    CHECK(Has(B::Describe(p),L"Stage 10 -> 110"));CHECK(Has(B::Describe(p),L"another quest"));
    // A second instance needs another namespace; a rejected plan changes nothing.
    auto again=B::Instantiate(p.document,bytes,options);CHECK(!again.ok&&again.document==p.document&&again.created.empty());CHECK(Has(again.error,L"already exists"));
    options.prefix=L"Chapter3_";auto third=B::Instantiate(p.document,bytes,options);CHECK(third.ok&&!G::HasErrors(G::Validate(third.document)));CHECK(third.document.Find(third.created[0])->index==130);
}
void EntryAndMissingTargets(){
    auto block=Example();B::Options options;options.prefix=L"Section_";
    auto empty=G::EmptyTemplate(L"QB_Block");auto p=B::Instantiate(empty,G::Encode(block),options);CHECK(p.ok&&p.document.Find(p.created.front())->entry);
    auto notes=empty;G::AddNode(notes,G::NodeKind::Note);p=B::Instantiate(notes,G::Encode(block),options);CHECK(p.ok&&p.document.Find(p.created.front())->entry);
    auto stage=block.nodes[0].id;auto target=block.nodes[1].id;auto action=Action(block,stage,G::ActionKind::SetStage,target);
    const auto partial=G::CopySelection(block,{stage,action});p=B::Instantiate(empty,partial,options);CHECK(p.ok);CHECK(p.document.Find(p.created[1])->target==0);CHECK(Has(B::Describe(p),L"target outside this block"));
    CHECK(Has(B::Describe(p),L"generated fragments stay blocked"));CHECK(!G::CompileFragment(p.document,p.created[0]).ok);
    auto custom=Action(block,stage,G::ActionKind::CustomFragment);block.Find(custom)->text=L"SetStage(20) ; keep native literal";
    auto code=G::AddNode(block,G::NodeKind::Note).id;block.Find(code)->text=L"SetStage(20)";
    p=B::Instantiate(empty,G::Encode(block),options);CHECK(p.ok);CHECK(Has(B::Describe(p),L"numeric arguments"));CHECK(p.document.Find(p.created.back())->text==L"SetStage(20)");
    auto customNew=p.created[block.nodes.size()-2];CHECK(p.document.Find(customNew)->text==L"SetStage(20) ; keep native literal");
}
void RefusalsAndBounds(){
    const auto block=Example(),empty=G::EmptyTemplate(L"QB_Block");const auto bytes=G::Encode(block);B::Options options;
    auto collision=empty;Node(collision,G::NodeKind::Scene,0,L"mEETING");auto p=B::Instantiate(collision,bytes,options);CHECK(!p.ok&&p.document==collision&&p.created.empty());CHECK(Has(p.error,L"already exists"));
    options.prefix=L"Block_";options.firstStage=65530;options.spacing=10;p=B::Instantiate(empty,bytes,options);CHECK(!p.ok&&p.document==empty);CHECK(Has(p.error,L"No free Stage"));
    options.firstStage=65534;options.spacing=1;auto single=G::EmptyTemplate(L"QB_Single");Node(single,G::NodeKind::Stage,10);Node(single,G::NodeKind::Objective,1);options.firstObjective=65535;
    p=B::Instantiate(empty,G::Encode(single),options);CHECK(p.ok&&p.document.Find(p.created[0])->index==65534&&p.document.Find(p.created[1])->index==65535);
    options.firstStage=65535;CHECK(!B::Instantiate(empty,bytes,options).ok);options.firstStage=100;options.spacing=0;CHECK(!B::Instantiate(empty,bytes,options).ok);
    options.spacing=10;options.prefix=L"bad-prefix";CHECK(!B::Instantiate(empty,bytes,options).ok);options.prefix=std::wstring(99,L'A');CHECK(!B::Instantiate(empty,bytes,options).ok);
    options.prefix=L"Block_";CHECK(!B::Instantiate(empty,"invalid",options).ok);CHECK(!B::Instantiate(empty,G::Encode(empty),options).ok);
    auto malformed=empty;malformed.questEditorId=L"bad quest";CHECK(!B::Instantiate(malformed,bytes,options).ok);
    options.dx=1000001;CHECK(!B::Instantiate(empty,bytes,options).ok);options.dx=300;
    auto full=empty;while(full.nodes.size()<G::MaxNodes)G::AddNode(full,G::NodeKind::Note);p=B::Instantiate(full,bytes,options);CHECK(!p.ok&&p.document==full);
    // Cross-type property ambiguity is rejected even though per-stage fragments might compile.
    auto ambiguous=block;for(auto& n:ambiguous.nodes)if(n.kind==G::NodeKind::Scene)n.binding=L"GuardRef";
    p=B::Instantiate(empty,G::Encode(ambiguous),options);CHECK(!p.ok&&Has(p.error,L"incompatible types"));
    // Namespace cannot silently cascade into a second existing source binding.
    auto cascade=block;Node(cascade,G::NodeKind::Scene,0,L"Block_Meeting");p=B::Instantiate(empty,G::Encode(cascade),options);CHECK(!p.ok&&Has(p.error,L"overlap another binding"));
    CHECK(Has(B::Describe(p),L"not changed"));
    auto duplicates=block;Node(duplicates,G::NodeKind::Alias,5,L"gUARD");p=B::Instantiate(empty,G::Encode(duplicates),options);CHECK(!p.ok&&p.document==empty&&Has(p.error,L"duplicate alias names"));
}
void SourceReviewAndReportLimits(){
    auto block=Example();const auto stage=block.nodes[0].id;
    const auto local=Action(block,stage,G::ActionKind::CustomFragment);block.Find(local)->text=L"Scene Meeting\r\nMeeting.Start()\r\n";
    const auto literal=Action(block,stage,G::ActionKind::CustomFragment);block.Find(literal)->text=L"Debug.Trace(\"Meeting Alias_Guard\") ; Meeting.Start()\r\nSelf.Meeting.Start()\r\nOther.Meeting.Start()\r\n";
    auto destination=Example();destination.questEditorId=L"QB_Destination";
    auto ownCode=Action(destination,destination.nodes[0].id,G::ActionKind::CustomFragment);destination.Find(ownCode)->text=L"Meeting.Start()\r\nAlias_Guard.Clear()\r\n";
    const auto original=destination;B::Options options;options.prefix=L"Copy_";
    auto p=B::Instantiate(destination,G::Encode(block),options);CHECK(p.ok);CHECK(destination==original);
    for(const auto& n:original.nodes)CHECK(*p.document.Find(n.id)==n);
    CHECK(std::equal(original.edges.begin(),original.edges.end(),p.document.edges.begin()));
    CHECK(p.document.Find(p.created[block.nodes.size()-2])->text==block.Find(local)->text);
    CHECK(Has(B::Describe(p),L"shadow"));CHECK(Has(B::Describe(p),L"foreign member"));
    auto text=p.document.Find(p.created.back())->text;
    CHECK(Has(text,L"\"Meeting Alias_Guard\""));CHECK(Has(text,L"; Meeting.Start()"));CHECK(Has(text,L"Self.Copy_Meeting.Start()"));CHECK(Has(text,L"Other.Meeting.Start()"));
    CHECK(p.document.Find(ownCode)->text==original.Find(ownCode)->text);
    // Refactor visits source for every renamed property; review rows stay unique.
    CHECK(std::set<std::wstring>(p.manualReview.begin(),p.manualReview.end()).size()==p.manualReview.size());
    B::Plan enormous;enormous.ok=true;enormous.changes={std::wstring(B::MaxReportCharacters,L'x')};enormous.manualReview={L"unreachable tail"};
    auto report=B::Describe(enormous);CHECK(report.size()<=B::MaxReportCharacters);CHECK(Has(report,L"Report truncated"));CHECK(!Has(report,L"unreachable tail"));
    enormous.ok=false;enormous.error=std::wstring(B::MaxReportCharacters+100,L'y');report=B::Describe(enormous);CHECK(report.size()<=B::MaxReportCharacters&&Has(report,L"Report truncated"));
}
}
int main(){CorrectCopy();EntryAndMissingTargets();RefusalsAndBounds();SourceReviewAndReportLimits();std::printf("Quest block instancing: %d checks passed\n",checks);return 0;}
