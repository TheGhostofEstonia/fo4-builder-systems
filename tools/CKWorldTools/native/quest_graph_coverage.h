// Bounded declaration coverage; manual branch choices are never Boolean proofs.
#pragma once
#include "quest_graph_walkthrough.h"
#include <atomic>
#include <thread>
#include <memory>
#include <deque>
#include <chrono>

namespace CKWTQuestCoverage {
namespace G=CKWTQuestGraph;
namespace W=CKWTQuestWalkthrough;
inline constexpr std::size_t MaxScenarios=128,MaxSteps=512,MaxDepth=128,MaxWork=1000000;
inline constexpr std::size_t MaxRows=32768,MaxTraceChars=32768,MaxTotalTraceChars=1024*1024;
enum class State { Complete,Truncated,Cancelled,Invalid };
enum class Visit { Witnessed,Unvisited,Unreachable };
struct Choice {std::uint32_t node{};std::size_t occurrence{};bool value{};};
struct Branch {
    std::uint32_t node{},target{};std::size_t occurrence{1},edge{SIZE_MAX};bool value{};
    Visit visit{Visit::Unvisited};std::size_t witness{SIZE_MAX};
};
struct Scenario {
    std::vector<Choice> choices;
    std::vector<W::TraceEntry> trace;
    W::StopReason stop{W::StopReason::Ready};
    std::size_t steps{},traceChars{};bool traceTruncated{},nativeUnknown{},progress{};
    std::vector<std::uint16_t> conflictingObjectives;
    std::wstring message;
};
struct Result {
    State state{State::Complete};std::uint32_t source{};
    std::vector<Branch> branches;std::vector<Scenario> scenarios;
    std::vector<G::Diagnostic> diagnostics;
    std::size_t work{},elapsedMs{};bool scenarioLimit{},traceLimited{},rowLimit{};
    std::wstring summary;
};
inline std::wstring_view Name(Visit v){switch(v){case Visit::Witnessed:return L"Witnessed manual choice";case Visit::Unvisited:return L"Unvisited / unknown";case Visit::Unreachable:return L"Outside selected explicit fragment";}return L"Unknown";}
namespace Detail {
inline std::wstring Lower(std::wstring s){for(auto& c:s)if(c>=L'A'&&c<=L'Z')c+=L'a'-L'A';return s;}
// Cheap input admission happens before copying a worker snapshot. Full Unicode
// and record validation is cancellable on the worker, one bounded string at a time.
inline bool CaptureBounded(const G::Document& d){
    if(d.nodes.size()>G::MaxNodes||d.edges.size()>G::MaxEdges||d.questEditorId.size()>99)return false;
    std::size_t chars=d.questEditorId.size();
    for(const auto& n:d.nodes){if(n.title.size()>256||n.text.size()>65536||n.binding.size()>99)return false;chars+=n.title.size()+n.text.size()+n.binding.size();if(n.reference){const auto& c=*n.reference;if(c.questEditorId.size()>99||c.nativeCellDisplay.size()>1024||c.referenceDisplay.size()>1024)return false;chars+=c.questEditorId.size()+c.nativeCellDisplay.size()+c.referenceDisplay.size();}if(chars>G::MaxPayloadBytes)return false;}
    for(const auto& e:d.edges){if(e.label.size()>256)return false;chars+=e.label.size();if(chars>G::MaxPayloadBytes)return false;}
    return true;
}
class Analysis {
    const G::Document& d;const std::atomic_bool* cancel;Result r;
    std::map<std::uint32_t,const G::Node*> nodes;
    std::map<std::uint32_t,std::vector<std::size_t>> outgoing;
    std::set<std::uint32_t> possible;
    std::map<std::tuple<std::uint32_t,std::size_t,bool,std::size_t>,std::size_t> rows;
    std::size_t totalTrace{};
    bool Tick(){if(cancel&&cancel->load(std::memory_order_relaxed)){r.state=State::Cancelled;return false;}if(++r.work>MaxWork){r.state=State::Truncated;return false;}return true;}
    const G::Node* Node(std::uint32_t id)const{auto it=nodes.find(id);return it==nodes.end()?nullptr:it->second;}
    void Error(std::uint32_t id,std::wstring text){r.diagnostics.push_back({G::Severity::Error,id,std::move(text)});r.state=State::Invalid;}
    bool Setup(){
        if(!CaptureBounded(d)||!CKWTQuest::ValidQuestId(d.questEditorId)||!d.nextId){Error(0,L"Malformed or oversized coverage snapshot.");return false;}
        std::map<std::pair<G::NodeKind,unsigned>,std::uint32_t> indexes;std::set<std::wstring> aliases;
        for(const auto& n:d.nodes){if(!Tick())return false;
            if(!n.id||n.id>=d.nextId||!nodes.emplace(n.id,&n).second||static_cast<unsigned>(n.kind)>7||static_cast<unsigned>(n.action)>=G::ActionKindCount||!std::isfinite(n.x)||!std::isfinite(n.y)||std::abs(n.x)>1000000||std::abs(n.y)>1000000||!G::Detail::Text(n.title,256)||!G::Detail::Text(n.text,65536,true)||!G::Detail::Text(n.binding,99)){Error(n.id,L"Invalid graph node structure or Unicode.");return false;}
            if(n.reference&&(!CKWTQuest::Valid(*n.reference)||n.reference->kind!=CKWTQuest::CardKind::Reference)){Error(n.id,L"Invalid attached reference card.");return false;}
            if((n.kind==G::NodeKind::Stage||n.kind==G::NodeKind::Objective||n.kind==G::NodeKind::Alias)&&!indexes.emplace(std::make_pair(n.kind,n.index),n.id).second)Error(n.id,L"Duplicate native index within this node kind.");
            if(n.kind==G::NodeKind::Stage&&n.index==65535)Error(n.id,L"Stage 65535 is CK's None sentinel.");
            if(n.kind==G::NodeKind::Alias&&(!CKWTQuest::ValidQuestId(n.binding)||!aliases.insert(Lower(n.binding)).second))Error(n.id,L"Invalid or duplicated native alias name.");
            if(n.kind==G::NodeKind::Scene&&!G::Detail::Identifier(n.binding))Error(n.id,L"Invalid Scene property identifier.");
            if(n.kind==G::NodeKind::Condition&&!G::Detail::Expression(n.text))Error(n.id,L"A condition requires a balanced single Boolean expression.");
            if(n.kind==G::NodeKind::Action&&n.action==G::ActionKind::ForceAliasTo&&!G::Detail::Identifier(n.binding))Error(n.id,L"Invalid ObjectReference property identifier.");
            if(n.kind==G::NodeKind::Action&&n.action==G::ActionKind::CustomFragment&&n.text.empty())Error(n.id,L"Custom fragment is empty.");
        }
        std::map<std::uint32_t,std::size_t> degrees;
        for(const auto& n:d.nodes){if(!Tick())return false;if(G::Detail::Executable(n.kind))degrees[n.id]=0;
            if(n.kind==G::NodeKind::Action)if(auto expected=G::Detail::TargetKind(n.action)){auto target=Node(n.target);if(!target||target->kind!=*expected)Error(n.id,L"Action target is missing or has the wrong node type.");}}
        for(std::size_t i=0;i<d.edges.size();++i){if(!Tick())return false;const auto& e=d.edges[i];auto a=Node(e.from),b=Node(e.to);
            if(!a||!b||static_cast<unsigned>(e.kind)>3||!G::Detail::Text(e.label,256)){Error(e.from,L"Invalid or missing link endpoint.");continue;}
            outgoing[e.from].push_back(i);
            if((e.kind==G::EdgeKind::True||e.kind==G::EdgeKind::False)&&a->kind!=G::NodeKind::Condition)Error(e.from,L"True/False links require a condition source.");
            if(e.kind==G::EdgeKind::Flow&&a->kind==G::NodeKind::Condition)Error(e.from,L"A condition requires True/False outputs.");
            if(G::Detail::Flow(e.kind)&&degrees.contains(e.from)&&degrees.contains(e.to))++degrees[e.to];
        }
        if(r.state==State::Invalid)return false;
        std::vector<std::uint32_t> ready;for(auto [id,n]:degrees)if(!n)ready.push_back(id);std::size_t processed{};
        while(!ready.empty()){if(!Tick())return false;auto id=ready.back();ready.pop_back();++processed;for(auto edge:outgoing[id]){if(!Tick())return false;const auto& e=d.edges[edge];if(G::Detail::Flow(e.kind)&&degrees.contains(e.to)&&!--degrees[e.to])ready.push_back(e.to);}}
        if(processed!=degrees.size()){Error(0,L"Action/condition cycle cannot form a finite fragment.");return false;}
        // Enforce the existing snapshot wire limit exactly, but yield cancellation
        // between nodes/edges rather than calling the monolithic Encode helper.
        {
            G::Detail::Writer wire;wire.String(d.questEditorId);wire.Number(d.nextId);wire.Number(d.nodes.size());
            for(const auto& n:d.nodes){if(!Tick())return false;wire.Number(n.id);wire.Number(static_cast<int>(n.kind));wire.String(n.title);wire.String(n.text);wire.String(n.binding);wire.Number(n.index);wire.Number(n.x);wire.Number(n.y);wire.Number(n.entry?1:0);wire.Number(n.terminal?1:0);wire.Number(n.target);wire.Number(static_cast<int>(n.action));wire.String(n.reference?*CKWTQuest::Encode(*n.reference):L"");}
            wire.Number(d.edges.size());for(const auto& e:d.edges){if(!Tick())return false;wire.Number(e.from);wire.Number(e.to);wire.Number(static_cast<int>(e.kind));wire.String(e.label);}if(wire.data.size()>G::MaxPayloadBytes){Error(0,L"Coverage snapshot exceeds the graph's 8 MiB wire limit.");return false;}
        }
        auto source=Node(r.source);if(!source||(source->kind!=G::NodeKind::Stage&&!G::Detail::Executable(source->kind))){Error(r.source,L"Select a stage, action or condition as the source.");return false;}
        // This is syntactic explicit reachability, deliberately crossing custom
        // source only for potential/unknown classification, never for execution.
        std::vector<std::uint32_t> pending{r.source};
        while(!pending.empty()){if(!Tick())return false;auto id=pending.back();pending.pop_back();if(!possible.insert(id).second)continue;auto n=Node(id);
            for(auto ei:outgoing[id]){if(!Tick())return false;const auto& e=d.edges[ei];const bool flow=n->kind==G::NodeKind::Condition?(e.kind==G::EdgeKind::True||e.kind==G::EdgeKind::False):e.kind==G::EdgeKind::Flow;if(flow&&G::Detail::Executable(Node(e.to)->kind))pending.push_back(e.to);}}
        // Same finite expansion/property admission as CompileFragment, with
        // indexed edges and cancellation instead of repeated global validation.
        std::size_t chars{},active{};std::map<std::wstring,std::wstring> properties;
        const auto property=[&](std::wstring name,std::wstring type,std::uint32_t id){auto [it,fresh]=properties.emplace(Lower(std::move(name)),type);if(!fresh&&it->second!=type)Error(id,L"Case-insensitive generated property type conflict.");};
        const auto line=[&](std::size_t depth,std::size_t count){chars+=depth*4+count+2;return chars<=65536;};
        std::function<bool(const G::Node&,std::size_t)> emit;
        std::function<bool(const G::Node&,G::EdgeKind,std::size_t)> outputs=[&](const G::Node& n,G::EdgeKind k,std::size_t depth){for(auto ei:outgoing[n.id]){if(!Tick())return false;const auto& e=d.edges[ei];if(e.kind==k&&G::Detail::Executable(Node(e.to)->kind)&&!emit(*Node(e.to),depth))return false;}return true;};
        emit=[&](const G::Node& n,std::size_t depth){if(!Tick())return false;if(depth>128||active>=128){Error(n.id,L"Fragment expansion exceeds the compiler's depth bound.");return false;}++active;bool fits=true;
            if(n.kind==G::NodeKind::Condition){fits=line(depth,n.text.size()+3)&&outputs(n,G::EdgeKind::True,depth+1);bool hasFalse=false;for(auto ei:outgoing[n.id]){if(!Tick())return false;if(d.edges[ei].kind==G::EdgeKind::False)hasFalse=true;}if(hasFalse)fits=fits&&line(depth,4)&&outputs(n,G::EdgeKind::False,depth+1);fits=fits&&line(depth,5);}
            else {const auto* t=Node(n.target);
            // Exact statement strings keep expansion admission aligned with the
            // compiler while avoiding arbitrary custom-source interpretation.
            const auto code=G::Detail::ActionStatement(n,t,[&](std::wstring type,std::wstring name,bool){property(std::move(name),std::move(type),n.id);});
            fits=line(depth,code.size())&&outputs(n,G::EdgeKind::Flow,depth);}
            --active;if(!fits&&r.state==State::Complete)Error(n.id,L"Fragment expansion exceeds the compiler's 64 KiB body bound.");return fits&&r.state==State::Complete;};
        const bool admitted=G::Detail::Executable(source->kind)?emit(*source,0):outputs(*source,G::EdgeKind::Flow,0);
        return admitted&&r.state==State::Complete;
    }
    void Trace(Scenario& s,std::uint32_t id,std::wstring text){
        if(text.size()>192){text.resize(178);text+=L" [abbreviated]";}
        if(s.trace.size()>=1024||totalTrace+text.size()>MaxTotalTraceChars){s.traceTruncated=true;r.traceLimited=true;return;}
        if(s.traceChars+text.size()>MaxTraceChars){s.traceTruncated=true;r.traceLimited=true;return;}
        s.traceChars+=text.size();totalTrace+=text.size();s.trace.push_back({id,std::move(text)});
    }
    void Row(std::uint32_t node,std::size_t occurrence,bool value,std::size_t edge,std::size_t witness=SIZE_MAX){
        const auto key=std::make_tuple(node,occurrence,value,edge);auto it=rows.find(key);
        if(it==rows.end()){if(r.branches.size()>=MaxRows){r.rowLimit=true;return;}it=rows.emplace(key,r.branches.size()).first;
            Branch b;b.node=node;b.occurrence=occurrence;b.value=value;b.edge=edge;b.target=edge==SIZE_MAX?0:d.edges[edge].to;b.visit=possible.contains(node)?Visit::Unvisited:Visit::Unreachable;r.branches.push_back(b);}
        auto& row=r.branches[it->second];if(witness!=SIZE_MAX){row.visit=Visit::Witnessed;if(row.witness==SIZE_MAX)row.witness=witness;}
    }
    void ChoiceRows(std::uint32_t id,std::size_t occurrence,bool value,std::size_t witness=SIZE_MAX){bool any=false;for(auto ei:outgoing[id]){if(!Tick())return;const auto& e=d.edges[ei];if(e.kind==(value?G::EdgeKind::True:G::EdgeKind::False)){any=true;Row(id,occurrence,value,ei,witness);}}if(!any)Row(id,occurrence,value,SIZE_MAX,witness);}
    void Run(const std::vector<bool>& preset,std::deque<std::vector<bool>>& pending,std::size_t& scheduled){
        Scenario s;std::map<std::uint32_t,std::size_t> occurrence;std::map<std::uint16_t,unsigned> objectives;std::vector<bool> decisions;
        struct Frame {std::uint32_t node;std::size_t depth;};std::vector<Frame> stack;bool planning{};
        const auto outputs=[&](std::uint32_t id,G::EdgeKind kind,std::size_t depth){
            const auto& edges=outgoing[id];for(auto it=edges.rbegin();it!=edges.rend();++it){if(!Tick())return false;const auto& e=d.edges[*it];if(e.kind!=kind)continue;auto n=Node(e.to);
                if(G::Detail::Executable(n->kind)){if(stack.size()>=4096){s.stop=W::StopReason::Limit;s.message=L"Pending declaration bound reached.";return false;}stack.push_back({n->id,depth});}
                else {planning=true;s.nativeUnknown=true;Trace(s,n->id,L"Planning link to native "+std::wstring(G::Name(n->kind))+L"; not executed.");}}
            return true;};
        auto source=Node(r.source);if(source->kind==G::NodeKind::Stage){Trace(s,source->id,L"Manually entered selected stage "+std::to_wstring(source->index)+L".");outputs(source->id,G::EdgeKind::Flow,0);}else stack.push_back({source->id,0});
        while(!stack.empty()&&r.state==State::Complete){if(!Tick())break;if(s.steps>=MaxSteps){s.stop=W::StopReason::Limit;s.message=L"512 declaration steps reached; remaining path is unvisited.";break;}auto frame=stack.back();stack.pop_back();auto n=Node(frame.node);if(frame.depth>=MaxDepth){s.stop=W::StopReason::Limit;s.message=L"128 executable depth reached; remaining path is unvisited.";break;}++s.steps;
            if(n->kind==G::NodeKind::Condition){auto ordinal=++occurrence[n->id];bool value=false;const auto at=decisions.size();
                if(at<preset.size())value=preset[at];else if(scheduled<MaxScenarios){auto alternative=decisions;alternative.push_back(true);pending.push_back(std::move(alternative));++scheduled;}else r.scenarioLimit=true;
                decisions.push_back(value);s.choices.push_back({n->id,ordinal,value});if(ordinal>1){ChoiceRows(n->id,ordinal,false);ChoiceRows(n->id,ordinal,true);}ChoiceRows(n->id,ordinal,value,r.scenarios.size());Trace(s,n->id,L"Manual choice #"+std::to_wstring(ordinal)+(value?L": True. ":L": False. ")+n->text);if(!outputs(n->id,value?G::EdgeKind::True:G::EdgeKind::False,frame.depth+1))break;continue;}
            Trace(s,n->id,n->action==G::ActionKind::CustomFragment?L"Stopped before arbitrary custom source; not evaluated.":L"Requested "+std::wstring(G::Name(n->action))+L".");
            if(n->action==G::ActionKind::CustomFragment){s.stop=W::StopReason::CustomSource;s.nativeUnknown=true;s.message=L"Custom source is unknown; no later declarations on this path were executed.";Trace(s,n->id,n->text);break;}
            if(!outputs(n->id,G::EdgeKind::Flow,frame.depth+1))break;
            auto target=Node(n->target);
            switch(n->action){
            case G::ActionKind::SetStage:s.progress=true;s.nativeUnknown=true;Trace(s,n->id,L"SetStage("+std::to_wstring(target->index)+L") boundary. Native success/scheduling unknown; requested stage NOT entered.");break;
            case G::ActionKind::CompleteAllObjectives:case G::ActionKind::FailAllObjectives:case G::ActionKind::CompleteQuest:s.progress=true;break;
            case G::ActionKind::StopQuest:s.progress=true;s.nativeUnknown=true;Trace(s,n->id,L"Quest shutdown boundary; native shutdown effects remain unknown.");break;
            case G::ActionKind::ShowObjective:case G::ActionKind::HideObjective:case G::ActionKind::CompleteObjective:case G::ActionKind::FailObjective:{s.progress=true;auto& flags=objectives[target->index];flags|=n->action==G::ActionKind::CompleteObjective?1u:n->action==G::ActionKind::FailObjective?2u:0u;if(flags==3&&std::find(s.conflictingObjectives.begin(),s.conflictingObjectives.end(),target->index)==s.conflictingObjectives.end())s.conflictingObjectives.push_back(target->index);break;}
            default:s.nativeUnknown=true;Trace(s,n->id,L"Native scene/alias boundary; its result and events remain unknown.");break;
            }
            if(n->action==G::ActionKind::SetStage||n->action==G::ActionKind::StartScene||n->action==G::ActionKind::StopScene||n->action==G::ActionKind::ForceAliasTo||n->action==G::ActionKind::ClearAlias||n->action==G::ActionKind::StopQuest){if(!stack.empty())Trace(s,n->id,L"Continue current fragment only, preserving compiler declaration order.");}
        }
        if(s.stop==W::StopReason::Ready){s.stop=planning?W::StopReason::NativeBoundary:W::StopReason::Complete;s.message=planning?L"Explicit declarations exhausted; planning/native links were not executed.":L"Explicit declarations exhausted; requested effects are not observed game state.";}
        if(!s.progress&&s.stop==W::StopReason::Complete)s.message+=source->terminal?L" Terminal source has no explicit progress request; review as context, not an error.":L" No explicit progress request; native events or intentional setup may explain this.";
        if(!s.conflictingObjectives.empty())Trace(s,r.source,L"Authoring review: this path requests both completion and failure for the same objective.");
        if(s.stop==W::StopReason::Limit&&r.state==State::Complete)r.state=State::Truncated;
        r.scenarios.push_back(std::move(s));
    }
public:
    Analysis(const G::Document& doc,std::uint32_t source,const std::atomic_bool* stop):d(doc),cancel(stop){r.source=source;}
    Result Execute(){const auto started=std::chrono::steady_clock::now();
        if(Setup()){
            for(const auto& n:d.nodes)if(n.kind==G::NodeKind::Condition){if(!Tick())break;ChoiceRows(n.id,1,false);ChoiceRows(n.id,1,true);}
            std::deque<std::vector<bool>> pending(1);std::size_t scheduled=1;
            while(!pending.empty()&&r.state==State::Complete){auto next=std::move(pending.front());pending.pop_front();Run(next,pending,scheduled);}
            if(r.state==State::Complete&&(r.scenarioLimit||r.rowLimit))r.state=State::Truncated;
        }
        std::size_t covered{},outside{};for(const auto& b:r.branches){covered+=b.visit==Visit::Witnessed;outside+=b.visit==Visit::Unreachable;}
        r.elapsedMs=static_cast<std::size_t>(std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now()-started).count());
        r.summary=L"Manual declaration coverage: "+std::to_wstring(covered)+L" / "+std::to_wstring(r.branches.size())+L" branch-edge occurrences witnessed; "+std::to_wstring(outside)+L" outside the selected explicit fragment. "+std::to_wstring(r.scenarios.size())+L" scenarios.\r\nLimits: 128 scenarios, 512 steps/path, depth 128, 1,000,000 work visits. Conditions are independent manual choices, not Boolean feasibility or gameplay proofs. Native operations stay unknown; requested stages are never entered automatically.";
        if(r.state==State::Truncated)r.summary+=L"\r\nTRUNCATED: remaining branches are unvisited/unknown, not proven unreachable.";
        if(r.state==State::Cancelled)r.summary+=L"\r\nCANCELLED: this is a partial result.";
        if(r.state==State::Invalid)r.summary+=L"\r\nINVALID: fix admission diagnostics before interpreting coverage.";
        if(r.traceLimited)r.summary+=L"\r\nWitness text was abbreviated or capped; manual choices remain listed.";
        return std::move(r);
    }
};
}
inline Result Analyze(const G::Document& document,std::uint32_t source,const std::atomic_bool* cancel=nullptr){try{return Detail::Analysis(document,source,cancel).Execute();}catch(...){Result r;r.source=source;r.state=State::Invalid;r.summary=L"Coverage analysis was refused; no native or game data was accessed.";return r;}}
class Job {
    G::Document snapshot_;std::atomic_bool cancel_{false},done_{false};std::thread worker_;Result result_;
public:
    Job(const Job&)=delete;Job& operator=(const Job&)=delete;
    explicit Job(const G::Document& d,std::uint32_t source){if(!Detail::CaptureBounded(d))throw std::invalid_argument("Coverage snapshot exceeds supported bounds");snapshot_=d;worker_=std::thread([this,source]{result_=Analyze(snapshot_,source,&cancel_);done_.store(true,std::memory_order_release);});}
    ~Job(){Cancel();if(worker_.joinable())worker_.join();}
    void Cancel(){cancel_.store(true,std::memory_order_relaxed);}
    const Result* Poll()const{return done_.load(std::memory_order_acquire)?&result_:nullptr;}
    const G::Document& Snapshot()const{return snapshot_;}
};
} // namespace CKWTQuestCoverage
