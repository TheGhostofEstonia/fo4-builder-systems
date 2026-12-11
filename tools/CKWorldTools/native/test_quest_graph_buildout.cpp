#include "quest_graph_buildout.h"
#include <cstdio>
#include <cstdlib>
namespace G=CKWTQuestGraph;namespace B=CKWTQuestBuildout;
namespace {
int checks{};
#define CHECK(...) do{++checks;if(!(__VA_ARGS__)){std::fprintf(stderr,"Buildout failure at line %d\n",__LINE__);std::exit(1);}}while(false)
bool Has(const std::wstring& text,std::wstring_view part){return text.find(part)!=std::wstring::npos;}
const G::Node* Indexed(const G::Document& d,G::NodeKind kind,unsigned index){for(const auto& n:d.nodes)if(n.kind==kind&&n.index==index)return &n;return nullptr;}
bool Linked(const G::Document& d,std::uint32_t from,std::uint32_t to,G::EdgeKind kind=G::EdgeKind::Flow){return std::any_of(d.edges.begin(),d.edges.end(),[&](const auto& e){return e.from==from&&e.to==to&&e.kind==kind;});}
bool IssueAt(const B::OutlineResult& r,std::size_t line,std::wstring_view text){return std::any_of(r.issues.begin(),r.issues.end(),[&](const auto& i){return i.line==line&&Has(i.message,text);});}

void ExampleOutline(){
    const auto empty=G::EmptyTemplate(L"QB_Example");
    auto r=B::BuildOutline(empty,B::OutlineExample);
    CHECK(r.ok&&r.issues.empty());CHECK(r.reused==0&&r.created.size()==r.document.nodes.size());CHECK(r.layoutNote.empty());
    const auto& d=r.document;CHECK(!G::HasErrors(G::Validate(d)));
    auto s10=Indexed(d,G::NodeKind::Stage,10),s20=Indexed(d,G::NodeKind::Stage,20),s30=Indexed(d,G::NodeKind::Stage,30),s40=Indexed(d,G::NodeKind::Stage,40),s50=Indexed(d,G::NodeKind::Stage,50);
    CHECK(s10&&s20&&s30&&s40&&s50);CHECK(s10->entry&&!s20->entry);CHECK(s40->terminal&&s50->terminal&&!s30->terminal);
    CHECK(s10->title==L"Meet the informant"&&s50->title==L"The informant is dead");
    CHECK(Indexed(d,G::NodeKind::Objective,30)->title==L"Give the holotape to the informant");
    // Planning links: next declared stage, SetStage targets, nothing after an end stage.
    CHECK(Linked(d,s10->id,s20->id)&&Linked(d,s20->id,s30->id)&&Linked(d,s30->id,s40->id)&&Linked(d,s30->id,s50->id));CHECK(!Linked(d,s40->id,s50->id));
    auto f30=G::CompileFragment(d,s30->id);CHECK(f30.ok);
    CHECK(Has(f30.code,L"SetObjectiveCompleted(20, true)\r\nIf Alias_Informant.GetActorReference().IsDead()\r\n    SetStage(50)\r\nElse\r\n    SetObjectiveDisplayed(30, true)\r\nEndIf"));
    CHECK(f30.manualDependencyNodes.size()==1);
    auto f10=G::CompileFragment(d,s10->id);CHECK(f10.ok&&Has(f10.code,L"SetObjectiveDisplayed(10, true)\r\nMeetingScene.Start()"));CHECK(f10.properties.size()==1&&f10.properties[0].type==L"Scene");
    CHECK(Has(G::CompileFragment(d,s40->id).code,L"SetObjectiveCompleted(30, true)\r\nCompleteQuest()"));
    CHECK(Has(G::CompileFragment(d,s50->id).code,L"FailAllObjectives()\r\nStop()"));
    // Every new card is placed without overlapping another.
    for(std::size_t a=0;a<d.nodes.size();++a)for(std::size_t b=a+1;b<d.nodes.size();++b){const auto& p=d.nodes[a];const auto& q=d.nodes[b];CHECK(!(std::abs(p.x-q.x)<220&&std::abs(p.y-q.y)<104));}
    CHECK(G::Decode(G::Encode(d))==d);
    auto summary=B::Describe(r);CHECK(Has(summary,L"Ready: creates "+std::to_wstring(r.created.size())));CHECK(Has(summary,L"0 validation error(s)"));

    // Applying the same outline again is a no-op that reuses every node.
    auto again=B::BuildOutline(d,B::OutlineExample);CHECK(again.ok&&again.created.empty()&&again.reused==d.nodes.size());CHECK(again.document==d);

    // Extending an applied outline only adds the new lines and leaves existing cards in place.
    std::wstring extended=std::wstring(B::OutlineExample)+L"stage 60 Epilogue\r\n  show 40 Visit the informant's grave\r\n";
    auto grown=B::BuildOutline(d,extended);CHECK(grown.ok&&grown.created.size()==3);
    for(const auto& n:d.nodes){auto* same=grown.document.Find(n.id);CHECK(same&&*same==n);}
    auto s60=Indexed(grown.document,G::NodeKind::Stage,60);CHECK(s60&&!s60->entry);CHECK(!Linked(grown.document,s50->id,s60->id));
}
void ReuseExisting(){
    auto station=G::StationJourneyTemplate(L"QB_Station");auto before=station;
    auto r=B::BuildOutline(station,L"stage 20 Ignored title for an existing stage\n  start scene introscene\n  force attendant AttendantRef\n");
    CHECK(r.ok);CHECK(r.created.size()==1);CHECK(r.reused>=3);
    auto board=Indexed(r.document,G::NodeKind::Stage,20);CHECK(board->title==L"Board the train");
    auto* force=r.document.Find(r.created[0]);CHECK(force->action==G::ActionKind::ForceAliasTo&&force->binding==L"AttendantRef");CHECK(r.document.Find(force->target)->binding==L"Attendant");CHECK(Linked(r.document,board->id,force->id));
    CHECK(!G::HasErrors(G::Validate(r.document)));CHECK(station==before);
    auto fragment=G::CompileFragment(r.document,board->id);CHECK(fragment.ok&&Has(fragment.code,L"IntroScene.Start()\r\nAlias_Attendant.ForceRefTo(AttendantRef)"));
    // Quest-level and remaining objective/alias forms.
    auto forms=B::BuildOutline(G::EmptyTemplate(L"QB_Forms"),L"STAGE 5 Setup\nobjective 7 Hidden objective\nHide 7\nset stage 6\nclear Guard\nComplete All\npapyrus Debug.Trace(\"outline\")\nstop scene Ambient\nstage 6\nend\n");
    CHECK(forms.ok);auto code=G::CompileFragment(forms.document,Indexed(forms.document,G::NodeKind::Stage,5)->id).code;
    CHECK(Has(code,L"SetObjectiveDisplayed(7, false)\r\nSetStage(6)\r\nAlias_Guard.Clear()\r\nCompleteAllObjectives()\r\nDebug.Trace(\"outline\")\r\nAmbient.Stop()"));
}
void ElseIfChains(){
    const auto empty=G::EmptyTemplate(L"QB_ElseIf");
    const std::wstring outline=L"stage 10\nif ReadyA\n show 1\nelseif ReadyB\n if Nested\n  show 2\n else\n  fail 2\n endif\nelseif ReadyC\n show 3\nelse\n show 4\nendif\ncomplete all\n";
    auto r=B::BuildOutline(empty,outline);CHECK(r.ok&&!G::HasErrors(G::Validate(r.document)));CHECK(empty.nodes.empty());
    auto fragment=G::CompileFragment(r.document,Indexed(r.document,G::NodeKind::Stage,10)->id);CHECK(fragment.ok);
    CHECK(Has(fragment.code,L"If ReadyA\r\n    SetObjectiveDisplayed(1, true)\r\nElse\r\n    If ReadyB\r\n        If Nested\r\n            SetObjectiveDisplayed(2, true)\r\n        Else\r\n            SetObjectiveFailed(2, true)\r\n        EndIf\r\n    Else\r\n        If ReadyC\r\n            SetObjectiveDisplayed(3, true)\r\n        Else\r\n            SetObjectiveDisplayed(4, true)\r\n        EndIf\r\n    EndIf\r\nEndIf\r\nCompleteAllObjectives()\r\n"));
    auto again=B::BuildOutline(r.document,outline);CHECK(again.ok&&again.created.empty()&&again.document==r.document);
    auto noElse=B::BuildOutline(empty,L"stage 10\nif First\n complete quest\nElSeIf Second\n stop quest\nendif\nshow 1\n");CHECK(noElse.ok);
    CHECK(Has(G::CompileFragment(noElse.document,Indexed(noElse.document,G::NodeKind::Stage,10)->id).code,L"If First\r\n    CompleteQuest()\r\nElse\r\n    If Second\r\n        Stop()\r\n    EndIf\r\nEndIf\r\nSetObjectiveDisplayed(1, true)"));
    auto bad=B::BuildOutline(empty,L"stage 10\nelseif MissingIf\nif A\nelse\nelseif AfterElse\nelse\nendif\nif B\nelseif (unbalanced\nendif\nendif\n");
    CHECK(!bad.ok&&bad.document==empty&&bad.created.empty());CHECK(IssueAt(bad,2,L"open 'if'"));CHECK(IssueAt(bad,5,L"before its 'else'"));CHECK(IssueAt(bad,6,L"'else' has no open"));CHECK(IssueAt(bad,9,L"balanced"));CHECK(IssueAt(bad,11,L"'endif' has no open"));
    auto unclosed=B::BuildOutline(empty,L"stage 10\nif A\nelseif B\nshow 1\n");CHECK(!unclosed.ok&&IssueAt(unclosed,2,L"no matching 'endif'"));
}
void ExplicitNext(){
    const auto empty=G::EmptyTemplate(L"QB_Next");
    const std::wstring outline=L"stage 10 Start\n show 1\n next 30\n next 40\n next 30\nstage 20 Separate branch\n end\nstage 30 Return\n setstage 40\n next 10\nstage 40 Finish\n end\n";
    auto r=B::BuildOutline(empty,outline);CHECK(r.ok&&!G::HasErrors(G::Validate(r.document)));
    const auto s10=Indexed(r.document,G::NodeKind::Stage,10),s20=Indexed(r.document,G::NodeKind::Stage,20),s30=Indexed(r.document,G::NodeKind::Stage,30),s40=Indexed(r.document,G::NodeKind::Stage,40);
    CHECK(s10&&s20&&s30&&s40);CHECK(s30->title==L"Return"&&s40->title==L"Finish");
    CHECK(Linked(r.document,s10->id,s30->id)&&Linked(r.document,s10->id,s40->id));CHECK(!Linked(r.document,s10->id,s20->id));CHECK(!Linked(r.document,s20->id,s30->id));
    CHECK(Linked(r.document,s30->id,s10->id)&&Linked(r.document,s30->id,s40->id));
    CHECK(std::count_if(r.document.edges.begin(),r.document.edges.end(),[&](const auto& e){return e.from==s10->id&&e.to==s30->id&&e.kind==G::EdgeKind::Flow;})==1);
    auto f10=G::CompileFragment(r.document,s10->id);CHECK(f10.ok&&Has(f10.code,L"SetObjectiveDisplayed(1, true)"));CHECK(!Has(f10.code,L"SetStage("));
    auto again=B::BuildOutline(r.document,outline);CHECK(again.ok&&again.created.empty()&&again.document==r.document);
    auto native=empty;auto existing=G::AddNode(native,G::NodeKind::Stage).id;native.Find(existing)->index=99;native.Find(existing)->title=L"Imported target";
    auto use=B::BuildOutline(native,L"stage 10\n next 99\n");CHECK(use.ok&&use.document.Find(existing)->title==L"Imported target");CHECK(Linked(use.document,Indexed(use.document,G::NodeKind::Stage,10)->id,existing));
    auto bad=B::BuildOutline(empty,L"next 20\nstage 10\nnext 99\nnext 65535\nnext nope\nnext 20 extra\nif A\n next 20\nelseif B\n next 20\nelse\n next 20\nendif\nstage 20\n");
    CHECK(!bad.ok&&bad.document==empty&&bad.created.empty());CHECK(IssueAt(bad,1,L"current stage"));CHECK(IssueAt(bad,3,L"next 99"));CHECK(IssueAt(bad,4,L"65535"));CHECK(IssueAt(bad,5,L"native index"));CHECK(IssueAt(bad,6,L"Unexpected text"));
    for(auto line:{8,10,12})CHECK(IssueAt(bad,line,L"outside if/elseif/else"));
}
void Refusals(){
    const auto empty=G::EmptyTemplate(L"QB_Errors");
    auto r=B::BuildOutline(empty,L"show 10\nstage 10\n  setstage 99\n  if Ready\n  else\n  else\nfrobnicate\nstage 65535\n  start scene 1Bad\nalias Bad-Name\n  force Guard\n  end extra\n  endif\n  if (unbalanced\n");
    CHECK(!r.ok&&r.created.empty()&&r.document==empty);
    CHECK(IssueAt(r,1,L"Declare a stage"));CHECK(IssueAt(r,3,L"setstage 99"));CHECK(IssueAt(r,6,L"'else' has no open"));CHECK(IssueAt(r,7,L"Unknown directive 'frobnicate'"));
    CHECK(IssueAt(r,8,L"65535"));CHECK(IssueAt(r,9,L"valid Papyrus identifier"));CHECK(IssueAt(r,10,L"Alias names"));CHECK(IssueAt(r,11,L"ObjectReference property"));
    CHECK(IssueAt(r,12,L"Unexpected text after 'end'"));CHECK(IssueAt(r,14,L"balanced"));CHECK(IssueAt(r,4,L"no matching 'endif'")==false);
    auto open=B::BuildOutline(empty,L"stage 10\n  if Ready\n    complete quest\nstage 20\n  if Again\n");CHECK(!open.ok);CHECK(IssueAt(open,2,L"before the next stage"));CHECK(IssueAt(open,5,L"end of the outline"));
    CHECK(Has(B::Describe(r),L"Line 7: Unknown directive"));CHECK(Has(B::Describe(r),L"not changed"));
    CHECK(!B::BuildOutline(empty,L"; only a comment\n\n").ok);
    CHECK(!B::BuildOutline(empty,std::wstring(B::MaxOutlineCharacters+1,L' ')).ok);
    std::wstring many;for(std::size_t i=0;i<=B::MaxOutlineLines;++i)many+=L";\n";CHECK(!B::BuildOutline(empty,many).ok);
    std::wstring noisy;for(int i=0;i<200;++i)noisy+=L"bogus\n";auto capped=B::BuildOutline(empty,noisy);CHECK(capped.issues.size()==B::MaxIssues);
    auto full=G::EmptyTemplate(L"QB_Full");while(full.nodes.size()<G::MaxNodes-2)G::AddNode(full,G::NodeKind::Note);
    auto limited=B::BuildOutline(full,L"stage 10\n  show 1\n  show 2\n");CHECK(!limited.ok&&limited.document==full);CHECK(Has(B::Describe(limited),L"workspace limits"));
    auto malformed=empty;malformed.questEditorId=L"bad id";CHECK(!B::BuildOutline(malformed,L"stage 10\n").ok);
    auto title=B::BuildOutline(empty,L"stage 10 "+std::wstring(300,L'x'));CHECK(!title.ok&&IssueAt(title,1,L"256 characters"));
}
void NewActionCodegen(){
    auto d=G::EmptyTemplate(L"QB_Actions");auto stage=G::AddNode(d,G::NodeKind::Stage).id;auto objective=G::AddNode(d,G::NodeKind::Objective).id;d.Find(objective)->index=4;
    auto hide=G::AddNode(d,G::NodeKind::Action).id;d.Find(hide)->action=G::ActionKind::HideObjective;G::AddEdge(d,stage,hide);
    CHECK(G::HasErrors(G::Validate(d)));d.Find(hide)->target=objective;CHECK(!G::HasErrors(G::Validate(d)));
    for(auto kind:{G::ActionKind::CompleteAllObjectives,G::ActionKind::FailAllObjectives,G::ActionKind::CompleteQuest,G::ActionKind::StopQuest}){auto id=G::AddNode(d,G::NodeKind::Action).id;d.Find(id)->action=kind;G::AddEdge(d,stage,id);}
    CHECK(!G::HasErrors(G::Validate(d)));auto f=G::CompileFragment(d,stage);CHECK(f.ok&&f.properties.empty()&&f.manualDependencyNodes.empty());
    CHECK(Has(f.code,L"SetObjectiveDisplayed(4, false)\r\nCompleteAllObjectives()\r\nFailAllObjectives()\r\nCompleteQuest()\r\nStop()\r\n"));
    CHECK(G::Decode(G::Encode(d))==d);
    auto wire=G::Encode(d);auto at=wire.rfind("\n13\n");CHECK(at!=std::string::npos);wire.replace(at,4,"\n14\n");CHECK(!G::Decode(wire));
    CHECK(G::Name(G::ActionKind::StopQuest)==L"Stop quest");CHECK(G::Name(static_cast<G::ActionKind>(G::ActionKindCount))==L"Unknown");
}
void Checklist(){
    auto r=B::BuildOutline(G::EmptyTemplate(L"QB_Checklist"),B::OutlineExample);CHECK(r.ok);
    auto text=B::Checklist(r.document);
    CHECK(!Has(text,L"Complete Quest or Fail Quest"));CHECK(Has(text,L"its fragment completes or stops the quest"));
    CHECK(Has(B::Checklist(G::StationJourneyTemplate(L"QB_Terminal")),L"flagged Complete Quest or Fail Quest"));
    for(auto part:{L"NATIVE BUILD CHECKLIST — QB_Checklist",L"[ ] Stage 10 — Meet the informant",L"Run On Start",L"[ ] Objective 30 — Give the holotape to the informant",
        L"[ ] Alias Informant — Informant",L"fill: choose a fill type in CK",L"[ ] Scene for property MeetingScene — Informant briefing",L"[ ] Scene MeetingScene — stage(s) 10",
        L"--- Stage 30 — Return with the holotape ---",L"FailAllObjectives()",L"Conditions/custom source (nodes",L"Order of work"})CHECK(Has(text,part));
    CHECK(text.find(L"--- Stage 10")<text.find(L"--- Stage 20")&&text.find(L"--- Stage 40")<text.find(L"--- Stage 50"));
    CHECK(!Has(text,L"never shown"));CHECK(!Has(text,L"not attached"));

    // A property shared across stage fragments with two types is flagged; each fragment alone is valid.
    auto d=G::EmptyTemplate(L"QB_Conflict");auto s10=G::AddNode(d,G::NodeKind::Stage).id;auto s20=G::AddNode(d,G::NodeKind::Stage).id;
    auto scene=G::AddNode(d,G::NodeKind::Scene).id;d.Find(scene)->binding=L"Shared";auto alias=G::AddNode(d,G::NodeKind::Alias).id;d.Find(alias)->binding=L"Guard";
    auto start=G::AddNode(d,G::NodeKind::Action).id;d.Find(start)->action=G::ActionKind::StartScene;d.Find(start)->target=scene;G::AddEdge(d,s10,start);
    auto force=G::AddNode(d,G::NodeKind::Action).id;d.Find(force)->action=G::ActionKind::ForceAliasTo;d.Find(force)->target=alias;d.Find(force)->binding=L"sHaReD";G::AddEdge(d,s20,force);
    auto objective=G::AddNode(d,G::NodeKind::Objective).id;d.Find(objective)->index=3;auto loose=G::AddNode(d,G::NodeKind::Action).id;d.Find(loose)->action=G::ActionKind::CompleteQuest;
    CHECK(G::CompileFragment(d,s10).ok&&G::CompileFragment(d,s20).ok);
    text=B::Checklist(d);CHECK(Has(text,L"cannot declare both"));CHECK(Has(text,L"Objective 3 is never shown"));CHECK(Has(text,L"#"+std::to_wstring(loose)+L" is not attached"));
    CHECK(Has(text,L"ReferenceAlias Alias_Guard — stage(s) 20 — CK generates"));CHECK(Has(text,L"fill: choose a fill type"));

    auto invalid=d;auto broken=G::AddNode(invalid,G::NodeKind::Action).id;invalid.Find(broken)->action=G::ActionKind::SetStage;G::AddEdge(invalid,s10,broken);
    text=B::Checklist(invalid);CHECK(Has(text,L"validation errors"));CHECK(Has(text,L"Omitted until"));CHECK(!Has(text,L"--- Stage"));CHECK(Has(text,L"   ! #"+std::to_wstring(broken)));
    auto malformed=d;malformed.nodes[0].id=0;CHECK(Has(B::Checklist(malformed),L"malformed"));
    CHECK(Has(B::Checklist(G::EmptyTemplate(L"QB_Empty")),L"No stage nodes"));

    auto referenced=G::StationJourneyTemplate(L"QB_Reference");for(auto& n:referenced.nodes)if(n.kind==G::NodeKind::Alias)n.reference=CKWTQuest::Card{CKWTQuest::CardKind::Reference,{},0,L"MetroCell",L"Attendant [01001234]"};
    text=B::Checklist(referenced);CHECK(Has(text,L"fill: forced reference Attendant [01001234] in MetroCell"));CHECK(Has(text,L"4a. DIALOGUE TO AUTHOR"));CHECK(Has(text,L"The next train is ready"));
}
}
int main(){ExampleOutline();ReuseExisting();ElseIfChains();ExplicitNext();Refusals();NewActionCodegen();Checklist();std::printf("Quest buildout: %d checks passed\n",checks);return 0;}
