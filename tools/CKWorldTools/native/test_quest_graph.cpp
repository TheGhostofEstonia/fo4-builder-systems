#include "quest_graph.h"
#include <cstdio>
#include <cstdlib>
using namespace CKWTQuestGraph;
namespace {
int checks{};
void Check(bool value,int line){++checks;if(!value){std::fprintf(stderr,"Graph failure at line%d\n",line);std::exit(1);}}
#define CHECK(...) Check((__VA_ARGS__),__LINE__)
bool Contains(const std::vector<Diagnostic>& d,std::wstring_view text){return std::any_of(d.begin(),d.end(),[&](const auto& v){return v.message.find(text)!=std::wstring::npos;});}
}
int main(){
    auto graph=StationJourneyTemplate(L"QG_StationJourney");
    CHECK(!HasErrors(Validate(graph)));
    graph.nodes.front().title=L"T\u00f6\u00f6koda \u65e5\u672c \U0001f682";
    graph.nodes.back().text=L"A multiline note\r\nWith tabs\tand punctuation:1:2\nNo escaping ambiguity.";
    auto wire=Encode(graph);auto decoded=Decode(wire);
    CHECK(decoded&&*decoded==graph);
    CHECK(FromUtf8(ToUtf8(graph.nodes.front().title))==graph.nodes.front().title);
    CHECK(!Decode(wire+"trailing"));
    for(std::size_t n=0;n<wire.size();n+=17)CHECK(!Decode(std::string_view(wire).substr(0,n)));
    CHECK(!FromUtf8(std::string("\xc0\x80",2)));
    CHECK(!FromUtf8(std::string("\xed\xa0\x80",3)));
    CHECK(!FromUtf8(std::string("\xf4\x90\x80\x80",4)));
    CHECK(!FromUtf8(std::string("\xe2\x82",2)));
    CHECK(!Decode(std::string(MaxPayloadBytes+1,'x')));
    auto bad=wire;bad.replace(0,19,"CKWT Quest Graph 9\n");CHECK(!Decode(bad));
    auto minimal=EmptyTemplate(L"QG_Draft");auto draftId=AddNode(minimal,NodeKind::Action).id;
    CHECK(HasErrors(Validate(minimal)));CHECK(Decode(Encode(minimal))==minimal);
    CHECK(!CompileFragment(minimal,draftId).ok);
    auto invalid=minimal;invalid.nodes[0].x=std::numeric_limits<double>::infinity();
    bool threw=false;try{(void)Encode(invalid);}catch(const std::exception&){threw=true;}CHECK(threw);
    invalid=minimal;invalid.nodes.push_back(invalid.nodes[0]);CHECK(HasErrors(Validate(invalid)));
    invalid=graph;auto stage=std::find_if(invalid.nodes.begin(),invalid.nodes.end(),[](const auto& n){return n.kind==NodeKind::Stage;});stage->index=65535;CHECK(HasErrors(Validate(invalid)));
    invalid=graph;invalid.edges.push_back({1,999999,EdgeKind::Flow,{}});CHECK(Contains(Validate(invalid),L"missing node"));
    auto loop=EmptyTemplate(L"QG_Loop");auto a=AddNode(loop,NodeKind::Action).id,b=AddNode(loop,NodeKind::Action).id;
    loop.Find(a)->action=ActionKind::CustomFragment;loop.Find(a)->text=L"Debug.Trace(\"a\")";
    loop.Find(b)->action=ActionKind::CustomFragment;loop.Find(b)->text=L"Debug.Trace(\"b\")";
    CHECK(AddEdge(loop,a,b));CHECK(AddEdge(loop,b,a));CHECK(Contains(Validate(loop),L"cycle"));CHECK(!CompileFragment(loop,a).ok);
    auto stages=EmptyTemplate(L"QG_StageLoops");a=AddNode(stages,NodeKind::Stage).id;b=AddNode(stages,NodeKind::Stage).id;
    CHECK(AddEdge(stages,a,b));CHECK(AddEdge(stages,b,a));CHECK(!HasErrors(Validate(stages)));
    CHECK(!CompileFragment(stages,a).ok); // Native stage links are not automatic scripts.
    auto actions=EmptyTemplate(L"QG_ActionChain");a=AddNode(actions,NodeKind::Stage).id;b=AddNode(actions,NodeKind::Stage).id;
    auto act=AddNode(actions,NodeKind::Action).id;actions.Find(act)->target=b;CHECK(AddEdge(actions,a,act));
    auto emitted=CompileFragment(actions,a);CHECK(emitted.ok&&emitted.code.find(L"SetStage(20)")!=std::wstring::npos);
    auto excerpt=CopySelection(actions,{a,act});auto sourceExcerpt=Decode(excerpt);CHECK(sourceExcerpt&&sourceExcerpt->Find(act)->target==0);
    auto other=StationJourneyTemplate(L"QG_OtherQuest");auto oldSize=other.nodes.size();auto pasted=PasteSelection(other,Encode(actions));
    CHECK(pasted.size()==actions.nodes.size()&&other.nodes.size()==oldSize+pasted.size());
    CHECK(other.Find(pasted[2])->target==pasted[1]);CHECK(other.Find(pasted[0])->index!=actions.Find(a)->index);
    CHECK(!HasErrors(Validate(other)));CHECK(other.questEditorId==L"QG_OtherQuest");
    auto beforePaste=other;CHECK(PasteSelection(other,"not a graph").empty()&&other==beforePaste);
    CHECK(PasteSelection(other,Encode(actions),2000000,0).empty()&&other==beforePaste);
    auto target=EmptyTemplate(L"QG_ExternalTarget");auto pastedExcerpt=PasteSelection(target,excerpt);CHECK(target.Find(pastedExcerpt.back())->target==0);CHECK(HasErrors(Validate(target)));
    auto removable=actions;RemoveNodes(removable,{b});CHECK(removable.Find(act)->target==0&&removable.edges.size()==1);
    History history;history.Reset(actions);auto moved=actions;moved.Find(a)->x=34;CHECK(history.Commit(moved));CHECK(history.Undo()&&history.current==actions);CHECK(history.Redo()&&history.current==moved);
    CHECK(history.Undo());auto renamed=actions;renamed.Find(a)->title=L"Renamed";CHECK(history.Commit(renamed)&&history.redo.empty());CHECK(!history.Commit(renamed));
    auto aliasGraph=EmptyTemplate(L"QG_Alias");auto alias=AddNode(aliasGraph,NodeKind::Alias).id;aliasGraph.Find(alias)->binding=L"Attendant";
    auto force=AddNode(aliasGraph,NodeKind::Action).id;aliasGraph.Find(force)->action=ActionKind::ForceAliasTo;aliasGraph.Find(force)->target=alias;aliasGraph.Find(force)->binding=L"AttendantRef";
    aliasGraph.Find(force)->reference=CKWTQuest::Card{CKWTQuest::CardKind::Reference,{},0,L"MetroCell",L"Attendant [01001234]"};
    auto aliasCode=CompileFragment(aliasGraph,force);CHECK(aliasCode.ok&&aliasCode.code.find(L"Alias_Attendant.ForceRefTo(AttendantRef)")!=std::wstring::npos);
    CHECK(aliasCode.code.find(L"ObjectReference Property AttendantRef Auto")!=std::wstring::npos);
    CHECK(Decode(Encode(aliasGraph))==aliasGraph);
    aliasGraph.Find(force)->binding=L"Attendant display [01001234]";CHECK(!CompileFragment(aliasGraph,force).ok);
    aliasGraph.Find(force)->binding=L"123Invalid";CHECK(!CompileFragment(aliasGraph,force).ok);
    aliasGraph.Find(force)->binding=L"If";CHECK(!CompileFragment(aliasGraph,force).ok);
    auto deep=EmptyTemplate(L"QG_BoundedExpansion");std::uint32_t previous=0,first=0;
    for(int n=0;n<150;++n){auto id=AddNode(deep,NodeKind::Action).id;deep.Find(id)->action=ActionKind::CustomFragment;deep.Find(id)->text=L"Debug.Trace(\"step\")";if(previous)CHECK(AddEdge(deep,previous,id));else first=id;previous=id;}
    CHECK(!CompileFragment(deep,first).ok);
    std::printf("Quest graph model: %d checks passed\n",checks);
}
