#include "quest_graph_coverage.h"
#include <cstdio>
#include <cstdlib>
namespace G=CKWTQuestGraph;namespace C=CKWTQuestCoverage;namespace W=CKWTQuestWalkthrough;
namespace {
int checks{};
#define CHECK(...) do{++checks;if(!(__VA_ARGS__)){std::fprintf(stderr,"Coverage failure at line %d\n",__LINE__);std::exit(1);}}while(false)
std::uint32_t Add(G::Document& d,G::NodeKind kind){return G::AddNode(d,kind).id;}
std::uint32_t Action(G::Document& d,G::ActionKind kind,std::uint32_t target){auto id=Add(d,G::NodeKind::Action);d.Find(id)->action=kind;d.Find(id)->target=target;return id;}
std::uint32_t Condition(G::Document& d){auto id=Add(d,G::NodeKind::Condition);d.Find(id)->text=L"GetStage() >= 10";return id;}
void Edge(G::Document& d,std::uint32_t a,std::uint32_t b,G::EdgeKind kind=G::EdgeKind::Flow){CHECK(G::AddEdge(d,a,b,kind));}
bool Has(const std::wstring& s,std::wstring_view text){return s.find(text)!=std::wstring::npos;}
std::vector<std::uint32_t> Requests(const G::Document& d,const std::vector<W::TraceEntry>& trace){std::vector<std::uint32_t> out;for(const auto& e:trace){auto n=d.Find(e.node);if(n&&n->kind==G::NodeKind::Action&&e.text.starts_with(L"Requested "))out.push_back(e.node);}return out;}
void Differential(const G::Document& d,std::uint32_t source,const C::Result& r){
    for(const auto& scenario:r.scenarios){W::Engine engine(d,source);std::size_t choice{},ticks{};
        while(++ticks<4096){switch(engine.Status()){
        case W::StopReason::Ready:engine.Step();continue;
        case W::StopReason::ConditionChoice:CHECK(choice<scenario.choices.size());CHECK(engine.CurrentNode()==scenario.choices[choice].node);engine.Choose(scenario.choices[choice++].value);continue;
        case W::StopReason::NativeBoundary:case W::StopReason::StageRequested:if(engine.CanContinue()){engine.ContinueCurrentFragment();continue;}break;
        default:break;}break;}
        CHECK(ticks<4096);CHECK(choice==scenario.choices.size());CHECK(engine.Status()==scenario.stop);CHECK(Requests(d,engine.Trace())==Requests(d,scenario.trace));CHECK(engine.Steps()==scenario.steps);
    }
}
void Branches(){
    auto d=G::EmptyTemplate(L"CoverageBranches");auto source=Add(d,G::NodeKind::Stage),obj=Add(d,G::NodeKind::Objective),condition=Condition(d),outside=Condition(d);
    auto good=Action(d,G::ActionKind::CompleteObjective,obj),bad=Action(d,G::ActionKind::FailObjective,obj);Edge(d,source,condition);Edge(d,condition,good,G::EdgeKind::True);Edge(d,condition,bad,G::EdgeKind::False);
    auto r=C::Analyze(d,source);CHECK(r.state==C::State::Complete);CHECK(r.scenarios.size()==2);CHECK(r.branches.size()==4);
    for(const auto& b:r.branches){CHECK(b.occurrence==1);CHECK(b.visit==(b.node==outside?C::Visit::Unreachable:C::Visit::Witnessed));if(b.visit==C::Visit::Witnessed)CHECK(b.witness<r.scenarios.size());}
    CHECK(r.scenarios[0].conflictingObjectives.empty()&&r.scenarios[1].conflictingObjectives.empty());Differential(d,source,r);
    auto original=d;C::Job job(d,source);d.Find(good)->action=G::ActionKind::FailObjective;CHECK(job.Snapshot()==original);while(!job.Poll())std::this_thread::yield();CHECK(job.Poll()->state==C::State::Complete);
    Edge(original,source,good);auto conflict=C::Analyze(original,source);CHECK(std::any_of(conflict.scenarios.begin(),conflict.scenarios.end(),[](const auto& s){return !s.conflictingObjectives.empty();}));
}
void Convergence(){
    auto d=G::EmptyTemplate(L"CoverageConvergence");auto source=Add(d,G::NodeKind::Stage),obj=Add(d,G::NodeKind::Objective),a=Action(d,G::ActionKind::ShowObjective,obj),b=Action(d,G::ActionKind::ShowObjective,obj),condition=Condition(d);
    auto yes=Action(d,G::ActionKind::CompleteObjective,obj),no=Action(d,G::ActionKind::FailObjective,obj);Edge(d,source,a);Edge(d,source,b);Edge(d,a,condition);Edge(d,b,condition);Edge(d,condition,yes,G::EdgeKind::True);Edge(d,condition,no,G::EdgeKind::False);
    auto r=C::Analyze(d,source);CHECK(r.state==C::State::Complete&&r.scenarios.size()==4);CHECK(r.branches.size()==4);for(const auto& row:r.branches)CHECK(row.visit==C::Visit::Witnessed);
    for(const auto& s:r.scenarios){CHECK(s.choices.size()==2);CHECK(s.choices[0].occurrence==1&&s.choices[1].occurrence==2);auto requests=Requests(d,s.trace);CHECK(requests.size()==4);CHECK(requests[0]==a&&requests[2]==b);}
    CHECK(std::count_if(r.scenarios.begin(),r.scenarios.end(),[](const auto& s){return !s.conflictingObjectives.empty();})==2);Differential(d,source,r);
}
void Boundaries(){
    auto d=G::EmptyTemplate(L"CoverageBoundaries");auto source=Add(d,G::NodeKind::Stage),next=Add(d,G::NodeKind::Stage),obj=Add(d,G::NodeKind::Objective),set=Action(d,G::ActionKind::SetStage,next),condition=Condition(d),nativeCondition=Condition(d);
    auto action=Action(d,G::ActionKind::ShowObjective,obj);Edge(d,source,set);Edge(d,set,condition);Edge(d,condition,action,G::EdgeKind::True);Edge(d,next,nativeCondition);
    auto r=C::Analyze(d,source);CHECK(r.state==C::State::Complete);CHECK(r.scenarios.size()==2);for(const auto& s:r.scenarios){CHECK(s.nativeUnknown);CHECK(s.choices.size()==1);CHECK(s.choices[0].node==condition);CHECK(std::any_of(s.trace.begin(),s.trace.end(),[](const auto& t){return Has(t.text,L"Continue current fragment");}));}
    for(const auto& b:r.branches)if(b.node==nativeCondition)CHECK(b.visit==C::Visit::Unreachable);Differential(d,source,r);
    auto plain=G::EmptyTemplate(L"CoveragePlanning");source=Add(plain,G::NodeKind::Stage);next=Add(plain,G::NodeKind::Stage);condition=Condition(plain);Edge(plain,source,next);Edge(plain,next,condition);r=C::Analyze(plain,source);CHECK(r.scenarios.size()==1&&r.scenarios[0].choices.empty());CHECK(r.scenarios[0].stop==W::StopReason::NativeBoundary);for(const auto& row:r.branches)CHECK(row.visit==C::Visit::Unreachable);Differential(plain,source,r);
    auto custom=G::EmptyTemplate(L"CoverageCustom");source=Add(custom,G::NodeKind::Stage);auto raw=Action(custom,G::ActionKind::CustomFragment,0);custom.Find(raw)->text=L"Debug.Trace(\"unknown side effects\")";condition=Condition(custom);Edge(custom,source,raw);Edge(custom,raw,condition);r=C::Analyze(custom,source);CHECK(r.scenarios.size()==1&&r.scenarios[0].stop==W::StopReason::CustomSource);for(const auto& row:r.branches)CHECK(row.visit==C::Visit::Unvisited);
    auto terminal=G::EmptyTemplate(L"CoverageTerminal");source=Add(terminal,G::NodeKind::Stage);terminal.Find(source)->terminal=true;r=C::Analyze(terminal,source);CHECK(r.state==C::State::Complete&&r.scenarios.size()==1);CHECK(Has(r.scenarios[0].message,L"Terminal")&&r.diagnostics.empty());
    auto scene=Add(terminal,G::NodeKind::Scene);terminal.Find(scene)->binding=L"StationScene";auto start=Action(terminal,G::ActionKind::StartScene,scene);condition=Condition(terminal);Edge(terminal,source,start);Edge(terminal,start,condition);r=C::Analyze(terminal,source);CHECK(r.scenarios.size()==2&&r.scenarios[0].nativeUnknown);Differential(terminal,source,r);
}
G::Document Exponential(std::uint32_t& source){auto d=G::EmptyTemplate(L"CoverageExponential");source=Add(d,G::NodeKind::Stage);auto obj=Add(d,G::NodeKind::Objective);for(int n=0;n<20;++n){auto c=Condition(d),a=Action(d,G::ActionKind::ShowObjective,obj);Edge(d,source,c);Edge(d,c,a,G::EdgeKind::True);}return d;}
void Bounds(){
    std::uint32_t source{};auto d=Exponential(source);auto r=C::Analyze(d,source);CHECK(r.state==C::State::Truncated&&r.scenarioLimit);CHECK(r.scenarios.size()==128);CHECK(r.work<=C::MaxWork+1);for(const auto& s:r.scenarios)CHECK(s.steps<=512);CHECK(Has(r.summary,L"TRUNCATED"));
    auto cycle=G::EmptyTemplate(L"CoverageCycle");source=Add(cycle,G::NodeKind::Stage);auto c=Condition(cycle);Edge(cycle,source,c);Edge(cycle,c,c,G::EdgeKind::True);r=C::Analyze(cycle,source);CHECK(r.state==C::State::Invalid&&r.scenarios.empty()&&!r.diagnostics.empty());
    std::atomic_bool cancel{true};r=C::Analyze(d,d.nodes[0].id,&cancel);CHECK(r.state==C::State::Cancelled&&r.scenarios.empty());
    // Stress setup at native document limits; all extra edges are read-only data
    // links, so they must not introduce execution or hidden scenario copies.
    source=d.nodes[0].id;while(d.nodes.size()<G::MaxNodes){auto id=Add(d,G::NodeKind::Note);d.Find(id)->text=std::wstring(1700,L'x');}
    while(d.edges.size()<G::MaxEdges){const auto n=d.edges.size();d.edges.push_back({source,d.nodes[100+n%(d.nodes.size()-100)].id,G::EdgeKind::Data,L""});}
    auto begin=std::chrono::steady_clock::now();r=C::Analyze(d,source);auto elapsed=std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now()-begin).count();CHECK(r.state==C::State::Truncated);CHECK(r.work<=C::MaxWork+1);CHECK(elapsed<5000);
    begin=std::chrono::steady_clock::now();{C::Job job(d,source);job.Cancel();}auto closed=std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now()-begin).count();CHECK(closed<2000);
    std::printf("Coverage stress: %zu nodes, %zu edges, %zu scenarios, %zu work visits, %lld ms; copy/cancel/join %lld ms\n",d.nodes.size(),d.edges.size(),r.scenarios.size(),r.work,static_cast<long long>(elapsed),static_cast<long long>(closed));
}
}
void Lifecycle(){
    auto d=G::EmptyTemplate(L"CoverageLifecycle");auto source=Add(d,G::NodeKind::Stage),obj=Add(d,G::NodeKind::Objective),hide=Action(d,G::ActionKind::HideObjective,obj),condition=Condition(d);
    auto complete=Action(d,G::ActionKind::CompleteQuest,0),stop=Action(d,G::ActionKind::StopQuest,0),fail=Action(d,G::ActionKind::FailAllObjectives,0),all=Action(d,G::ActionKind::CompleteAllObjectives,0);
    Edge(d,source,hide);Edge(d,hide,condition);Edge(d,condition,complete,G::EdgeKind::True);Edge(d,condition,stop,G::EdgeKind::False);Edge(d,stop,fail);Edge(d,complete,all);
    auto r=C::Analyze(d,source);CHECK(r.state==C::State::Complete&&r.scenarios.size()==2);for(const auto& b:r.branches)CHECK(b.visit==C::Visit::Witnessed);
    for(const auto& s:r.scenarios){CHECK(s.progress);const bool stopped=std::any_of(s.trace.begin(),s.trace.end(),[](const auto& t){return Has(t.text,L"Quest shutdown boundary");});CHECK(stopped==!s.choices[0].value);CHECK(s.nativeUnknown==stopped);CHECK(Requests(d,s.trace).size()==3);}
    Differential(d,source,r);
}
int main(){Branches();Convergence();Boundaries();Bounds();Lifecycle();std::printf("Quest graph coverage: %d checks passed\n",checks);}
