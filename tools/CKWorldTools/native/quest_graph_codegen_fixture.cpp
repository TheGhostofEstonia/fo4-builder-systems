// Independent consumer proof: generate actual Quest-context fragments for the
// installed Bethesda compiler, rather than merely comparing generated strings.
#include "quest_graph.h"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
namespace G=CKWTQuestGraph;
static void Write(const std::filesystem::path& path,const std::string& value){
    std::ofstream stream(path,std::ios::binary);stream<<value;
    if(!stream)throw std::runtime_error("Fixture output failed");
}
static G::Document ActionDocument(G::ActionKind action){
    auto d=G::EmptyTemplate(L"CKWTGraphCompilerProof");
    const auto start=G::AddNode(d,G::NodeKind::Stage).id;
    d.Find(start)->index=10;d.Find(start)->entry=true;d.Find(start)->title=L"Start";
    const auto finish=G::AddNode(d,G::NodeKind::Stage).id;
    d.Find(finish)->index=20;d.Find(finish)->terminal=true;d.Find(finish)->title=L"Finish";
    const auto objective=G::AddNode(d,G::NodeKind::Objective).id;
    d.Find(objective)->index=10;d.Find(objective)->title=L"Reach destination";
    const auto scene=G::AddNode(d,G::NodeKind::Scene).id;
    d.Find(scene)->binding=L"IntroScene";d.Find(scene)->title=L"Introduction";
    const auto alias=G::AddNode(d,G::NodeKind::Alias).id;
    d.Find(alias)->binding=L"Attendant";d.Find(alias)->title=L"Attendant";
    d.Find(alias)->reference=CKWTQuest::Card{CKWTQuest::CardKind::Reference,{},0,L"FixtureCell",L"AttendantRef"};
    const auto effect=G::AddNode(d,G::NodeKind::Action).id;
    auto* n=d.Find(effect);n->action=action;n->title=L"Explicit effect";
    switch(action){
    case G::ActionKind::SetStage:n->target=finish;break;
    case G::ActionKind::ShowObjective:case G::ActionKind::HideObjective:case G::ActionKind::CompleteObjective:case G::ActionKind::FailObjective:n->target=objective;break;
    case G::ActionKind::StartScene:case G::ActionKind::StopScene:n->target=scene;break;
    case G::ActionKind::ForceAliasTo:n->target=alias;n->binding=L"AttendantRef";break;
    case G::ActionKind::ClearAlias:n->target=alias;break;
    case G::ActionKind::CustomFragment:n->text=L"Debug.Trace(\"Quest Graph compiler proof\")";break;
    default:break; // Quest-level actions have no target.
    }
    G::AddEdge(d,start,effect);
    return d;
}
int main(int argc,char** argv){
    try{
        if(argc!=2)throw std::runtime_error("Specify a private fixture output directory");
        const std::filesystem::path output=argv[1];std::filesystem::create_directories(output);
        Write(output/"StationJourney.ckqg",G::Encode(G::StationJourneyTemplate(L"CKWTStationJourney")));
        for(int i=0;i<static_cast<int>(G::ActionKindCount);++i){
            auto document=ActionDocument(static_cast<G::ActionKind>(i));
            const auto result=G::CompileFragment(document,document.nodes.front().id);
            if(!result.ok)throw std::runtime_error("Fixture action failed graph validation: "+std::to_string(i));
            const wchar_t* expected[]={L"SetStage(20",L"SetObjectiveDisplayed(10",L"SetObjectiveCompleted(10",L"SetObjectiveFailed(10",L"IntroScene.Start()",L"IntroScene.Stop()",L"Alias_Attendant.ForceRefTo(AttendantRef)",L"Alias_Attendant.Clear()",L"Debug.Trace(",L"SetObjectiveDisplayed(10, false)",L"CompleteAllObjectives()",L"FailAllObjectives()",L"CompleteQuest()",L"Stop()"};
            static_assert(sizeof(expected)/sizeof(expected[0])==G::ActionKindCount);
            if(result.code.find(expected[i])==std::wstring::npos)throw std::runtime_error("Required native action missing from generated fragment");
            const auto name="CKWTGraphAction"+std::to_string(i);
            Write(output/(name+".psc"),"Scriptname "+name+" extends Quest\nScene Property IntroScene Auto\nReferenceAlias Property Alias_Attendant Auto\nObjectReference Property AttendantRef Auto\nFunction RunProof()\n"+G::ToUtf8(result.code)+"\nEndFunction\n");
        }
        auto branch=ActionDocument(G::ActionKind::ShowObjective);
        const auto action=branch.nodes.back().id,start=branch.nodes.front().id;
        branch.edges.clear();
        const auto condition=G::AddNode(branch,G::NodeKind::Condition).id;
        branch.Find(condition)->text=L"GetStageDone(10)";
        G::AddEdge(branch,start,condition);
        G::AddEdge(branch,condition,action,G::EdgeKind::True);
        const auto fragment=G::CompileFragment(branch,start);
        if(!fragment.ok)throw std::runtime_error("Conditional fixture failed graph validation");
        if(fragment.code.find(L"GetStageDone(10)")==std::wstring::npos || fragment.code.find(L"EndIf")==std::wstring::npos)throw std::runtime_error("Conditional branch was not emitted");
        Write(output/"CKWTGraphConditional.psc","Scriptname CKWTGraphConditional extends Quest\nFunction RunProof()\n"+G::ToUtf8(fragment.code)+"\nEndFunction\n");
        std::cout<<"Generated "<<G::ActionKindCount<<" action fixtures, a conditional fixture and station template\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
