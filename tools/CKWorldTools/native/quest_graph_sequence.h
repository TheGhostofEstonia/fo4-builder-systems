// Turn an ordered task list into editable quest stages and objective actions.
// Flow links describe native event transitions; they never execute SetStage.
#pragma once
#include "quest_graph_buildout.h"

namespace CKWTQuestSequence {
namespace G=CKWTQuestGraph;
namespace B=CKWTQuestBuildout;
inline constexpr std::size_t MaxTasks=512;
struct Options {
    unsigned stageStart{10},objectiveStart{10},spacing{10};
    bool success{true},failure{};
};

inline B::OutlineResult Build(const G::Document& current,std::wstring_view taskLines,const Options& options={}) {
    B::OutlineResult refused;refused.document=current;
    auto issue=[&](std::wstring message,std::size_t line=0){if(refused.issues.size()<B::MaxIssues)refused.issues.push_back({line,std::move(message)});};
    if(!G::Detail::Structural(current)){issue(L"The current graph is malformed; fix it before adding a task sequence.");return refused;}
    if(taskLines.size()>B::MaxOutlineCharacters){issue(L"The task list exceeds 256 KiB.");return refused;}
    const auto lines=B::Detail::Lines(taskLines);
    if(lines.size()>B::MaxOutlineLines){issue(L"The task list exceeds 4096 lines.");return refused;}
    struct Task {std::wstring_view title;std::size_t line;};
    std::vector<Task> tasks;
    for(std::size_t i=0;i<lines.size();++i){
        const auto title=B::Detail::Trim(lines[i]);if(title.empty())continue;
        if(!G::Detail::Text(title,256))issue(L"Each task title must be a single line of at most 256 characters without control characters.",i+1);
        tasks.push_back({title,i+1});
    }
    if(tasks.empty())issue(L"Enter at least one task title, one per line.");
    if(tasks.size()>MaxTasks)issue(L"A sequence can contain at most 512 tasks.");
    if(!options.spacing||options.spacing>65535)issue(L"Number spacing must be from 1 to 65535.");
    if(options.stageStart>65534)issue(L"The first stage must be from 0 to 65534; stage 65535 is CK's None sentinel.");
    if(options.objectiveStart>65535)issue(L"The first objective must be from 0 to 65535.");
    if(!refused.issues.empty())return refused;
    const auto stageCount=tasks.size()+static_cast<unsigned>(options.success)+static_cast<unsigned>(options.failure);
    const auto stageIndex=[&](std::size_t i){return static_cast<std::uint64_t>(options.stageStart)+i*static_cast<std::uint64_t>(options.spacing);};
    const auto objectiveIndex=[&](std::size_t i){return static_cast<std::uint64_t>(options.objectiveStart)+i*static_cast<std::uint64_t>(options.spacing);};
    if(stageIndex(stageCount-1)>65534)issue(L"The sequence's stage numbers exceed 65534. Lower the first stage or spacing.");
    if(objectiveIndex(tasks.size()-1)>65535)issue(L"The sequence's objective numbers exceed 65535. Lower the first objective or spacing.");
    if(!refused.issues.empty())return refused;
    std::set<unsigned> stages,objectives;
    for(const auto& n:current.nodes){if(n.kind==G::NodeKind::Stage)stages.insert(n.index);if(n.kind==G::NodeKind::Objective)objectives.insert(n.index);}
    for(std::size_t i=0;i<stageCount;++i)if(stages.contains(static_cast<unsigned>(stageIndex(i))))issue(L"Stage "+std::to_wstring(stageIndex(i))+L" already exists. Choose another first stage or spacing.",i<tasks.size()?tasks[i].line:0);
    for(std::size_t i=0;i<tasks.size();++i)if(objectives.contains(static_cast<unsigned>(objectiveIndex(i))))issue(L"Objective "+std::to_wstring(objectiveIndex(i))+L" already exists. Choose another first objective or spacing.",tasks[i].line);
    const auto newNodes=tasks.size()*4-1+(options.success?3:0)+(options.failure?3:0);
    const auto newEdges=tasks.size()*3-2+(options.success?3:0)+(options.failure?2:0);
    if(current.nodes.size()+newNodes>G::MaxNodes||current.edges.size()+newEdges>G::MaxEdges||static_cast<std::uint64_t>(current.nextId)+newNodes>UINT32_MAX)
        issue(L"The sequence exceeds the workspace's node, link or node-ID capacity. Use fewer tasks or a smaller graph.");
    if(!refused.issues.empty())return refused;

    std::wstring outline;
    for(std::size_t i=0;i<tasks.size();++i){
        outline+=L"stage "+std::to_wstring(stageIndex(i))+L" "+std::wstring(tasks[i].title)+L"\n";
        if(i)outline+=L"complete "+std::to_wstring(objectiveIndex(i-1))+L"\n";
        outline+=L"show "+std::to_wstring(objectiveIndex(i))+L" "+std::wstring(tasks[i].title)+L"\n";
    }
    if(options.success)outline+=L"stage "+std::to_wstring(stageIndex(tasks.size()))+L" Quest completed\ncomplete "+std::to_wstring(objectiveIndex(tasks.size()-1))+L"\ncomplete quest\nend\n";
    auto result=B::BuildOutline(current,outline);
    auto refuseBuild=[&](const B::OutlineResult& failed){for(const auto& problem:failed.issues)issue(L"The sequence could not be built: "+problem.message);return refused;};
    if(!result.ok)return refuseBuild(result);
    if(options.failure){
        // Build separately so no normal planning link points into the failure ending.
        const auto failureOutline=L"stage "+std::to_wstring(stageIndex(stageCount-1))+L" Quest failed\nfail all\nstop quest\nend\n";
        auto failure=B::BuildOutline(result.document,failureOutline);
        if(!failure.ok)return refuseBuild(failure);
        result.document=std::move(failure.document);
        result.created.insert(result.created.end(),failure.created.begin(),failure.created.end());
        if(!failure.layoutNote.empty()){if(!result.layoutNote.empty())result.layoutNote+=L"\r\n";result.layoutNote+=failure.layoutNote;}
    }
    return result;
}
} // namespace CKWTQuestSequence
