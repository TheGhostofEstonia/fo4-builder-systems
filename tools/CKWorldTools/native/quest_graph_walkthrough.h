// Offline declaration walkthrough, not a Papyrus VM or a native quest simulator.
#pragma once
#include "quest_graph.h"
#include <limits>

namespace CKWTQuestWalkthrough {
namespace G=CKWTQuestGraph;
inline constexpr std::size_t MaxSteps=512,MaxTrace=1024,MaxPending=16384,MaxDepth=128,MaxTraceText=2048;
enum class StopReason {Ready,ConditionChoice,StageRequested,NativeBoundary,CustomSource,Complete,Invalid,Limit};
inline std::wstring_view Name(StopReason s){switch(s){case StopReason::Ready:return L"Ready for next declaration";case StopReason::ConditionChoice:return L"Choose the condition result manually";case StopReason::StageRequested:return L"Stage requested; native execution is unknown";case StopReason::NativeBoundary:return L"Native event boundary; runtime outcome is unknown";case StopReason::CustomSource:return L"Stopped at arbitrary custom source";case StopReason::Complete:return L"Explicit fragment declarations finished";case StopReason::Invalid:return L"Cannot walk this document";case StopReason::Limit:return L"Walkthrough safety bound reached";}return L"Unknown";}
struct ObjectiveRequests {std::optional<bool> displayed,completed,failed;};
enum class SceneRequest {Start,Stop};
struct AliasRequest {bool clear{};std::wstring referenceProperty;};
struct QuestRequests {bool completeAllObjectives{},failAllObjectives{},completeQuest{},stopQuest{};};
struct Effects {
    std::vector<std::uint16_t> manuallyEnteredStages,requestedStages;
    std::map<std::uint16_t,ObjectiveRequests> objectives;
    std::map<std::wstring,SceneRequest> scenes;
    std::map<std::wstring,AliasRequest> aliases;
    QuestRequests quest;
};
struct TraceEntry {std::uint32_t node{};std::wstring text;};

class Engine {
    struct Frame {std::uint32_t node{};std::size_t depth{};bool exit{};};
    G::Document snapshot_;std::string identity_;std::vector<G::Diagnostic> diagnostics_;
    StopReason status_=StopReason::Invalid;std::wstring message_;Effects effects_;
    std::vector<TraceEntry> trace_;std::vector<Frame> pending_;std::set<std::uint32_t> path_;
    std::uint32_t source_{},current_{},requested_{};std::size_t steps_{},choiceDepth_{};
    bool nativeLinks_{};

    bool Record(std::uint32_t node,std::wstring text){if(trace_.size()>=MaxTrace){status_=StopReason::Limit;message_=L"Trace limit reached. Restart with a smaller explicit fragment.";return false;}if(text.size()>MaxTraceText){text.resize(MaxTraceText-20);text+=L" [text abbreviated]";}trace_.push_back({node,std::move(text)});return true;}
    bool Fail(StopReason status,std::wstring message){status_=status;message_=std::move(message);return false;}
    bool Push(std::uint32_t node,std::size_t depth,bool exit){if(pending_.size()>=MaxPending)return Fail(StopReason::Limit,L"Pending declaration limit reached.");pending_.push_back({node,depth,exit});return true;}
    bool Outputs(const G::Node& node,G::EdgeKind kind,std::size_t depth){
        // The compiler visits edges in document order, depth first. Reverse
        // insertion into this LIFO stack preserves that exact order, including
        // repeated convergent actions; there is deliberately no global visited set.
        for(auto it=snapshot_.edges.rbegin();it!=snapshot_.edges.rend();++it)if(it->from==node.id&&it->kind==kind){
            auto* target=snapshot_.Find(it->to);if(!target)continue;
            if(G::Detail::Executable(target->kind)){if(!Push(target->id,depth,false))return false;}
            else {nativeLinks_=true;if(!Record(target->id,L"Planning link to "+std::wstring(G::Name(target->kind))+L" is not an executable fragment edge; native events are not simulated."))return false;}
        }return true;
    }
    bool Begin(std::uint32_t source,bool clearEffects){
        // Regenerate admission diagnostics for this source on every restart:
        // generated property conflicts can differ between fragment sources.
        diagnostics_=G::CompileFragment(snapshot_,source).diagnostics;
        if(G::HasErrors(diagnostics_))return Fail(StopReason::Invalid,L"Fix document validation errors before walking its generated declarations.");
        auto* node=snapshot_.Find(source);if(!node)return Fail(StopReason::Invalid,L"The selected source is absent from this snapshot.");
        if(node->kind!=G::NodeKind::Stage&&!G::Detail::Executable(node->kind))return Fail(StopReason::NativeBoundary,L"Choose a stage, action or condition. Native scenes/dialogue/events cannot be executed offline.");
        pending_.clear();path_.clear();current_=0;requested_=0;choiceDepth_=0;nativeLinks_=false;source_=source;status_=StopReason::Ready;message_=L"This run follows declarations only; it never reads or changes the game.";
        if(clearEffects){effects_={};trace_.clear();steps_=0;}
        if(node->kind==G::NodeKind::Stage){effects_.manuallyEnteredStages.push_back(node->index);if(!Record(node->id,L"Manually entered stage "+std::to_wstring(node->index)+L" in this offline snapshot."))return false;return Outputs(*node,G::EdgeKind::Flow,0);}
        return Push(node->id,0,false);
    }
    bool Finish(){if(nativeLinks_)return Fail(StopReason::NativeBoundary,L"No more explicit actions. Ordinary links to stages, scenes or dialogue need native events and were not executed.");status_=StopReason::Complete;message_=L"The chosen fragment's explicit declarations are exhausted. Requested effects are not proof of game state.";return true;}
    bool Action(const G::Node& node){
        const auto* target=snapshot_.Find(node.target);
        auto required=[&](G::NodeKind kind){return target&&target->kind==kind;};
        switch(node.action){
        case G::ActionKind::SetStage:
            if(!required(G::NodeKind::Stage))return Fail(StopReason::Invalid,L"The requested stage target is missing.");
            effects_.requestedStages.push_back(target->index);requested_=target->id;
            if(!Record(node.id,L"Requested SetStage("+std::to_wstring(target->index)+L"). Its native success, side effects and fragment scheduling are unknown."))return false;
            status_=StopReason::StageRequested;message_=L"Continue the current fragment, or explicitly enter the requested stage. Entering it discards this fragment's pending declarations.";return true;
        case G::ActionKind::ShowObjective:case G::ActionKind::HideObjective:case G::ActionKind::CompleteObjective:case G::ActionKind::FailObjective:{
            if(!required(G::NodeKind::Objective))return Fail(StopReason::Invalid,L"The objective target is missing.");auto& objective=effects_.objectives[target->index];
            if(node.action==G::ActionKind::ShowObjective||node.action==G::ActionKind::HideObjective)objective.displayed=node.action==G::ActionKind::ShowObjective;else if(node.action==G::ActionKind::CompleteObjective)objective.completed=true;else objective.failed=true;
            return Record(node.id,L"Requested "+std::wstring(G::Name(node.action))+L" for objective "+std::to_wstring(target->index)+L".");}
        case G::ActionKind::StartScene:case G::ActionKind::StopScene:
            if(!required(G::NodeKind::Scene))return Fail(StopReason::Invalid,L"The scene target is missing.");effects_.scenes[target->binding]=node.action==G::ActionKind::StartScene?SceneRequest::Start:SceneRequest::Stop;
            if(!Record(node.id,L"Requested "+target->binding+(node.action==G::ActionKind::StartScene?L".Start()":L".Stop()")+L". Native scene/dialogue events and script side effects are unknown."))return false;
            status_=StopReason::NativeBoundary;message_=L"Scene request recorded, without pretending the scene ran. Continue only to inspect the remaining current-fragment declarations.";return true;
        case G::ActionKind::ForceAliasTo:case G::ActionKind::ClearAlias:
            if(!required(G::NodeKind::Alias))return Fail(StopReason::Invalid,L"The alias target is missing.");effects_.aliases[target->binding]={node.action==G::ActionKind::ClearAlias,node.action==G::ActionKind::ForceAliasTo?node.binding:L""};
            if(!Record(node.id,node.action==G::ActionKind::ClearAlias?L"Requested alias "+target->binding+L".Clear(); actual alias/script events are unknown.":L"Requested alias "+target->binding+L".ForceRefTo("+node.binding+L"); the property value and native result are unknown."))return false;
            status_=StopReason::NativeBoundary;message_=L"Alias request recorded. No reference property was resolved and no native event was simulated.";return true;
        case G::ActionKind::CompleteAllObjectives:effects_.quest.completeAllObjectives=true;return Record(node.id,L"Requested CompleteAllObjectives() for this quest.");
        case G::ActionKind::FailAllObjectives:effects_.quest.failAllObjectives=true;return Record(node.id,L"Requested FailAllObjectives() for this quest.");
        case G::ActionKind::CompleteQuest:effects_.quest.completeQuest=true;return Record(node.id,L"Requested CompleteQuest(); the quest is flagged completed, not stopped.");
        case G::ActionKind::StopQuest:
            effects_.quest.stopQuest=true;
            if(!Record(node.id,L"Requested Stop(). Native quest shutdown, alias clearing and later script events are unknown."))return false;
            status_=StopReason::NativeBoundary;message_=L"Quest shutdown requested, without pretending it completed. Continue only to inspect the remaining current-fragment declarations.";return true;
        case G::ActionKind::CustomFragment:
            if(!Record(node.id,L"Stopped before arbitrary source: "+node.text))return false;
            status_=StopReason::CustomSource;message_=L"Custom Papyrus is not evaluated. Its later control flow and effects are unknown; restart from another source to inspect it separately.";return true;
        }return Fail(StopReason::Invalid,L"Unsupported action kind.");
    }
public:
    Engine(const G::Document& document,std::uint32_t source){
        try {identity_=G::Encode(document);std::wstring error;auto copy=G::Decode(identity_,&error);if(!copy){message_=error;return;}snapshot_=std::move(*copy);Begin(source,true);}catch(const std::exception&){status_=StopReason::Invalid;message_=L"The document cannot be captured as a bounded, valid UTF-8 snapshot.";}
    }
    const G::Document& Snapshot()const{return snapshot_;}
    const std::vector<G::Diagnostic>& Diagnostics()const{return diagnostics_;}
    const std::vector<TraceEntry>& Trace()const{return trace_;}
    const Effects& RequestedEffects()const{return effects_;}
    StopReason Status()const{return status_;}
    const std::wstring& Message()const{return message_;}
    std::uint32_t Source()const{return source_;}
    std::uint32_t CurrentNode()const{return current_;}
    std::uint32_t RequestedStageNode()const{return requested_;}
    std::size_t Steps()const{return steps_;}
    bool MatchesSnapshot(const G::Document& document)const{try{return G::Encode(document)==identity_;}catch(...){return false;}}
    bool CanContinue()const{return (status_==StopReason::StageRequested||status_==StopReason::NativeBoundary)&&!pending_.empty();}
    bool Step(){
        if(status_!=StopReason::Ready)return false;
        while(!pending_.empty()&&pending_.back().exit){path_.erase(pending_.back().node);pending_.pop_back();}
        if(pending_.empty())return Finish();
        if(steps_>=MaxSteps)return Fail(StopReason::Limit,L"The run reached 512 declaration steps. Restart from a smaller fragment source.");
        auto frame=pending_.back();pending_.pop_back();auto* node=snapshot_.Find(frame.node);if(!node)return Fail(StopReason::Invalid,L"A snapshot node is missing.");
        if(frame.depth>=MaxDepth||path_.size()>=MaxDepth||!path_.insert(node->id).second)return Fail(StopReason::Limit,L"The declaration path exceeded its depth bound or contains a cycle.");
        ++steps_;current_=node->id;if(!Push(node->id,frame.depth,true))return false;
        if(node->kind==G::NodeKind::Condition){choiceDepth_=frame.depth;status_=StopReason::ConditionChoice;message_=node->text;return Record(node->id,L"Condition requires a manual True / False choice: "+node->text);}
        if(node->kind!=G::NodeKind::Action)return Fail(StopReason::NativeBoundary,L"This node needs a native event.");
        // The compiler emits the action, then its Flow children. Enqueue those
        // children before pausing so Continue correctly resumes the same fragment.
        if(node->action!=G::ActionKind::CustomFragment&&!Outputs(*node,G::EdgeKind::Flow,frame.depth+1))return false;
        return Action(*node);
    }
    bool Choose(bool value){if(status_!=StopReason::ConditionChoice)return false;auto* node=snapshot_.Find(current_);if(!node)return false;if(!Record(node->id,value?L"Manual condition result: True.":L"Manual condition result: False."))return false;status_=StopReason::Ready;message_=L"Only the chosen branch's explicit actions will be walked.";return Outputs(*node,value?G::EdgeKind::True:G::EdgeKind::False,choiceDepth_+1);}
    bool ContinueCurrentFragment(){if(!CanContinue())return false;status_=StopReason::Ready;message_=L"Continuing declared current-fragment order; previous native outcomes remain unknown.";return Record(current_,message_);}
    bool EnterRequestedStage(){if(status_!=StopReason::StageRequested||!requested_)return false;auto target=requested_;if(!Record(target,L"Explicit offline jump: discarded the previous fragment's remaining declarations. This is not a prediction of Papyrus scheduling."))return false;return Begin(target,false);}
    bool Restart(std::uint32_t source){return Begin(source,true);}
};
inline std::wstring EffectsText(const Engine& engine){std::wstring out=L"DECLARED REQUESTS ONLY — not actual game state\r\n";auto& effects=engine.RequestedEffects();for(auto stage:effects.manuallyEnteredStages)out+=L"Manual stage entry: "+std::to_wstring(stage)+L"\r\n";for(auto stage:effects.requestedStages)out+=L"Requested SetStage: "+std::to_wstring(stage)+L"\r\n";for(auto& [index,value]:effects.objectives){out+=L"Objective "+std::to_wstring(index)+L":";if(value.displayed)out+=*value.displayed?L" display=true requested;":L" display=false requested;";if(value.completed)out+=L" complete=true requested;";if(value.failed)out+=L" fail=true requested;";out+=L"\r\n";}for(auto& [name,value]:effects.scenes)out+=L"Scene "+name+(value==SceneRequest::Start?L": Start requested\r\n":L": Stop requested\r\n");for(auto& [name,value]:effects.aliases)out+=L"Alias "+name+(value.clear?L": Clear requested\r\n":L": ForceRefTo("+value.referenceProperty+L") requested; property unresolved\r\n");
    if(effects.quest.completeAllObjectives)out+=L"Quest: CompleteAllObjectives requested\r\n";if(effects.quest.failAllObjectives)out+=L"Quest: FailAllObjectives requested\r\n";if(effects.quest.completeQuest)out+=L"Quest: CompleteQuest requested\r\n";if(effects.quest.stopQuest)out+=L"Quest: Stop requested\r\n";return out;}
} // namespace CKWTQuestWalkthrough
