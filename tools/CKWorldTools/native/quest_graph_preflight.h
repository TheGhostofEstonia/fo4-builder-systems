// Isolated compiler preflight: no native QF files, record writes, game scripts or HWNDs.
#pragma once
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <filesystem>
#include <fstream>
#include <regex>
#include <atomic>
#include <memory>
#include <sstream>
#include <cwctype>
#include "quest_graph.h"

namespace CKWTQuestPreflight {
namespace G=CKWTQuestGraph;
enum class State { Running, Succeeded, Failed, Cancelled, TimedOut };
struct Options {
    std::filesystem::path gameDirectory;
    std::filesystem::path workspaceRoot; // Existing directory; empty uses the user's temp directory.
    DWORD timeoutMs=30000;
    std::size_t maxOutputBytes=262144;
};
struct Diagnostic {
    std::filesystem::path source;
    std::uint32_t line{},column{},node{},wrapperLine{};
    bool fromWrapper{};
    std::wstring message;
};
struct Result {
    State state{State::Running};
    DWORD exitCode{STILL_ACTIVE};
    DWORD processId{};
    std::filesystem::path workspace,source,pex,compiler,log;
    std::wstring output;
    bool outputTruncated{};
    std::vector<Diagnostic> diagnostics;
    std::uint32_t firstFragmentLine{};
};

// Microsoft's argv quoting rules; never invokes a command shell.
inline std::wstring QuoteArgument(std::wstring_view argument) {
    std::wstring out=L"\"";std::size_t slashes{};
    for(wchar_t c:argument){
        if(c==L'\\'){++slashes;continue;}
        if(c==L'\"'){out.append(slashes*2+1,L'\\');out+=c;slashes=0;continue;}
        out.append(slashes,L'\\');slashes=0;out+=c;
    }
    out.append(slashes*2,L'\\');out+=L'\"';return out;
}
inline bool SamePath(const std::filesystem::path& a,const std::filesystem::path& b) {
    const auto x=std::filesystem::absolute(a).lexically_normal().wstring();
    const auto y=std::filesystem::absolute(b).lexically_normal().wstring();
    return CompareStringOrdinal(x.c_str(),-1,y.c_str(),-1,TRUE)==CSTR_EQUAL;
}
inline std::wstring DecodeOutput(std::string_view bytes) {
    if(auto utf8=G::FromUtf8(bytes))return *utf8;
    if(bytes.empty())return {};
    const int size=MultiByteToWideChar(CP_ACP,0,bytes.data(),static_cast<int>(bytes.size()),nullptr,0);
    std::wstring result(static_cast<std::size_t>(size),L'\0');
    if(size)MultiByteToWideChar(CP_ACP,0,bytes.data(),static_cast<int>(bytes.size()),result.data(),size);
    return result;
}
inline std::vector<Diagnostic> ParseDiagnostics(std::wstring_view output,const std::filesystem::path& wrapper,
                                              std::uint32_t firstFragmentLine,const std::vector<G::SourceLine>& sourceMap) {
    std::vector<Diagnostic> result;
    const std::wregex format(LR"(^(.+)\(([0-9]+),([0-9]+)\)\s*:\s*(.*)$)");
    std::wistringstream lines{std::wstring(output)};std::wstring line;
    while(std::getline(lines,line)){
        if(!line.empty()&&line.back()==L'\r')line.pop_back();
        std::wsmatch match;if(!std::regex_match(line,match,format))continue;
        try {
            const auto row=std::stoul(match[2].str()),column=std::stoul(match[3].str());
            if(row>UINT32_MAX||column>UINT32_MAX)continue;
            Diagnostic d;d.source=match[1].str();d.line=static_cast<std::uint32_t>(row);
            d.wrapperLine=d.line;d.column=static_cast<std::uint32_t>(column);d.message=match[4].str();
            // Imported script diagnostics never acquire graph-node provenance.
            // The compiler normally prints full source paths; a unique generated
            // basename is accepted only when it has no directory components.
            d.fromWrapper=(d.source.is_absolute()&&SamePath(d.source,wrapper))||
                (!d.source.has_parent_path()&&d.source.filename()==wrapper.filename());
            if(d.fromWrapper&&d.wrapperLine>=firstFragmentLine){
                d.line=d.wrapperLine-firstFragmentLine+1;
                auto found=std::find_if(sourceMap.begin(),sourceMap.end(),[&](const auto& v){return v.line==d.line;});
                if(found!=sourceMap.end())d.node=found->node;
            }
            result.push_back(std::move(d));
        }catch(const std::exception&){ /* A malformed native output row is left in the raw log. */ }
    }
    return result;
}

namespace Detail {
inline void Close(HANDLE& handle){if(handle&&handle!=INVALID_HANDLE_VALUE)CloseHandle(handle);handle=nullptr;}
struct Handle {
    HANDLE value{};
    ~Handle(){Close(value);}
    Handle()=default;Handle(const Handle&)=delete;Handle& operator=(const Handle&)=delete;
};
struct Attributes {
    std::vector<unsigned char> storage;
    LPPROC_THREAD_ATTRIBUTE_LIST value{};
    ~Attributes(){if(value)DeleteProcThreadAttributeList(value);}
};
inline bool Under(std::filesystem::path path,std::filesystem::path root){
    auto p=std::filesystem::weakly_canonical(path).wstring(),r=std::filesystem::weakly_canonical(root).wstring();
    for(auto& c:p)c=static_cast<wchar_t>(towlower(c));for(auto& c:r)c=static_cast<wchar_t>(towlower(c));
    if(p==r)return true;if(!r.empty()&&r.back()!=L'\\')r+=L'\\';return p.starts_with(r);
}
inline std::filesystem::path Workspace(const Options& options){
    auto root=options.workspaceRoot;
    if(root.empty()){
        std::vector<wchar_t> buffer(32768);const DWORD n=GetTempPathW(static_cast<DWORD>(buffer.size()),buffer.data());
        if(!n||n>=buffer.size())throw std::runtime_error("Cannot resolve the temporary directory");root=buffer.data();
    }
    root=std::filesystem::weakly_canonical(root);
    if(!std::filesystem::is_directory(root)||Under(root,options.gameDirectory))
        throw std::runtime_error("Preflight workspace must be an existing directory outside the game installation");
    static std::atomic<unsigned long> serial{};
    for(unsigned attempt=0;attempt<32;++attempt){
        auto path=root/(L"CKWTPreflight_"+std::to_wstring(GetCurrentProcessId())+L"_"+std::to_wstring(GetTickCount64())+L"_"+std::to_wstring(++serial));
        if(CreateDirectoryW(path.c_str(),nullptr))return path;
        if(GetLastError()!=ERROR_ALREADY_EXISTS)break;
    }
    throw std::runtime_error("Cannot create a unique preflight workspace");
}
inline bool PropertyValid(const G::RequiredProperty& p){
    if(p.type!=L"Scene"&&p.type!=L"ReferenceAlias"&&p.type!=L"ObjectReference")return false;
    if(G::Detail::Identifier(p.name))return true;
    return p.nativeAlias&&p.type==L"ReferenceAlias"&&p.name.starts_with(L"Alias_")&&
           CKWTQuest::ValidQuestId(std::wstring_view(p.name).substr(6));
}
inline void Write(const std::filesystem::path& path,std::string_view bytes){
    std::ofstream file(path,std::ios::binary|std::ios::trunc);if(!file)throw std::runtime_error("Cannot create preflight source or log");
    file.write(bytes.data(),static_cast<std::streamsize>(bytes.size()));if(!file)throw std::runtime_error("Cannot write complete preflight source or log");
}
}

class Job {
public:
    Job(const Job&)=delete;Job& operator=(const Job&)=delete;
    ~Job() noexcept {
        try {if(result_.state==State::Running)Cancel();}catch(...){Stop(ERROR_CANCELLED);}
        Detail::Close(process_);Detail::Close(job_);Detail::Close(pipe_);
    }
    static std::unique_ptr<Job> Start(const G::FragmentResult& fragment,const Options& options,std::wstring& error){
        error.clear();try {
            auto value=std::unique_ptr<Job>(new Job);
            value->Begin(fragment,options);
            return value;
        }catch(const std::exception& e){error=DecodeOutput(e.what());return {};}
    }
    const Result& Poll(){
        if(result_.state!=State::Running)return result_;
        Drain();
        const DWORD wait=WaitForSingleObject(process_,0);
        if(wait==WAIT_OBJECT_0){
            GetExitCodeProcess(process_,&result_.exitCode);
            // No child is allowed to remain after its compiler parent exits.
            if(job_)TerminateJobObject(job_,0);Drain();
            bool pex=false;std::ifstream file(result_.pex,std::ios::binary);unsigned char magic[4]{};
            if(file.read(reinterpret_cast<char*>(magic),4))pex=magic[0]==0xde&&magic[1]==0xc0&&magic[2]==0x57&&magic[3]==0xfa;
            Finish(result_.exitCode==0&&pex?State::Succeeded:State::Failed);
        }else if(wait==WAIT_FAILED){Stop(ERROR_CANCELLED);Finish(State::Failed);}
        else if(GetTickCount64()-started_>=timeoutMs_){Stop(ERROR_TIMEOUT);Drain();Finish(State::TimedOut);}
        return result_;
    }
    void Cancel(){if(result_.state!=State::Running)return;Stop(ERROR_CANCELLED);Drain();Finish(State::Cancelled);}
    const Result& GetResult()const{return result_;}
private:
    Job()=default;
    Result result_;
    HANDLE process_{},job_{},pipe_{};
    ULONGLONG started_{};DWORD timeoutMs_{};std::size_t outputLimit_{};
    std::string bytes_;std::vector<G::SourceLine> map_;
    void Stop(DWORD code) noexcept {
        if(job_)TerminateJobObject(job_,code);else if(process_)TerminateProcess(process_,code);
        if(process_)WaitForSingleObject(process_,1000);
    }
    void Begin(const G::FragmentResult& fragment,const Options& options){
        if(!fragment.ok||fragment.code.empty()||fragment.code.size()>65536||G::HasErrors(fragment.diagnostics))
            throw std::runtime_error("Only a valid generated fragment can be preflighted");
        if(options.timeoutMs<1||options.timeoutMs>120000||options.maxOutputBytes<1024||options.maxOutputBytes>1024*1024)
            throw std::runtime_error("Preflight timeout or output limit is outside supported bounds");
        const auto game=std::filesystem::weakly_canonical(options.gameDirectory);
        result_.compiler=game/L"Papyrus Compiler/PapyrusCompiler.exe";
        const auto base=game/L"Data/Scripts/Source/Base",flags=base/L"Institute_Papyrus_Flags.flg";
        if(!std::filesystem::is_regular_file(result_.compiler)||!std::filesystem::is_regular_file(flags)||!std::filesystem::is_directory(base))
            throw std::runtime_error("The installed Bethesda compiler, flags or Base scripts are unavailable");
        result_.workspace=Detail::Workspace(options);
        const auto name=result_.workspace.filename().wstring();
        result_.source=result_.workspace/(name+L".psc");
        const auto output=result_.workspace/L"compiled";std::filesystem::create_directory(output);
        result_.pex=output/(name+L".pex");result_.log=result_.workspace/L"compiler.log";
        std::wstring wrapper=L"Scriptname "+name+L" extends Quest\r\n; Temporary compiler preflight only; never a native QF script.\r\n";
        std::set<std::wstring> names;
        for(const auto& property:fragment.properties){
            if(!Detail::PropertyValid(property))throw std::runtime_error("Invalid generated property declaration");
            auto lower=property.name;for(auto& c:lower)c=static_cast<wchar_t>(towlower(c));
            if(!names.insert(lower).second)throw std::runtime_error("Duplicate case-insensitive generated property name");
            wrapper+=property.type+L" Property "+property.name+L" Auto\r\n";
        }
        // A synthetic helper must not shadow a valid author-supplied property.
        std::wstring helper=L"CKWT_Check";unsigned helperSerial{};
        while(names.contains([&]{auto s=helper;for(auto& c:s)c=static_cast<wchar_t>(towlower(c));return s;}()))
            helper=L"CKWT_Check_"+std::to_wstring(++helperSerial);
        wrapper+=L"Function "+helper+L"()\r\n";
        result_.firstFragmentLine=1+static_cast<std::uint32_t>(std::count(wrapper.begin(),wrapper.end(),L'\n'));
        wrapper+=fragment.code;
        if(!wrapper.ends_with(L'\n'))wrapper+=L"\r\n";
        wrapper+=L"EndFunction\r\n";
        Detail::Write(result_.source,G::ToUtf8(wrapper));
        std::string manifest="type\tname\tnative_alias\tnodes\n";
        for(const auto& property:fragment.properties){manifest+=G::ToUtf8(property.type)+"\t"+G::ToUtf8(property.name)+"\t"+(property.nativeAlias?"true":"false")+"\t";for(auto id:property.nodes)manifest+=std::to_string(id)+",";manifest+='\n';}
        Detail::Write(result_.workspace/L"properties.tsv",manifest);
        std::string sourceMap="fragment_line\tgraph_node\n";for(const auto& line:fragment.sourceMap)sourceMap+=std::to_string(line.line)+"\t"+std::to_string(line.node)+"\n";
        Detail::Write(result_.workspace/L"source-map.tsv",sourceMap);map_=fragment.sourceMap;
        timeoutMs_=options.timeoutMs;outputLimit_=options.maxOutputBytes;
        SECURITY_ATTRIBUTES security{sizeof(security),nullptr,TRUE};Detail::Handle writer,input;
        if(!CreatePipe(&pipe_,&writer.value,&security,4096))throw std::runtime_error("Cannot create compiler output pipe");
        if(!SetHandleInformation(pipe_,HANDLE_FLAG_INHERIT,0))throw std::runtime_error("Cannot isolate compiler pipe handles");
        input.value=CreateFileW(L"NUL",GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE,&security,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
        if(input.value==INVALID_HANDLE_VALUE)throw std::runtime_error("Cannot open isolated compiler input");
        SIZE_T attributeBytes{};InitializeProcThreadAttributeList(nullptr,1,0,&attributeBytes);
        Detail::Attributes attributes;attributes.storage.resize(attributeBytes);STARTUPINFOEXW startup{};
        startup.StartupInfo.cb=sizeof(startup);startup.StartupInfo.dwFlags=STARTF_USESTDHANDLES|STARTF_USESHOWWINDOW;
        startup.StartupInfo.wShowWindow=SW_HIDE;startup.StartupInfo.hStdInput=input.value;startup.StartupInfo.hStdOutput=writer.value;startup.StartupInfo.hStdError=writer.value;
        startup.lpAttributeList=reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(attributes.storage.data());
        if(!InitializeProcThreadAttributeList(startup.lpAttributeList,1,0,&attributeBytes))throw std::runtime_error("Cannot initialize compiler handle isolation");
        attributes.value=startup.lpAttributeList;
        HANDLE inherited[]{writer.value,input.value};PROCESS_INFORMATION process{};
        std::wstring command=QuoteArgument(result_.compiler.wstring())+L" "+QuoteArgument(result_.source.wstring())+L" "+
            QuoteArgument(L"-f="+flags.wstring())+L" "+QuoteArgument(L"-i="+base.wstring())+L" "+QuoteArgument(L"-o="+output.wstring());
        const bool configured=UpdateProcThreadAttribute(startup.lpAttributeList,0,PROC_THREAD_ATTRIBUTE_HANDLE_LIST,inherited,sizeof(inherited),nullptr,nullptr)!=FALSE;
        const bool created=configured&&CreateProcessW(result_.compiler.c_str(),command.data(),nullptr,nullptr,TRUE,
            CREATE_NO_WINDOW|CREATE_SUSPENDED|EXTENDED_STARTUPINFO_PRESENT,nullptr,base.c_str(),&startup.StartupInfo,&process);
        if(!created)throw std::runtime_error("Cannot start the installed compiler with isolated standard handles");
        process_=process.hProcess;result_.processId=process.dwProcessId;Detail::Handle thread;thread.value=process.hThread;
        job_=CreateJobObjectW(nullptr,nullptr);JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
        limits.BasicLimitInformation.LimitFlags=JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if(!job_||!SetInformationJobObject(job_,JobObjectExtendedLimitInformation,&limits,sizeof(limits))||!AssignProcessToJobObject(job_,process_)){
            TerminateProcess(process_,ERROR_CANCELLED);WaitForSingleObject(process_,1000);throw std::runtime_error("Cannot establish compiler child-process cleanup");
        }
        started_=GetTickCount64();
        if(ResumeThread(thread.value)==static_cast<DWORD>(-1))throw std::runtime_error("Cannot resume the isolated compiler");
    }
    void Drain(){
        if(!pipe_)return;
        for(unsigned pass=0;pass<16;++pass){
            DWORD available{};if(!PeekNamedPipe(pipe_,nullptr,0,nullptr,&available,nullptr)||!available)break;
            char buffer[8192];DWORD count{};if(!ReadFile(pipe_,buffer,(std::min)(available,static_cast<DWORD>(sizeof(buffer))),&count,nullptr)||!count)break;
            const auto take=(std::min)(static_cast<std::size_t>(count),outputLimit_-bytes_.size());
            bytes_.append(buffer,take);if(take<count)result_.outputTruncated=true;
        }
    }
    void Finish(State state){
        result_.state=state;
        if(process_){DWORD code{};if(GetExitCodeProcess(process_,&code))result_.exitCode=code;}
        // Release native resources before decoding/parsing, which may allocate.
        Detail::Close(process_);Detail::Close(job_);Detail::Close(pipe_);
        result_.output=DecodeOutput(bytes_);
        result_.diagnostics=ParseDiagnostics(result_.output,result_.source,result_.firstFragmentLine,map_);
        try {if(!result_.log.empty())Detail::Write(result_.log,bytes_);}catch(const std::exception&){result_.output+=L"\r\nThe retained compiler log could not be written.";}
    }
};
} // namespace CKWTQuestPreflight
