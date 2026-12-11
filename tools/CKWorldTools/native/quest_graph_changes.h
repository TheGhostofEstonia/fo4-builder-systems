// Stable-ID authoring comparisons and explicit three-way workspace merges.
#pragma once
#include "quest_graph.h"
#include <map>
#include <queue>
#include <set>
#include <tuple>

namespace CKWTQuestChanges {
namespace G=CKWTQuestGraph;
enum class Choice { Unresolved, Local, Incoming };
struct Change { std::uint32_t node{};std::wstring field,before,after;bool layout{}; };
struct RootImpact { std::uint32_t node{};bool beforeOk{},afterOk{},codeChanged{},conservative{}; };
struct Impact {
    bool ok{};std::wstring error;std::vector<Change> changes;std::vector<RootImpact> roots;
    std::vector<G::Diagnostic> diagnostics;std::size_t codeComparisons{};
};
struct Conflict {
    std::wstring key;std::uint32_t node{};std::wstring field,base,local,incoming;
    Choice choice{Choice::Unresolved};
};
using Decisions=std::map<std::wstring,Choice>;
struct MergePlan {
    bool ok{};std::wstring error;G::Document base,local,incoming;
    std::set<std::uint32_t> collisions,unstable;
};
struct MergeResult {
    bool ok{},structurallyValid{},ready{};G::Document document;
    std::vector<Conflict> conflicts;std::vector<std::wstring> blockers;
    std::vector<G::Diagnostic> diagnostics;std::size_t unresolved{};
};

namespace Detail {
using Key=std::tuple<std::uint32_t,std::uint32_t,G::EdgeKind>;
using Group=std::pair<std::uint32_t,G::EdgeKind>;
inline Key EdgeKey(const G::Edge& e){return {e.from,e.to,e.kind};}
inline Group EdgeGroup(const Key& k){return {std::get<0>(k),std::get<2>(k)};}
inline std::wstring KeyText(const Key& k){return std::to_wstring(std::get<0>(k))+L" -> "+std::to_wstring(std::get<1>(k))+L" ["+std::wstring(G::Name(std::get<2>(k)))+L"]";}
inline std::wstring KeyId(const Key& k){return std::to_wstring(std::get<0>(k))+L"/"+std::to_wstring(std::get<1>(k))+L"/"+std::to_wstring(static_cast<int>(std::get<2>(k)));}
inline std::wstring Value(const std::wstring& v){return v.empty()?L"(empty)":v;}
inline std::wstring Value(bool v){return v?L"true":L"false";}
inline std::wstring Value(G::NodeKind v){return std::wstring(G::Name(v));}
inline std::wstring Value(G::ActionKind v){return std::wstring(G::Name(v));}
inline std::wstring Value(double v){return std::to_wstring(v);}
inline std::wstring Value(std::uint32_t v){return std::to_wstring(v);}
inline std::wstring Value(std::uint16_t v){return std::to_wstring(v);}
inline std::wstring Value(const std::optional<CKWTQuest::Card>& v){return v?*CKWTQuest::Encode(*v):L"(no reference card)";}
inline std::wstring NodeText(const G::Node* n){
    if(!n)return L"(absent)";
    return L"Node "+std::to_wstring(n->id)+L"\r\nKind: "+Value(n->kind)+L"\r\nTitle: "+Value(n->title)+
        L"\r\nText:\r\n"+Value(n->text)+L"\r\nBinding: "+Value(n->binding)+L"\r\nIndex: "+Value(n->index)+
        L"\r\nPosition: "+Value(n->x)+L", "+Value(n->y)+L"\r\nEntry: "+Value(n->entry)+L"; terminal: "+Value(n->terminal)+
        L"\r\nAction: "+Value(n->action)+L"\r\nTarget: "+Value(n->target)+L"\r\nReference:\r\n"+Value(n->reference);
}
inline std::wstring EdgeText(const G::Edge* e){return e?KeyText(EdgeKey(*e))+L"\r\nLabel: "+Value(e->label):L"(absent)";}
inline bool SameQuest(const G::Document& a,const G::Document& b){return CKWTQuest::SameQuest(CKWTQuest::Card{CKWTQuest::CardKind::Stage,a.questEditorId,0,{},{}},b.questEditorId);}
inline bool Safe(const G::Document& d){try{if(!G::Detail::Structural(d))return false;(void)G::Encode(d);std::set<Key> keys;for(const auto& e:d.edges)if(!keys.insert(EdgeKey(e)).second)return false;return true;}catch(...){return false;}}
inline std::map<std::uint32_t,const G::Node*> Nodes(const G::Document& d){std::map<std::uint32_t,const G::Node*> result;for(const auto& n:d.nodes)result.emplace(n.id,&n);return result;}
inline const G::Node* Lookup(const std::map<std::uint32_t,const G::Node*>& nodes,std::uint32_t id){auto it=nodes.find(id);return it==nodes.end()?nullptr:it->second;}
inline std::map<Key,const G::Edge*> Edges(const G::Document& d){std::map<Key,const G::Edge*> result;for(const auto& e:d.edges)result.emplace(EdgeKey(e),&e);return result;}
inline std::map<Group,std::vector<Key>> Sequences(const G::Document& d,const std::set<Key>& retained){std::map<Group,std::vector<Key>> result;for(const auto& e:d.edges){auto key=EdgeKey(e);if(retained.contains(key))result[EdgeGroup(key)].push_back(key);}return result;}
inline std::wstring OrderText(const std::vector<Key>& v){std::wstring text;for(const auto& k:v)text+=KeyText(k)+L"\r\n";return text.empty()?L"(no links)":text;}
inline std::set<std::uint32_t> ChangedDependencies(const G::Document& base,const G::Document& side){
    std::set<std::uint32_t> result;const auto old=Edges(base);const auto nodes=Nodes(base);
    for(const auto& e:side.edges){auto it=old.find(EdgeKey(e));if(it==old.end()||*it->second!=e){result.insert(e.from);result.insert(e.to);}}
    for(const auto& n:side.nodes)if(n.kind==G::NodeKind::Action&&n.target){auto before=Lookup(nodes,n.id);if(!before||before->target!=n.target)result.insert(n.target);}
    return result;
}
inline std::vector<Key> Preferred(const std::vector<Key>& primary,const std::vector<Key>& secondary,const std::set<Key>& keys){
    auto result=primary;std::set<Key> seen(primary.begin(),primary.end());for(const auto& k:secondary)if(seen.insert(k).second)result.push_back(k);for(const auto& k:keys)if(seen.insert(k).second)result.push_back(k);return result;
}
// Ordered outputs are merged through relative-order constraints. Unknown order
// between independent new outputs is an explicit conflict, never a guessed run order.
inline std::optional<std::vector<Key>> MergeOrder(const std::vector<Key>& b,const std::vector<Key>& l,const std::vector<Key>& i,const std::set<Key>& keys){
    if(l==i&&l.size()==keys.size())return l;
    if(l==b&&i.size()==keys.size())return i;
    if(i==b&&l.size()==keys.size())return l;
    if(keys.size()>256)return std::nullopt;
    std::map<Key,std::size_t> bp,lp,ip;for(std::size_t n=0;n<b.size();++n)bp[b[n]]=n;for(std::size_t n=0;n<l.size();++n)lp[l[n]]=n;for(std::size_t n=0;n<i.size();++n)ip[i[n]]=n;
    auto relative=[](const auto& p,const Key& x,const Key& y)->std::optional<bool>{auto a=p.find(x),z=p.find(y);if(a==p.end()||z==p.end())return std::nullopt;return a->second<z->second;};
    std::map<Key,std::vector<Key>> outgoing;std::map<Key,std::size_t> degree;for(const auto& k:keys)degree[k]=0;
    for(auto a=keys.begin();a!=keys.end();++a)for(auto z=std::next(a);z!=keys.end();++z){auto bv=relative(bp,*a,*z),lv=relative(lp,*a,*z),iv=relative(ip,*a,*z);std::optional<bool> chosen;
        if(lv&&iv){if(*lv==*iv)chosen=lv;else if(bv)chosen=*lv==*bv?iv:lv;else return std::nullopt;}
        else if(lv)chosen=lv;else if(iv)chosen=iv;else if(bv)chosen=bv;else return std::nullopt;
        const auto& from=*chosen?*a:*z;const auto& to=*chosen?*z:*a;outgoing[from].push_back(to);++degree[to];
    }
    std::set<Key> ready;for(const auto& [k,n]:degree)if(!n)ready.insert(k);std::vector<Key> result;
    while(!ready.empty()){auto k=*ready.begin();ready.erase(ready.begin());result.push_back(k);for(const auto& to:outgoing[k])if(!--degree[to])ready.insert(to);}
    if(result.size()!=keys.size())return std::nullopt;return result;
}
}

inline MergePlan PrepareMerge(const G::Document& base,const G::Document& local,const G::Document& incoming){
    MergePlan p;
    if(!Detail::Safe(base)||!Detail::Safe(local)||!Detail::Safe(incoming)){p.error=L"Each workspace must be bounded and structurally valid, with unique link keys.";return p;}
    if(!Detail::SameQuest(base,local)||!Detail::SameQuest(base,incoming)){p.error=L"Base, local and incoming workspaces must belong to the same quest. Stable node IDs are not inferred across unrelated files.";return p;}
    p.base=base;p.local=local;p.incoming=incoming;
    const auto bn=Detail::Nodes(base),ln=Detail::Nodes(local),in=Detail::Nodes(incoming);
    const auto ld=Detail::ChangedDependencies(base,local),ind=Detail::ChangedDependencies(base,incoming);
    std::set<std::uint32_t> ids;for(const auto& n:local.nodes)ids.insert(n.id);for(const auto& n:incoming.nodes)ids.insert(n.id);
    for(auto id:ids){auto b=Detail::Lookup(bn,id),l=Detail::Lookup(ln,id),i=Detail::Lookup(in,id);
        if(!b&&l&&i){p.collisions.insert(id);p.unstable.insert(id);}
        else if(b&&(!l||!i)){auto survivor=l?l:i;const auto& dependencies=l?ld:ind;if(survivor&&(*survivor!=*b||dependencies.contains(id)))p.unstable.insert(id);}
    }
    std::map<std::uint32_t,std::vector<std::uint32_t>> newDependents;
    for(auto id:ids){auto l=Detail::Lookup(ln,id),i=Detail::Lookup(in,id);auto n=l?l:i;if(!Detail::Lookup(bn,id)&&(!l||!i)&&n&&n->kind==G::NodeKind::Action&&n->target)newDependents[n->target].push_back(id);}
    std::vector<std::uint32_t> pending(p.unstable.begin(),p.unstable.end());while(!pending.empty()){auto id=pending.back();pending.pop_back();for(auto dependent:newDependents[id])if(p.unstable.insert(dependent).second)pending.push_back(dependent);}
    p.ok=true;return p;
}

inline MergeResult ResolveMerge(const MergePlan& plan,const Decisions& decisions={}){
    MergeResult r;if(!plan.ok)return r;r.ok=true;r.document.questEditorId=plan.local.questEditorId;
    const auto choose=[&](std::wstring key,std::uint32_t node,std::wstring field,std::wstring base,std::wstring local,std::wstring incoming){
        auto found=decisions.find(key);auto choice=found==decisions.end()?Choice::Unresolved:found->second;
        if(choice!=Choice::Local&&choice!=Choice::Incoming)choice=Choice::Unresolved;
        r.conflicts.push_back({std::move(key),node,std::move(field),std::move(base),std::move(local),std::move(incoming),choice});if(choice==Choice::Unresolved)++r.unresolved;
        return choice==Choice::Incoming?Choice::Incoming:Choice::Local;
    };
    std::map<std::uint32_t,Choice> nodeOrigin,targetOrigin,collisionOrigin;
    const auto bn=Detail::Nodes(plan.base),ln=Detail::Nodes(plan.local),in=Detail::Nodes(plan.incoming);
    std::set<std::uint32_t> ids;for(const auto& d:{&plan.base,&plan.local,&plan.incoming})for(const auto& n:d->nodes)ids.insert(n.id);
    for(auto id:ids){const auto b=Detail::Lookup(bn,id),l=Detail::Lookup(ln,id),i=Detail::Lookup(in,id);const auto prefix=L"node/"+std::to_wstring(id)+L"/";
        bool whole=plan.collisions.contains(id)||((!l||!i)&&plan.unstable.contains(id));
        if(whole){auto source=choose(prefix+L"presence",id,plan.collisions.contains(id)?L"Concurrent ID additions: choose identity and matching dependency provenance":L"Delete/edit or dependency-sensitive node presence",Detail::NodeText(b),Detail::NodeText(l),Detail::NodeText(i));const auto n=source==Choice::Local?l:i;nodeOrigin[id]=source;if(plan.collisions.contains(id))collisionOrigin[id]=source;if(n)r.document.nodes.push_back(*n);continue;}
        if(!b){if(l||i){r.document.nodes.push_back(*(l?l:i));nodeOrigin[id]=l?Choice::Local:Choice::Incoming;}continue;}
        if(!l||!i)continue; // An uncontested deletion wins over an unchanged copy.
        auto node=*l;
        const auto field=[&](const wchar_t* name,auto member,bool force=false){const auto& bv=b->*member;const auto& lv=l->*member;const auto& iv=i->*member;
            Choice source=Choice::Local;if(force||(lv!=iv&&lv!=bv&&iv!=bv))source=choose(prefix+name,id,name,Detail::Value(bv),Detail::Value(lv),Detail::Value(iv));else if(lv==bv)source=Choice::Incoming;
            node.*member=source==Choice::Local?lv:iv;return source;
        };
        field(L"kind",&G::Node::kind);field(L"title",&G::Node::title);field(L"text",&G::Node::text);field(L"binding",&G::Node::binding);field(L"index",&G::Node::index);
        field(L"x",&G::Node::x);field(L"y",&G::Node::y);field(L"entry",&G::Node::entry);field(L"terminal",&G::Node::terminal);field(L"action",&G::Node::action);field(L"reference",&G::Node::reference);
        targetOrigin[id]=field(L"target",&G::Node::target,plan.unstable.contains(l->target)||plan.unstable.contains(i->target));r.document.nodes.push_back(std::move(node));
    }
    // Node paint order is layout data. Preserve a single-side reorder; divergent
    // reorders require an explicit layout choice, independently of node fields.
    {std::map<std::uint32_t,G::Node> nodes;for(auto& n:r.document.nodes)nodes.emplace(n.id,std::move(n));
        const auto sharedOrder=[&](const G::Document& d){std::vector<std::uint32_t> order;for(const auto& n:d.nodes)if(nodes.contains(n.id)&&bn.contains(n.id)&&ln.contains(n.id)&&in.contains(n.id))order.push_back(n.id);return order;};
        auto b=sharedOrder(plan.base),l=sharedOrder(plan.local),i=sharedOrder(plan.incoming);Choice order=Choice::Local;
        if(l==b)order=Choice::Incoming;else if(l!=i&&i!=b){auto text=[](const auto& v){std::wstring s;for(auto id:v)s+=std::to_wstring(id)+L" ";return s;};order=choose(L"layout/node-order",0,L"Node paint order (layout)",text(b),text(l),text(i));}
        r.document.nodes.clear();const auto* first=order==Choice::Local?&plan.local:&plan.incoming;const auto* second=order==Choice::Local?&plan.incoming:&plan.local;
        for(const auto* d:{first,second,&plan.base})for(const auto& n:d->nodes){auto it=nodes.find(n.id);if(it!=nodes.end()){r.document.nodes.push_back(std::move(it->second));nodes.erase(it);}}}
    r.document.nextId=(std::max)({plan.base.nextId,plan.local.nextId,plan.incoming.nextId});
    auto be=Detail::Edges(plan.base),le=Detail::Edges(plan.local),ie=Detail::Edges(plan.incoming);std::set<Detail::Key> keys;for(const auto* map:{&be,&le,&ie})for(const auto& [key,value]:*map){(void)value;keys.insert(key);}
    std::map<Detail::Key,G::Edge> merged;std::map<Detail::Key,Choice> edgeOrigin;
    const auto lookup=[](const auto& map,const auto& key)->const G::Edge*{auto it=map.find(key);return it==map.end()?nullptr:it->second;};
    for(const auto& key:keys){const auto b=lookup(be,key),l=lookup(le,key),i=lookup(ie,key);const auto from=std::get<0>(key),to=std::get<1>(key);
        const bool sensitive=plan.unstable.contains(from)||plan.unstable.contains(to);
        const bool conflict=sensitive||(!b&&l&&i&&*l!=*i)||(b&&(!l||!i)&&((l&&*l!=*b)||(i&&*i!=*b)))||(b&&l&&i&&l->label!=i->label&&l->label!=b->label&&i->label!=b->label);
        const G::Edge* selected{};Choice origin=Choice::Local;
        if(conflict){origin=choose(L"edge/"+Detail::KeyId(key),from,sensitive?L"Link with an identity/presence dependency":L"Link label or delete/edit conflict",Detail::EdgeText(b),Detail::EdgeText(l),Detail::EdgeText(i));selected=origin==Choice::Local?l:i;}
        else if(!b){selected=l?l:i;origin=l?Choice::Local:Choice::Incoming;}
        else if(l&&i){selected=l->label==b->label?i:l;origin=selected==l?Choice::Local:Choice::Incoming;}
        if(selected){merged.emplace(key,*selected);edgeOrigin[key]=origin;}
    }
    std::map<Detail::Group,std::set<Detail::Key>> groups;for(const auto& [key,edge]:merged){(void)edge;groups[Detail::EdgeGroup(key)].insert(key);}
    std::set<Detail::Key> retainedKeys;for(const auto& [key,edge]:merged){(void)edge;retainedKeys.insert(key);}
    auto bs=Detail::Sequences(plan.base,retainedKeys),ls=Detail::Sequences(plan.local,retainedKeys),is=Detail::Sequences(plan.incoming,retainedKeys);
    for(const auto& [group,retained]:groups){const auto& b=bs[group];const auto& l=ls[group];const auto& i=is[group];auto order=Detail::MergeOrder(b,l,i,retained);
        if(!order){auto local=Detail::Preferred(l,i,retained),incoming=Detail::Preferred(i,l,retained);auto selected=choose(L"order/"+std::to_wstring(group.first)+L"/"+std::to_wstring(static_cast<int>(group.second)),group.first,L"Output execution order: selected side first, other retained outputs appended",Detail::OrderText(b),Detail::OrderText(local),Detail::OrderText(incoming));order=selected==Choice::Local?std::move(local):std::move(incoming);}
        for(const auto& key:*order)r.document.edges.push_back(merged.at(key));
    }
    const auto mergedNodes=Detail::Nodes(r.document);
    for(const auto& e:r.document.edges){if(!mergedNodes.contains(e.from)||!mergedNodes.contains(e.to))r.blockers.push_back(L"Dangling link "+Detail::KeyText(Detail::EdgeKey(e))+L". Resolve node/link presence consistently.");
        for(auto id:{e.from,e.to})if(plan.collisions.contains(id)&&edgeOrigin[Detail::EdgeKey(e)]!=collisionOrigin[id])r.blockers.push_back(L"Link "+Detail::KeyText(Detail::EdgeKey(e))+L" uses a different branch's identity for colliding node "+std::to_wstring(id)+L". Align the explicit choices.");}
    for(const auto& n:r.document.nodes)if(n.kind==G::NodeKind::Action&&n.target){if(!mergedNodes.contains(n.target))r.blockers.push_back(L"Action node "+std::to_wstring(n.id)+L" has dangling target "+std::to_wstring(n.target)+L". Resolve presence/target choices consistently.");
        if(plan.collisions.contains(n.target)){const auto source=targetOrigin.contains(n.id)?targetOrigin[n.id]:nodeOrigin[n.id];if(source!=collisionOrigin[n.target])r.blockers.push_back(L"Action node "+std::to_wstring(n.id)+L" would rebind to another branch's colliding node identity. Align the explicit choices.");}}
    r.structurallyValid=Detail::Safe(r.document)&&r.blockers.empty();
    if(!Detail::Safe(r.document))r.blockers.push_back(L"The merged document exceeds structural/payload limits.");
    if(G::Detail::Structural(r.document))r.diagnostics=G::Validate(r.document);
    r.ready=r.structurallyValid&&!r.unresolved;return r;
}

inline Impact Compare(const G::Document& base,const G::Document& current){
    Impact result;if(!Detail::Safe(base)||!Detail::Safe(current)){result.error=L"Both comparison snapshots must be bounded, structurally valid workspaces with unique links.";return result;}
    if(!Detail::SameQuest(base,current)){result.error=L"Compare snapshots from the same quest and common stable-ID workspace lineage.";return result;}
    result.ok=true;std::set<std::uint32_t> seeds,ids;for(const auto* d:{&base,&current})for(const auto& n:d->nodes)ids.insert(n.id);
    const auto bn=Detail::Nodes(base),cn=Detail::Nodes(current);
    for(auto id:ids){auto b=Detail::Lookup(bn,id),c=Detail::Lookup(cn,id);if(!b||!c){result.changes.push_back({id,b?L"Node removed":L"Node added",Detail::NodeText(b),Detail::NodeText(c),false});seeds.insert(id);continue;}
        const auto field=[&](const wchar_t* name,auto member,bool layout=false,bool affectsCode=true){if(b->*member!=c->*member){result.changes.push_back({id,name,Detail::Value(b->*member),Detail::Value(c->*member),layout});if(!layout&&affectsCode)seeds.insert(id);}};
        field(L"kind",&G::Node::kind);field(L"title",&G::Node::title,false,false);field(L"text",&G::Node::text);field(L"binding",&G::Node::binding);field(L"index",&G::Node::index);field(L"x",&G::Node::x,true);field(L"y",&G::Node::y,true);field(L"entry",&G::Node::entry);field(L"terminal",&G::Node::terminal);field(L"target",&G::Node::target);field(L"action",&G::Node::action);field(L"reference",&G::Node::reference);
    }
    const auto be=Detail::Edges(base),ce=Detail::Edges(current);std::set<Detail::Key> edgeKeys;for(const auto* map:{&be,&ce})for(const auto& [key,value]:*map){(void)value;edgeKeys.insert(key);}
    std::set<Detail::Group> groups;
    for(const auto& key:edgeKeys){auto b=be.find(key),c=ce.find(key);groups.insert(Detail::EdgeGroup(key));if(b==be.end()||c==ce.end()||*b->second!=*c->second){result.changes.push_back({std::get<0>(key),L"Link "+Detail::KeyText(key),b==be.end()?L"(absent)":Detail::EdgeText(b->second),c==ce.end()?L"(absent)":Detail::EdgeText(c->second),false});if(std::get<2>(key)!=G::EdgeKind::Data)seeds.insert(std::get<0>(key));}}
    std::set<Detail::Key> shared;for(const auto& key:edgeKeys)if(be.contains(key)&&ce.contains(key))shared.insert(key);auto bseq=Detail::Sequences(base,shared),cseq=Detail::Sequences(current,shared);
    for(const auto& group:groups){const auto& b=bseq[group];const auto& c=cseq[group];if(b!=c){result.changes.push_back({group.first,L"Output order ("+std::wstring(G::Name(group.second))+L")",Detail::OrderText(b),Detail::OrderText(c),false});if(group.second!=G::EdgeKind::Data)seeds.insert(group.first);}}
    {std::vector<std::uint32_t> b,c;for(const auto& n:base.nodes)if(cn.contains(n.id))b.push_back(n.id);for(const auto& n:current.nodes)if(bn.contains(n.id))c.push_back(n.id);if(b!=c)result.changes.push_back({0,L"Node paint order",L"Saved node stacking order",L"Current node stacking order",true});}
    std::set<std::uint32_t> roots;std::map<std::uint32_t,std::set<std::uint32_t>> reverse;
    for(const auto* d:{&base,&current}){
        const auto nodes=Detail::Nodes(*d);
        std::set<std::uint32_t> executableParents;
        for(const auto& e:d->edges){auto from=Detail::Lookup(nodes,e.from),to=Detail::Lookup(nodes,e.to);if(!from||!to||e.kind==G::EdgeKind::Data||!G::Detail::Executable(to->kind))continue;
            const bool valid=(from->kind==G::NodeKind::Condition?(e.kind==G::EdgeKind::True||e.kind==G::EdgeKind::False):e.kind==G::EdgeKind::Flow);
            if(valid){reverse[to->id].insert(from->id);if(G::Detail::Executable(from->kind))executableParents.insert(to->id);else roots.insert(from->id);}}
        for(const auto& n:d->nodes){if(n.kind==G::NodeKind::Stage||n.kind==G::NodeKind::Scene||n.kind==G::NodeKind::Dialogue||(G::Detail::Executable(n.kind)&&(!executableParents.contains(n.id)||n.entry)))roots.insert(n.id);
            if(n.kind==G::NodeKind::Action){auto expected=G::Detail::TargetKind(n.action);auto target=Detail::Lookup(nodes,n.target);if(expected&&target&&target->kind==*expected)reverse[target->id].insert(n.id);}}
    }
    std::set<std::uint32_t> affected;std::vector<std::uint32_t> pending(seeds.begin(),seeds.end());while(!pending.empty()){auto id=pending.back();pending.pop_back();if(!affected.insert(id).second)continue;auto found=reverse.find(id);if(found!=reverse.end())for(auto prior:found->second)pending.push_back(prior);}
    result.diagnostics=G::Validate(current);const bool beforeBlocked=G::HasErrors(G::Validate(base)),afterBlocked=G::HasErrors(result.diagnostics);
    if(beforeBlocked!=afterBlocked){result.changes.push_back({0,L"Global fragment validation",beforeBlocked?L"Fragment generation blocked":L"No validation error blocks generation",afterBlocked?L"Fragment generation blocked":L"No validation error blocks generation",false});affected.insert(roots.begin(),roots.end());}
    std::size_t budget=4000000;const auto estimate=[](const auto& d){return (d.nodes.size()+1)*(d.nodes.size()+d.edges.size()+1);};
    const auto perRoot=estimate(base)+estimate(current);
    for(auto id:roots)if(affected.contains(id)){RootImpact root;root.node=id;if(result.codeComparisons>=8||base.nodes.size()>256||current.nodes.size()>256||base.edges.size()>128||current.edges.size()>128||perRoot>budget)root.conservative=true;else{budget-=perRoot;auto b=G::CompileFragment(base,id),c=G::CompileFragment(current,id);root.beforeOk=b.ok;root.afterOk=c.ok;root.codeChanged=b.ok!=c.ok||b.code!=c.code;++result.codeComparisons;}result.roots.push_back(root);}
    return result;
}
} // namespace CKWTQuestChanges
