#include "quest_graph_changes.h"
#include <chrono>
#include <cstdio>
#include <cstdlib>

namespace C=CKWTQuestChanges;namespace G=CKWTQuestGraph;
namespace {unsigned checks{};
void Check(bool value,int line){++checks;if(!value){std::fprintf(stderr,"FAIL line %d\n",line);std::exit(1);}}
#define CHECK(...) Check((__VA_ARGS__),__LINE__)
G::Document Base(){auto d=G::EmptyTemplate(L"ChangesQuest");auto stage=G::AddNode(d,G::NodeKind::Stage).id;auto objective=G::AddNode(d,G::NodeKind::Objective).id;auto action=G::AddNode(d,G::NodeKind::Action).id;d.Find(action)->action=G::ActionKind::ShowObjective;d.Find(action)->target=objective;CHECK(G::AddEdge(d,stage,action));return d;}
C::Decisions PickAll(const C::MergeResult& result,C::Choice choice){C::Decisions decisions;for(const auto& c:result.conflicts)decisions[c.key]=choice;return decisions;}
void DisjointAndFields(){auto b=Base(),l=b,i=b;l.Find(1)->title=L"Local title";i.Find(3)->text=L"Incoming notes";auto plan=C::PrepareMerge(b,l,i);CHECK(plan.ok);auto r=C::ResolveMerge(plan);CHECK(r.ready&&r.conflicts.empty());CHECK(r.document.Find(1)->title==L"Local title"&&r.document.Find(3)->text==L"Incoming notes");CHECK(r.document.questEditorId==l.questEditorId);
    i.Find(1)->title=L"Incoming title";plan=C::PrepareMerge(b,l,i);r=C::ResolveMerge(plan);CHECK(!r.ready&&r.unresolved==1&&r.structurallyValid);auto choices=PickAll(r,C::Choice::Incoming);r=C::ResolveMerge(plan,choices);CHECK(r.ready&&r.document.Find(1)->title==L"Incoming title"&&r.document.Find(3)->text==L"Incoming notes");
    i.questEditorId=L"changesquest";CHECK(C::PrepareMerge(b,l,i).ok);i.questEditorId=L"OtherQuest";CHECK(!C::PrepareMerge(b,l,i).ok);
    l=b;i=b;G::AddNode(l,G::NodeKind::Note).id;auto added=G::AddNode(i,G::NodeKind::Note).id;i.Find(added)->id=50;i.nextId=51;r=C::ResolveMerge(C::PrepareMerge(b,l,i));CHECK(r.ready&&r.document.nodes.size()==5&&r.document.nextId==51);
}
void DeleteAndCollision(){auto b=Base(),l=b,i=b;G::RemoveNodes(l,{2});i.Find(2)->title=L"Edited objective";auto plan=C::PrepareMerge(b,l,i);auto r=C::ResolveMerge(plan);CHECK(!r.ready&&r.unresolved>=1);auto local=PickAll(r,C::Choice::Local);r=C::ResolveMerge(plan,local);CHECK(r.ready&&!r.document.Find(2)&&r.document.Find(3)->target==0);CHECK(G::HasErrors(r.diagnostics)); // Incomplete targets are an explicit semantic draft.
    auto incoming=PickAll(C::ResolveMerge(plan),C::Choice::Incoming);r=C::ResolveMerge(plan,incoming);CHECK(r.ready&&r.document.Find(2)&&r.document.Find(3)->target==2);
    b=Base();l=b;i=b;auto lid=G::AddNode(l,G::NodeKind::Scene).id;auto iid=G::AddNode(i,G::NodeKind::Scene).id;CHECK(lid==iid);l.Find(lid)->binding=L"LocalScene";i.Find(iid)->binding=L"IncomingScene";
    auto action=G::AddNode(i,G::NodeKind::Action).id;i.Find(action)->action=G::ActionKind::StartScene;i.Find(action)->target=iid;CHECK(G::AddEdge(i,1,action));plan=C::PrepareMerge(b,l,i);r=C::ResolveMerge(plan);CHECK(!r.ready&&plan.collisions.contains(lid));
    auto decisions=PickAll(r,C::Choice::Incoming);r=C::ResolveMerge(plan,decisions);CHECK(r.ready&&r.document.Find(iid)->binding==L"IncomingScene"&&r.document.Find(action)->target==iid);
    decisions[L"node/"+std::to_wstring(lid)+L"/presence"]=C::Choice::Local;r=C::ResolveMerge(plan,decisions);CHECK(!r.ready&&!r.structurallyValid&&!r.blockers.empty()); // No accidental rebinding to the unrelated local Scene.
    auto allLocal=PickAll(C::ResolveMerge(plan),C::Choice::Local);r=C::ResolveMerge(plan,allLocal);CHECK(r.ready&&r.document.Find(lid)->binding==L"LocalScene"&&!r.document.Find(action));
    // An incoming new link to a locally removed node needs explicit presence/link decisions.
    b=Base();l=b;i=b;G::RemoveNodes(l,{2});CHECK(G::AddEdge(i,1,2));plan=C::PrepareMerge(b,l,i);r=C::ResolveMerge(plan);CHECK(plan.unstable.contains(2)&&r.unresolved>=2);r=C::ResolveMerge(plan,PickAll(r,C::Choice::Local));CHECK(r.ready&&!r.document.Find(2));
}
void OrderedEdges(){auto b=Base();auto a=G::AddNode(b,G::NodeKind::Action).id;b.Find(a)->action=G::ActionKind::CompleteObjective;b.Find(a)->target=2;CHECK(G::AddEdge(b,1,a));auto l=b,i=b;std::swap(l.edges[0],l.edges[1]);i.Find(1)->title=L"Independent title";auto r=C::ResolveMerge(C::PrepareMerge(b,l,i));CHECK(r.ready&&r.document.edges[0].to==a&&r.document.Find(1)->title==L"Independent title");
    // Independent label changes merge without perturbing their output order.
    l=b;i=b;l.edges[0].label=L"Local label";i.edges[1].label=L"Incoming label";r=C::ResolveMerge(C::PrepareMerge(b,l,i));CHECK(r.ready&&r.document.edges[0].label==L"Local label"&&r.document.edges[1].label==L"Incoming label");
    // Concurrent output insertions have no common relative order: ask rather than guess.
    l=b;i=b;auto x=G::AddNode(l,G::NodeKind::Action).id;l.Find(x)->action=G::ActionKind::FailObjective;l.Find(x)->target=2;CHECK(G::AddEdge(l,1,x));auto y=G::AddNode(i,G::NodeKind::Action).id;i.Find(y)->id=80;i.nextId=81;i.Find(80)->action=G::ActionKind::FailObjective;i.Find(80)->target=2;CHECK(G::AddEdge(i,1,80));auto plan=C::PrepareMerge(b,l,i);r=C::ResolveMerge(plan);CHECK(!r.ready);auto conflict=std::find_if(r.conflicts.begin(),r.conflicts.end(),[](const auto& c){return c.key.starts_with(L"order/");});CHECK(conflict!=r.conflicts.end());auto choices=PickAll(r,C::Choice::Local);r=C::ResolveMerge(plan,choices);CHECK(r.ready&&r.document.edges.size()==4&&r.document.edges[2].to==x&&r.document.edges[3].to==80);
    // Disjoint removals retain the common surviving output order automatically.
    l=b;i=b;l.edges.erase(l.edges.begin());i.edges.pop_back();r=C::ResolveMerge(C::PrepareMerge(b,l,i));CHECK(r.ready&&r.document.edges.empty());
    // Two individually valid reorderings can imply a cyclic combined ordering.
    auto third=G::AddNode(b,G::NodeKind::Action).id;b.Find(third)->action=G::ActionKind::FailObjective;b.Find(third)->target=2;CHECK(G::AddEdge(b,1,third));l=b;i=b;std::swap(l.edges[0],l.edges[1]);std::swap(i.edges[1],i.edges[2]);auto cyclic=C::ResolveMerge(C::PrepareMerge(b,l,i));CHECK(!cyclic.ready&&std::any_of(cyclic.conflicts.begin(),cyclic.conflicts.end(),[](const auto& conflict){return conflict.key.starts_with(L"order/");}));
}
void Impact(){auto b=Base(),c=b;c.Find(1)->x+=30;auto impact=C::Compare(b,c);CHECK(impact.ok&&impact.changes.size()==1&&impact.changes[0].layout&&impact.roots.empty());
    c=b;c.Find(2)->index=17;impact=C::Compare(b,c);CHECK(impact.ok&&!impact.roots.empty());auto root=std::find_if(impact.roots.begin(),impact.roots.end(),[](const auto& r){return r.node==1;});CHECK(root!=impact.roots.end()&&root->codeChanged&&!root->conservative);CHECK(impact.codeComparisons<=8);
    auto again=C::Compare(b,c);CHECK(again.roots.size()==impact.roots.size());for(std::size_t n=0;n<impact.roots.size();++n)CHECK(again.roots[n].node==impact.roots[n].node);
    c=b;c.Find(1)->title=L"Authoring title";impact=C::Compare(b,c);CHECK(impact.roots.empty()&&impact.changes.size()==1);
    c=b;auto bad=G::AddNode(c,G::NodeKind::Action).id;c.Find(bad)->target=0;impact=C::Compare(b,c);CHECK(std::any_of(impact.changes.begin(),impact.changes.end(),[](const auto& item){return item.field==L"Global fragment validation";}));CHECK(std::any_of(impact.roots.begin(),impact.roots.end(),[](const auto& item){return item.node==1&&item.codeChanged;}));
    auto extra=G::AddNode(b,G::NodeKind::Action).id;b.Find(extra)->target=2;b.Find(extra)->action=G::ActionKind::CompleteObjective;CHECK(G::AddEdge(b,1,extra));c=b;std::swap(c.edges[0],c.edges[1]);impact=C::Compare(b,c);CHECK(std::any_of(impact.changes.begin(),impact.changes.end(),[](const auto& item){return item.field.starts_with(L"Output order");}));CHECK(std::any_of(impact.roots.begin(),impact.roots.end(),[](const auto& item){return item.node==1&&item.codeChanged;}));
    c.questEditorId=L"AnotherQuest";CHECK(!C::Compare(b,c).ok);
}
void InvalidAndBounded(){auto b=Base(),bad=b;bad.nextId=0;CHECK(!C::PrepareMerge(b,bad,b).ok);CHECK(!C::Compare(b,bad).ok);bad=b;bad.edges.push_back(bad.edges[0]);CHECK(!C::PrepareMerge(b,bad,b).ok);
    bad=b;bad.Find(3)->target=999;auto r=C::ResolveMerge(C::PrepareMerge(b,bad,b));CHECK(!r.ready&&!r.structurallyValid&&!r.blockers.empty());
    G::Document large=G::EmptyTemplate(L"ChangesQuest");large.nodes.reserve(G::MaxNodes);for(std::size_t n=0;n<G::MaxNodes;++n){G::Node node;node.id=static_cast<std::uint32_t>(n+1);node.kind=G::NodeKind::Stage;node.index=static_cast<std::uint16_t>(n);node.title=L"Stage";large.nodes.push_back(node);}large.nextId=static_cast<std::uint32_t>(G::MaxNodes+1);large.nodes[0].entry=true;
    for(std::size_t n=0;n<G::MaxEdges;++n){auto from=static_cast<std::uint32_t>(n%G::MaxNodes+1),to=static_cast<std::uint32_t>((n/G::MaxNodes+n)%G::MaxNodes+1);large.edges.push_back({from,to,G::EdgeKind::Flow,L""});}
    auto changed=large;changed.nodes[0].text=L"Changed";auto start=std::chrono::steady_clock::now();auto impact=C::Compare(large,changed);auto plan=C::PrepareMerge(large,changed,large);r=C::ResolveMerge(plan);auto elapsed=std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now()-start).count();CHECK(impact.ok&&plan.ok&&r.ready&&impact.codeComparisons==0);CHECK(std::any_of(impact.roots.begin(),impact.roots.end(),[](const auto& root){return root.conservative;}));std::printf("Maximum graph (4096 nodes / 16384 edges), compare+prepare+resolve: %lld ms\n",static_cast<long long>(elapsed));CHECK(elapsed<15000);
}
}
int main(){DisjointAndFields();DeleteAndCollision();OrderedEdges();Impact();InvalidAndBounded();std::printf("Quest workspace changes: %u checks passed\n",checks);}
