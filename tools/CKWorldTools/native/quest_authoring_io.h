// Bounded offline interchange for assistants and the native authoring tools.
#pragma once
#include "quest_graph_sequence.h"
#include "quest_graph_blocks.h"
#include <filesystem>
#include <fstream>
#include <chrono>

namespace CKWTQuestAuthoring {
namespace G=CKWTQuestGraph;
namespace fs=std::filesystem;
inline std::string Read(const fs::path& path,std::size_t maximum=G::MaxPayloadBytes){
    std::ifstream file(path,std::ios::binary|std::ios::ate);if(!file)throw std::runtime_error("Cannot open input file");
    auto size=file.tellg();if(size<0||size>static_cast<std::streamoff>(maximum))throw std::runtime_error("Input exceeds size limit");
    std::string bytes(static_cast<std::size_t>(size),'\0');file.seekg(0);file.read(bytes.data(),static_cast<std::streamsize>(bytes.size()));
    if(!file&&!bytes.empty())throw std::runtime_error("Cannot read input file");return bytes;
}
inline std::wstring ReadText(const fs::path& path,std::size_t maximum=256*1024){
    auto bytes=Read(path,maximum*4+3);std::string_view view=bytes;if(view.starts_with("\xEF\xBB\xBF"))view.remove_prefix(3);
    auto text=G::FromUtf8(view);if(!text||text->size()>maximum||text->find(L'\0')!=std::wstring::npos)throw std::runtime_error("Expected bounded UTF-8 text without NUL characters");return *text;
}
inline G::Document ReadGraph(const fs::path& path){std::wstring error;auto graph=G::Decode(Read(path),&error);if(!graph)throw std::runtime_error(G::ToUtf8(error));return *graph;}
inline std::string Json(std::wstring_view text){
    std::string result="\"";for(unsigned char c:G::ToUtf8(text)){
        if(c=='"'||c=='\\'){result+='\\';result+=static_cast<char>(c);}
        else if(c<32){constexpr char hex[]="0123456789abcdef";result+="\\u00";result+=hex[c>>4];result+=hex[c&15];}
        else result+=static_cast<char>(c);
    }return result+'"';
}
struct Report {std::vector<G::Diagnostic> diagnostics;std::map<std::uint32_t,G::FragmentResult> fragments;bool valid{};};
inline Report Analyze(const G::Document& d){
    Report r;r.diagnostics=G::Validate(d);if(G::HasErrors(r.diagnostics))return r;
    std::size_t generated=0;
    std::map<std::wstring,std::wstring> propertyTypes;
    for(const auto& n:d.nodes)if(n.kind==G::NodeKind::Stage){
        auto f=G::Detail::EmitFragment(d,n.id,{});
        generated+=f.code.size();if(generated>8*1024*1024){r.diagnostics.push_back({G::Severity::Error,n.id,L"Combined generated source exceeds 8 Mi characters. Export smaller quest sections."});r.fragments.clear();return r;}
        if(!f.ok){r.diagnostics.insert(r.diagnostics.end(),f.diagnostics.begin(),f.diagnostics.end());continue;}
        for(const auto& p:f.properties){auto key=CKWTQuestEditing::Detail::Lower(p.name);auto [it,inserted]=propertyTypes.emplace(key,p.type);
            if(!inserted&&it->second!=p.type)r.diagnostics.push_back({G::Severity::Error,n.id,L"Quest-wide property type conflict for "+p.name+L": "+it->second+L" / "+p.type});}
        r.fragments.emplace(n.id,std::move(f));
    }
    r.valid=!G::HasErrors(r.diagnostics);return r;
}
inline std::string ReportJson(const G::Document& d,const Report& r){
    std::string out="{\"schema\":1,\"quest\":"+Json(d.questEditorId)+",\"valid\":"+(r.valid?"true":"false")+",\"native_records_created\":false,\"compiler_run\":false,\"nodes\":[";
    bool comma=false;for(const auto& n:d.nodes){if(comma)out+=',';comma=true;
        out+="{\"id\":"+std::to_string(n.id)+",\"kind\":"+Json(G::Name(n.kind))+",\"index\":"+std::to_string(n.index)+",\"title\":"+Json(n.title)+",\"text\":"+Json(n.text)+",\"binding\":"+Json(n.binding)+",\"action\":"+Json(G::Name(n.action))+",\"target\":"+std::to_string(n.target)+",\"entry\":"+(n.entry?"true":"false")+",\"terminal\":"+(n.terminal?"true":"false")+"}";}
    out+="],\"edges\":[";comma=false;for(const auto& e:d.edges){if(comma)out+=',';comma=true;out+="{\"from\":"+std::to_string(e.from)+",\"to\":"+std::to_string(e.to)+",\"kind\":"+Json(G::Name(e.kind))+",\"label\":"+Json(e.label)+"}";}
    out+="],\"diagnostics\":[";comma=false;for(const auto& i:r.diagnostics){if(comma)out+=',';comma=true;out+="{\"severity\":"+Json(i.severity==G::Severity::Error?L"error":L"warning")+",\"node\":"+std::to_string(i.node)+",\"message\":"+Json(i.message)+"}";}
    out+="],\"fragments\":[";comma=false;if(r.valid)for(const auto& [id,f]:r.fragments){if(comma)out+=',';comma=true;
        out+="{\"node\":"+std::to_string(id)+",\"stage\":"+std::to_string(d.Find(id)->index)+",\"code\":"+Json(f.code)+",\"properties\":[";
        bool inner=false;for(const auto& p:f.properties){if(inner)out+=',';inner=true;out+="{\"name\":"+Json(p.name)+",\"type\":"+Json(p.type)+",\"native_alias\":"+(p.nativeAlias?"true":"false")+"}";}
        out+="],\"source_map\":[";inner=false;for(const auto& m:f.sourceMap){if(inner)out+=',';inner=true;out+="{\"line\":"+std::to_string(m.line)+",\"node\":"+std::to_string(m.node)+"}";}
        out+="],\"manual_dependency_nodes\":[";inner=false;for(auto node:f.manualDependencyNodes){if(inner)out+=',';inner=true;out+=std::to_string(node);}out+="]}";
    }return out+"]}\n";
}
inline void Write(const fs::path& path,std::string_view bytes){
    std::ofstream file(path,std::ios::binary|std::ios::trunc);file.write(bytes.data(),static_cast<std::streamsize>(bytes.size()));file.close();if(!file)throw std::runtime_error("Cannot write output file");
}
// Every output is a new revision directory. Publish it only after all files have
// been written successfully. No input, existing directory or native record is replaced.
inline void Bundle(const fs::path& destination,const G::Document& d,std::wstring_view review={},std::wstring_view input={}){
    const auto path=fs::absolute(destination).lexically_normal();
    if(path.filename().empty()||fs::exists(path)||!fs::is_directory(path.parent_path()))throw std::runtime_error("Output must be a NEW directory in an existing parent folder");
    const auto report=Analyze(d);if(!report.valid)throw std::runtime_error("Graph has validation or quest-wide property errors; inspect and fix before export");
    auto temp=path;temp+=L".pending-"+std::to_wstring(std::chrono::steady_clock::now().time_since_epoch().count());
    if(!fs::create_directory(temp))throw std::runtime_error("Cannot reserve output staging directory");
    try{
        Write(temp/L"workspace.ckquest",G::Encode(d));Write(temp/L"report.json",ReportJson(d,report));
        Write(temp/L"native-checklist.txt",G::ToUtf8(CKWTQuestBuildout::Checklist(d)));
        Write(temp/L"authoring-review.txt",G::ToUtf8(review));if(!input.empty())Write(temp/L"authoring-input.txt",G::ToUtf8(input));
        for(const auto& [id,f]:report.fragments)Write(temp/(L"stage-"+std::to_wstring(d.Find(id)->index)+L".papyrus.txt"),G::ToUtf8(f.code));
        Write(temp/L"OPEN-IN-WORKSHOP.txt","Open the matching named quest in Creation Kit, then Quest Workbench > Open visual graph > Open workspace.ckquest.\r\nReview native-checklist.txt; create/bind native records and compile in CK.\r\nThese files are authoring drafts, not an ESP or installed scripts.\r\n");
        // Windows rename refuses an existing directory, including a concurrent writer.
        fs::rename(temp,path);
    }catch(...){std::error_code error;fs::remove_all(temp,error);throw;}
}
} // namespace CKWTQuestAuthoring
