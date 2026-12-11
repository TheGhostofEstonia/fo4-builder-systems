#include "quest_graph_preflight.h"
#include <shellapi.h>
#include <cstdio>
#include <cstdlib>
#pragma comment(lib,"shell32.lib")
namespace G=CKWTQuestGraph;
namespace P=CKWTQuestPreflight;
namespace fs=std::filesystem;
namespace {
int checks{};
void Check(bool value,int line){++checks;if(!value){std::fprintf(stderr,"Preflight failure at line %d\n",line);std::exit(1);}}
#define CHECK(...) Check((__VA_ARGS__),__LINE__)
struct Fixture {G::Document doc;std::uint32_t first{},force{},stop{},clear{};};
Fixture Dependencies(){
    Fixture f{G::EmptyTemplate(L"QG_Preflight")};
    const auto scene=G::AddNode(f.doc,G::NodeKind::Scene).id;f.doc.Find(scene)->binding=L"MetroArrival";
    const auto alias=G::AddNode(f.doc,G::NodeKind::Alias).id;f.doc.Find(alias)->binding=L"Conductor";
    f.first=G::AddNode(f.doc,G::NodeKind::Action).id;f.doc.Find(f.first)->action=G::ActionKind::StartScene;f.doc.Find(f.first)->target=scene;
    f.force=G::AddNode(f.doc,G::NodeKind::Action).id;f.doc.Find(f.force)->action=G::ActionKind::ForceAliasTo;f.doc.Find(f.force)->target=alias;f.doc.Find(f.force)->binding=L"ConductorRef";
    f.stop=G::AddNode(f.doc,G::NodeKind::Action).id;f.doc.Find(f.stop)->action=G::ActionKind::StopScene;f.doc.Find(f.stop)->target=scene;
    f.clear=G::AddNode(f.doc,G::NodeKind::Action).id;f.doc.Find(f.clear)->action=G::ActionKind::ClearAlias;f.doc.Find(f.clear)->target=alias;
    CHECK(G::AddEdge(f.doc,f.first,f.force));CHECK(G::AddEdge(f.doc,f.force,f.stop));CHECK(G::AddEdge(f.doc,f.stop,f.clear));return f;
}
G::FragmentResult Custom(std::wstring text,std::uint32_t* node=nullptr){
    auto d=G::EmptyTemplate(L"QG_PreflightCustom");auto id=G::AddNode(d,G::NodeKind::Action).id;
    d.Find(id)->action=G::ActionKind::CustomFragment;d.Find(id)->text=std::move(text);if(node)*node=id;
    return G::CompileFragment(d,id);
}
void Offline(){
    for(const auto& value:std::vector<std::wstring>{L"",L"simple",L"space directory",L"C:\\trailing\\",L"before\\\"after",L"a\\\\\"b",L"\u00f5\\\"\u65e5"}){
        const auto command=L"program "+P::QuoteArgument(value);int count{};auto argv=CommandLineToArgvW(command.c_str(),&count);
        CHECK(argv&&count==2);CHECK(argv[1]==value);LocalFree(argv);
    }
    auto f=Dependencies();const auto code=G::CompileFragment(f.doc,f.first);CHECK(code.ok);CHECK(code.properties.size()==3);
    CHECK(code.properties[0].type==L"Scene"&&code.properties[0].name==L"MetroArrival");
    CHECK(code.properties[0].nodes==std::vector<std::uint32_t>({f.first,f.stop}));
    CHECK(code.properties[1].nativeAlias&&code.properties[1].name==L"Alias_Conductor");
    CHECK(code.properties[1].nodes==std::vector<std::uint32_t>({f.force,f.clear}));
    CHECK(code.properties[2].type==L"ObjectReference"&&code.properties[2].nodes==std::vector<std::uint32_t>({f.force}));
    CHECK(code.manualDependencyNodes.empty());
    CHECK(code.sourceMap.size()==8);CHECK(code.sourceMap.back().line==8&&code.sourceMap.back().node==f.clear);
    CHECK(code.code==L"; Quest-context fragment for QG_Preflight. Review and compile in CK.\r\n; Requires ObjectReference Property ConductorRef Auto\r\n; Requires ReferenceAlias Property Alias_Conductor Auto ; CK-generated quest alias\r\n; Requires Scene Property MetroArrival Auto\r\nMetroArrival.Start()\r\nAlias_Conductor.ForceRefTo(ConductorRef)\r\nMetroArrival.Stop()\r\nAlias_Conductor.Clear()\r\n");
    f.doc.Find(f.force)->binding=L"mEtRoArRiVaL";auto conflict=G::CompileFragment(f.doc,f.first);CHECK(!conflict.ok&&G::HasErrors(conflict.diagnostics));
    CHECK(std::any_of(conflict.diagnostics.begin(),conflict.diagnostics.end(),[&](const auto& d){return d.node==f.force&&d.message.find(L"case-insensitively")!=std::wstring::npos;}));
    CHECK(std::any_of(conflict.diagnostics.begin(),conflict.diagnostics.end(),[&](const auto& d){return d.node==f.first&&d.severity==G::Severity::Error;}));
    std::uint32_t rawId{};auto raw=Custom(L"Debug.Trace(\"one\")\nDebug.Trace(\"two\")\r\nDebug.Trace(\"three\")",&rawId);
    CHECK(raw.ok&&raw.properties.empty()&&raw.manualDependencyNodes==std::vector<std::uint32_t>{rawId});
    CHECK(raw.sourceMap.size()==4);for(std::size_t n=0;n<raw.sourceMap.size();++n){CHECK(raw.sourceMap[n].line==n+1);CHECK(raw.sourceMap[n].node==rawId);}
    const fs::path source=L"C:\\temp\\CKWTPreflight_123.psc";
    auto errors=P::ParseDiagnostics(L"C:\\TEMP\\CKWTPreflight_123.psc(12,3): invalid function\r\nD:\\Game\\Data\\Scripts\\Source\\Base\\Quest.psc(12,3): imported dependency\r\nQuest.psc(12,4): imported basename\r\nCKWTPreflight_123.psc(13,0): second error\r\nC:\\other\\CKWTPreflight_123.psc(12,3): different file\r\nnot a structured diagnostic\r\n",source,10,{{3,17},{4,18}});
    CHECK(errors.size()==5);CHECK(errors[0].fromWrapper&&errors[0].line==3&&errors[0].wrapperLine==12&&errors[0].node==17);
    CHECK(!errors[1].fromWrapper&&errors[1].node==0&&errors[1].line==12);CHECK(!errors[2].fromWrapper&&errors[2].node==0);
    CHECK(errors[3].fromWrapper&&errors[3].node==18);CHECK(!errors[4].fromWrapper&&errors[4].node==0);
    CHECK(P::ParseDiagnostics(L"x(999999999999999999999,2): bad\r\nx(0,0): zero",source,10,{}).size()==1);
    CHECK(P::Detail::PropertyValid({L"ReferenceAlias",L"Alias_"+std::wstring(99,L'a'),{1},true}));
    CHECK(!P::Detail::PropertyValid({L"ObjectReference",L"bad property",{1},false}));
    CHECK(!P::Detail::PropertyValid({L"InjectedType",L"Good",{1},false}));
    std::wstring error;P::Options options;auto job=P::Job::Start({},options,error);CHECK(!job&&!error.empty());
}
P::Result Wait(P::Job& job){
    const auto until=GetTickCount64()+125000;
    while(job.Poll().state==P::State::Running&&GetTickCount64()<until)Sleep(5);
    CHECK(job.GetResult().state!=P::State::Running);return job.GetResult();
}
bool Gone(DWORD pid){auto process=OpenProcess(SYNCHRONIZE,FALSE,pid);if(!process)return GetLastError()==ERROR_INVALID_PARAMETER;const bool done=WaitForSingleObject(process,0)==WAIT_OBJECT_0;CloseHandle(process);return done;}
void Installed(const fs::path& game,const fs::path& root){
    CHECK(fs::is_directory(root));P::Options options;options.gameDirectory=game;options.workspaceRoot=root;
    std::ofstream runs(root/L"preflight-runs.tsv",std::ios::binary|std::ios::trunc);CHECK(static_cast<bool>(runs));
    runs<<"case\tstate\texit_code\tworkspace\tprocess_id\toutput_truncated\tmapped_nodes\n";
    const auto record=[&](const char* name,const P::Result& r){
        runs<<name<<'\t'<<static_cast<int>(r.state)<<'\t'<<r.exitCode<<'\t'<<G::ToUtf8(r.workspace.wstring())<<'\t'<<r.processId<<'\t'<<r.outputTruncated<<'\t';
        for(const auto& d:r.diagnostics)if(d.node)runs<<d.node<<',';runs<<'\n';runs.flush();
        CHECK(fs::is_regular_file(r.source)&&fs::is_regular_file(r.log));CHECK(Gone(r.processId));
    };
    std::wstring error;auto f=Dependencies();auto fragment=G::CompileFragment(f.doc,f.first);
    auto job=P::Job::Start(fragment,options,error);if(!job)std::fwprintf(stderr,L"Start: %s\n",error.c_str());CHECK(job!=nullptr);
    auto valid=Wait(*job);record("typed_properties",valid);if(valid.state!=P::State::Succeeded)std::fwprintf(stderr,L"%s\n",valid.output.c_str());
    CHECK(valid.state==P::State::Succeeded&&valid.exitCode==0&&fs::is_regular_file(valid.pex));
    auto helperCollision=Dependencies();helperCollision.doc.Find(helperCollision.doc.Find(helperCollision.first)->target)->binding=L"CKWT_Check";
    job=P::Job::Start(G::CompileFragment(helperCollision.doc,helperCollision.first),options,error);CHECK(job!=nullptr);auto collisionResult=Wait(*job);record("helper_property_collision",collisionResult);CHECK(collisionResult.state==P::State::Succeeded);
    std::uint32_t badId{};auto invalid=Custom(L"Debug.Trace(\"before\")\r\nCKWT_NoSuchFunction_20261117()",&badId);
    job=P::Job::Start(invalid,options,error);CHECK(job!=nullptr);auto bad=Wait(*job);record("node_mapped_invalid",bad);
    CHECK(bad.state==P::State::Failed&&!fs::exists(bad.pex));
    CHECK(std::any_of(bad.diagnostics.begin(),bad.diagnostics.end(),[&](const auto& d){return d.fromWrapper&&d.node==badId&&d.line==3;}));
    auto unknown=Custom(L"CKWT_UnspecifiedProperty.Start()");CHECK(unknown.properties.empty());
    job=P::Job::Start(unknown,options,error);CHECK(job!=nullptr);auto unknownResult=Wait(*job);record("unknown_not_guessed",unknownResult);CHECK(unknownResult.state==P::State::Failed);
    std::wstring noisy;for(int n=0;n<250;++n)noisy+=L"CKWT_NoSuchFunction_"+std::to_wstring(n)+L"()\r\n";
    options.maxOutputBytes=1024;job=P::Job::Start(Custom(noisy),options,error);CHECK(job!=nullptr);auto bounded=Wait(*job);record("bounded_output",bounded);CHECK(bounded.state==P::State::Failed&&bounded.outputTruncated&&fs::file_size(bounded.log)<=1024);
    options.maxOutputBytes=262144;job=P::Job::Start(fragment,options,error);CHECK(job!=nullptr);job->Cancel();auto cancelled=job->GetResult();record("cancelled",cancelled);CHECK(cancelled.state==P::State::Cancelled);
    options.timeoutMs=1;job=P::Job::Start(fragment,options,error);CHECK(job!=nullptr);Sleep(2);auto timeout=Wait(*job);record("timeout",timeout);CHECK(timeout.state==P::State::TimedOut);
    options.timeoutMs=30000;job=P::Job::Start(fragment,options,error);CHECK(job!=nullptr);auto cleanupPid=job->GetResult().processId;job.reset();CHECK(Gone(cleanupPid));
    options.workspaceRoot=game/L"Data";CHECK(!P::Job::Start(fragment,options,error)&&error.find(L"outside")!=std::wstring::npos);
}
}
int wmain(int argc,wchar_t** argv){
    Offline();if(argc==4&&std::wstring_view(argv[1])==L"--compiler")Installed(argv[2],argv[3]);else CHECK(argc==1);
    std::printf("Quest graph preflight: %d checks passed%s\n",checks,argc==1?" (offline)":" (installed Bethesda compiler)");
}
