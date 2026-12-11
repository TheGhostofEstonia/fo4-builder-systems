// Installed Bethesda compiler proof for the quest-speed authoring features.
// Every generated wrapper and PEX stays in an isolated preflight workspace.
#include "quest_graph_sequence.h"
#include "quest_graph_blocks.h"
#include "quest_graph_preflight.h"
#include <cstdio>
#include <iostream>
#include <stdexcept>
namespace G=CKWTQuestGraph;namespace B=CKWTQuestBuildout;namespace P=CKWTQuestPreflight;
namespace fs=std::filesystem;
namespace {
inline constexpr wchar_t ComplexOutline[]=
    L"alias Guide Route guide\n"
    L"stage 10 Meet the guide\n"
    L"  force Guide GuideRef\n"
    L"  start scene IntroScene Guide introduction\n"
    L"  if GetStageDone(1)\n"
    L"    show 10 Follow the guide\n"
    L"  elseif Alias_Guide.GetReference() != None\n"
    L"    hide 10\n"
    L"  else\n"
    L"    fail 10\n"
    L"  endif\n"
    L"stage 20 Reach the destination\n"
    L"  complete 10\n"
    L"  stop scene IntroScene\n"
    L"  clear Guide\n"
    L"  complete quest\n"
    L"  end\n";
void Require(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
void CompileStages(const char* fixture,const G::Document& document,const P::Options& options,std::ofstream& report,unsigned& compiled){
    Require(!G::HasErrors(G::Validate(document)),"Compiler fixture graph is invalid");
    for(const auto& stage:document.nodes){
        if(stage.kind!=G::NodeKind::Stage)continue;
        const auto fragment=G::CompileFragment(document,stage.id);
        Require(fragment.ok,"Compiler fixture stage has no valid generated fragment");
        if(std::string_view(fixture)=="prefixed_block"){
            Require(fragment.code.find(L"Chapter2_")!=std::wstring::npos,"Prefixed fragment omitted its renamed binding");
            Require(fragment.code.find(L"Alias_Guide.")==std::wstring::npos,"Prefixed alias source was not renamed");
        }
        std::wstring error;auto job=P::Job::Start(fragment,options,error);
        if(!job){std::wcerr<<error<<L'\n';throw std::runtime_error("Bethesda preflight could not start");}
        while(job->Poll().state==P::State::Running)Sleep(5);
        const auto& result=job->GetResult();
        report<<fixture<<'\t'<<stage.index<<'\t'<<static_cast<int>(result.state)<<'\t'<<result.exitCode<<'\t'<<G::ToUtf8(result.workspace.wstring())<<'\t'<<G::ToUtf8(result.log.wstring())<<'\n';report.flush();
        std::cout<<fixture<<" stage "<<stage.index<<": "<<(result.state==P::State::Succeeded?"PASS":"FAIL")<<'\n';
        if(result.state!=P::State::Succeeded)std::wcerr<<result.output<<L'\n';
        Require(result.state==P::State::Succeeded&&result.exitCode==0&&fs::is_regular_file(result.pex),"Bethesda rejected generated Papyrus");
        Require(fs::is_regular_file(result.source)&&fs::is_regular_file(result.log),"Compiler evidence was not retained");
        ++compiled;
    }
}
}
int wmain(int argc,wchar_t** argv){
    try{
        Require(argc==3,"Provide game directory and an existing evidence directory outside the game installation");
        P::Options options;options.gameDirectory=argv[1];options.workspaceRoot=argv[2];
        Require(fs::is_directory(options.workspaceRoot),"Evidence directory is unavailable");
        std::ofstream report(options.workspaceRoot/L"quest-speed-compiler-runs.tsv",std::ios::binary|std::ios::trunc);
        Require(static_cast<bool>(report),"Cannot write compiler proof report");
        report<<"fixture\tstage\tstate\texit_code\tworkspace\tcompiler_log\n";
        auto empty=G::EmptyTemplate(L"QS_CompilerProof");
        CKWTQuestSequence::Options sequenceOptions;sequenceOptions.failure=true;
        auto sequence=CKWTQuestSequence::Build(empty,L"Meet the informant\nRecover the holotape\nReturn to the informant",sequenceOptions);
        Require(sequence.ok,"Sequence compiler fixture failed to build");
        auto branch=B::BuildOutline(empty,ComplexOutline);Require(branch.ok,"Elseif compiler fixture failed to build");
        CKWTQuestBlocks::Options blockOptions;blockOptions.firstStage=100;blockOptions.firstObjective=200;blockOptions.prefix=L"Chapter2_";
        auto block=CKWTQuestBlocks::Instantiate(empty,G::Encode(branch.document),blockOptions);Require(block.ok,"Prefixed block compiler fixture failed to build");
        unsigned compiled{};
        CompileStages("sequence",sequence.document,options,report,compiled);
        CompileStages("outline_elseif",branch.document,options,report,compiled);
        CompileStages("prefixed_block",block.document,options,report,compiled);
        std::cout<<compiled<<" generated stage fragments passed the installed Bethesda Papyrus compiler.\n";
        Require(compiled==9,"Compiler proof skipped an expected fixture stage");return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
