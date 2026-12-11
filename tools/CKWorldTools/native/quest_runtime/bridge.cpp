// Engine access is confined to the ordinary Papyrus service. This DLL only
// registers the official F4SE native interface and moves bounded JSON messages.
#include "common/IPrefix.h"
#include "f4se/PluginAPI.h"
#include "f4se/PapyrusNativeFunctions.h"
#include "f4se/PapyrusVM.h"
#include "f4se_common/f4se_version.h"
#include "json.hpp"
#include <windows.h>
#include <sddl.h>
#include <bcrypt.h>
#include <atomic>
#include <condition_variable>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <regex>
#include <thread>
#include <chrono>

using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;
namespace {
constexpr UInt32 Runtime = RUNTIME_VERSION_1_11_240;
constexpr std::size_t MaxBytes = 65536;
std::mutex Mutex;
std::condition_variable Changed;
std::filesystem::path Config;
std::atomic<ULONGLONG> Heartbeat{0};
bool Fresh = false;
std::string FreshOrigin;
std::uint64_t Generation = 0;
std::string Session, SessionQuest, SessionSpec;
Clock::time_point SessionExpiry;
UInt32 Sequence = 0;
struct Work {
    UInt32 token{};
    Json request, result;
    Clock::time_point deadline;
    std::uint64_t generation{};
    bool dispatched{}, finished{}, mutation{};
};
std::shared_ptr<Work> Current;

Json Error(const std::string& code, const std::string& detail) {
    return {{"ok",false},{"status",code},{"error",detail}};
}
std::string RandomToken() {
    unsigned char bytes[32]{};
    if(BCryptGenRandom(nullptr,bytes,sizeof(bytes),BCRYPT_USE_SYSTEM_PREFERRED_RNG)<0)
        throw std::runtime_error("Secure token generation failed");
    static const char hex[]="0123456789abcdef";
    std::string out;out.reserve(64);
    for(auto byte:bytes){out+=hex[byte>>4];out+=hex[byte&15];}return out;
}
bool Alive(const std::shared_ptr<Work>& work) {
    return work && !work->finished && work->generation==Generation && Clock::now()<work->deadline;
}
bool Authorized(const std::shared_ptr<Work>& work) {
    return Alive(work) && (!work->mutation || (Fresh && !Session.empty() &&
        Clock::now()<SessionExpiry && work->request.value("session","")==Session &&
        work->request.value("quest","")==SessionQuest));
}
Json LoadSpec(const std::string& quest) {
    std::ifstream input(Config,std::ios::binary);
    if(!input)throw std::runtime_error("No quest registry; run quest_runtime.configure before starting the game");
    input.seekg(0,std::ios::end);auto size=input.tellg();
    if(size<0 || size>1024*1024)throw std::runtime_error("Quest registry exceeds 1 MiB");
    input.seekg(0);auto registry=Json::parse(input);
    if(registry.at("schema")!=1)throw std::runtime_error("Unsupported registry version");
    auto spec=registry.at("quests").at(quest);
    auto plugin=spec.at("plugin").get<std::string>();
    if(!std::regex_match(plugin,std::regex("[A-Za-z0-9_][A-Za-z0-9_. -]*\\.esp",std::regex::icase)))
        throw std::runtime_error("Invalid quest plugin basename");
    const int questLocal=spec.at("local_id").get<int>();
    static constexpr int consolidatedQuests[]={0x32db,0x32e1,0x32eb,0x32ee,0x32f1,0x410f};
    if(plugin=="000UPTFINAL.esp" ? std::find(std::begin(consolidatedQuests),std::end(consolidatedQuests),questLocal)==std::end(consolidatedQuests) : questLocal!=0x800)throw std::runtime_error("Unregistered quest identity");
    for(auto name:{"stages","objectives","aliases"}) {
        if(!spec.at(name).is_array() || spec.at(name).size()>512)
            throw std::runtime_error("Registry index list exceeds 512 entries");
        for(const auto& index:spec.at(name))
            if(!index.is_number_integer() || index.get<int>()<0 || index.get<int>()>65535)
                throw std::runtime_error("Invalid registry index");
    }
    if(!spec.at("locations").is_array() || spec.at("locations").size()>512)
        throw std::runtime_error("Invalid registered location list");
    if(!spec.at("deliveries").is_array() || spec.at("deliveries").size()>512)
        throw std::runtime_error("Invalid registered delivery list");
    for(const auto& location:spec["locations"]) {
        if(!std::regex_match(location.at("plugin").get<std::string>(),std::regex("[A-Za-z0-9_][A-Za-z0-9_. -]*\\.(esm|esp)",std::regex::icase)))
            throw std::runtime_error("Invalid location master basename");
        auto local=location.at("local_id").get<int>();
        if(local<=0 || local>0xFFFFFF)throw std::runtime_error("Invalid location identity");
    }
    return spec;
}
bool Contains(const Json& values,int index) {
    return std::find(values.begin(),values.end(),Json(index))!=values.end();
}
bool ServiceReady() {
    const auto heartbeat=Heartbeat.load();
    return heartbeat && GetTickCount64()-heartbeat<3000;
}
bool ConsoleBootstrapEligible() {
    // Main-menu COC does not emit F4SE NewGame on this runtime. A live service
    // in the untouched process generation proves a player started without any
    // observed save load/write or revert. Those callbacks monotonically advance
    // Generation, so later heartbeats can never restore this initial exception.
    return !Fresh && Generation==0 && ServiceReady();
}
Json Dispatch(Json request) {
    const auto op=request.at("op").get<std::string>();
    if(op=="capabilities") {
        std::lock_guard lock(Mutex);
        return {{"ok",true},{"status","ok"},{"runtime","1.11.240"},{"protocol",1},
            {"process_id",GetCurrentProcessId()},{"service_ready",ServiceReady()},
            {"fresh_game",Fresh},{"generation",Generation},
            {"console_bootstrap_eligible",ConsoleBootstrapEligible()},{"freshness_origin",FreshOrigin},
            {"actions",{"begin_test","end_test","set_stage","reset_quest","kill_alias","travel_alias","activate_alias","evaluate_alias","supply_delivery"}},
            {"reward_flags",false},{"experience",true}};
    }
    const auto quest=request.at("quest").get<std::string>();
    if(quest.size()>101) return Error("invalid_request","Quest name is too long");
    auto spec=LoadSpec(quest);
    auto timeout=request.value("timeout_ms",5000);
    if(timeout<100 || timeout>60000)return Error("invalid_request","Timeout must be 100..60000 ms");
    std::unique_lock lock(Mutex);
    if(op=="begin_test") {
        if(!request.value("disposable",false))return Error("opt_in_required","begin_test requires disposable=true");
        const bool consoleBootstrap=ConsoleBootstrapEligible();
        if(!Fresh && !consoleBootstrap)return Error("fresh_game_required","Mutations require an observed new game or a live initial COC session with no save/load/revert history");
        if(!Session.empty() && Clock::now()<SessionExpiry)return Error("session_active","Another test session is active");
        Session=RandomToken();SessionQuest=quest;SessionSpec=spec.dump();SessionExpiry=Clock::now()+std::chrono::minutes(30);
        if(consoleBootstrap){Fresh=true;FreshOrigin="console_bootstrap";}
        return {{"ok",true},{"status","ok"},{"session",Session},{"generation",Generation},{"expires_in",1800},{"origin",FreshOrigin}};
    }
    if(op=="end_test") {
        if(Session.empty() || request.value("session","")!=Session || quest!=SessionQuest)
            return Error("invalid_session","Test session token does not match");
        Session.clear();SessionQuest.clear();SessionSpec.clear();return {{"ok",true},{"status","ok"}};
    }
    const bool mutation=op!="inspect";
    if(mutation && op!="set_stage" && op!="reset_quest" && op!="kill_alias" && op!="travel_alias" && op!="activate_alias" && op!="evaluate_alias" && op!="supply_delivery")
        return Error("unsupported_action","Only the documented action whitelist is supported");
    if(op=="reset_quest" || op=="evaluate_alias") {
        // The narrow reset/AI diagnostics never accept a stage, console string,
        // arbitrary reference or extra engine parameters, even from a raw client.
        for(auto it=request.begin();it!=request.end();++it) {
            const auto& key=it.key();
            if(key!="protocol" && key!="request_id" && key!="op" && key!="quest" && key!="session" && key!="timeout_ms" &&
               !(op=="evaluate_alias" && key=="alias"))
                return Error("invalid_request","Unsupported reset or evaluation argument");
        }
        if(op=="evaluate_alias" && (!request.contains("alias") || !request["alias"].is_number_integer() ||
            request["alias"].get<int>()<0 || request["alias"].get<int>()>65535))
            return Error("invalid_request","Alias must be a bounded nonnegative integer");
    }
    if(mutation && (!Fresh || Session.empty() || request.value("session","")!=Session || quest!=SessionQuest || Clock::now()>=SessionExpiry))
        return Error("invalid_session","A current disposable test session is required");
    if(mutation && spec.dump()!=SessionSpec)
        return Error("scope_changed","Quest registry changed after the test session began; close it and begin a new session");
    if(op=="set_stage") {
        if(!Contains(spec["stages"],request.at("stage").get<int>()))return Error("out_of_scope","Stage is not in this quest blueprint");
    }
    if(op=="supply_delivery") {
        const auto id=request.at("id").get<std::string>();
        bool found=false;
        for(const auto& delivery:spec.at("deliveries"))if(delivery.at("id")==id) {
            const auto count=delivery.at("count").get<int>();
            const auto local=delivery.at("local_id").get<int>();
            if(count<1 || count>1000000 || local<1 || local>0xFFFFFF)
                return Error("out_of_scope","Invalid declared delivery item or count");
            if(!std::regex_match(delivery.at("plugin").get<std::string>(),std::regex("[A-Za-z0-9_][A-Za-z0-9_. -]*\\.(esm|esp)",std::regex::icase)))
                return Error("out_of_scope","Invalid delivery master basename");
            request["delivery"]=delivery;found=true;break;
        }
        if(!found)return Error("out_of_scope","Delivery is not declared in this quest blueprint");
    }
    if(op=="kill_alias" || op=="travel_alias" || op=="activate_alias" || op=="evaluate_alias") {
        const auto alias=request.at("alias").get<int>();
        auto key=std::to_string(alias);
        if(!spec.at("owned_aliases").contains(key))return Error("out_of_scope","Target must be a dedicated reference owned by this quest plugin");
        if(op=="kill_alias" && !Contains(spec.at("enemy_aliases"),alias))return Error("out_of_scope","Only declared quest enemy aliases can be killed");
        if(op=="activate_alias" && !Contains(spec.at("contact_aliases"),alias))return Error("out_of_scope","Only declared quest contact aliases can be activated");
        auto local=spec["owned_aliases"][key].get<int>();
        if(local<=0x800 || local>0xFFFFFF)return Error("out_of_scope","Invalid plugin-owned reference identity");
        request["target_local"]=local;
    }
    if(Current && !Current->finished)return Error("busy","The previous Papyrus request has not completed");
    request["spec"]=spec;
    auto work=std::make_shared<Work>();
    work->token=++Sequence;if(!work->token || work->token>0x7FFFFFFF)work->token=Sequence=1;
    work->request=std::move(request);work->generation=Generation;work->mutation=mutation;
    work->deadline=Clock::now()+std::chrono::milliseconds(timeout);work->result={{"ok",true},{"status","ok"}};
    if(op=="inspect")for(auto field:{"objectives","aliases","stages","player","locations","deliveries"})work->result[field]=Json::object();
    Current=work;
    Changed.wait_until(lock,work->deadline,[&]{return work->finished || work->generation!=Generation;});
    if(work->generation!=Generation)return Error("game_changed","New game, save, or load invalidated the request and test session");
    if(!work->finished) {
        work->finished=true;
        auto error=Error("timeout","Papyrus service did not complete before the deadline; keep gameplay unpaused");
        error["may_have_executed"]=work->dispatched && work->mutation;return error;
    }
    work->result["generation"]=Generation;
    work->result["freshness_origin"]=FreshOrigin;
    return work->result;
}

// Every Papyrus accessor carries its request token. A resumed or timed-out
// stack cannot read from, write to, or authorize a later request.
UInt32 NextRequest(StaticFunctionTag*) {
    Heartbeat.store(GetTickCount64());std::lock_guard lock(Mutex);
    if(!Alive(Current) || Current->dispatched)return 0;
    Current->dispatched=true;return Current->token;
}
Json Value(UInt32 token,BSFixedString key) {
    if(!Alive(Current) || Current->token!=token)return nullptr;
    try {return Current->request.at(Json::json_pointer(key.c_str()));}catch(...){return nullptr;}
}
BSFixedString GetString(StaticFunctionTag*,UInt32 token,BSFixedString key) {
    std::lock_guard lock(Mutex);auto value=Value(token,key);
    return BSFixedString(value.is_string()?value.get<std::string>().c_str():"");
}
SInt32 GetInt(StaticFunctionTag*,UInt32 token,BSFixedString key) {
    std::lock_guard lock(Mutex);auto value=Value(token,key);return value.is_number_integer()?value.get<SInt32>():0;
}
UInt32 GetCount(StaticFunctionTag*,UInt32 token,BSFixedString key) {
    std::lock_guard lock(Mutex);auto value=Value(token,key);return value.is_array()?static_cast<UInt32>(value.size()):0;
}
bool CanAct(StaticFunctionTag*,UInt32 token) {
    std::lock_guard lock(Mutex);return Current && Current->token==token && Current->mutation && Authorized(Current);
}
void Put(UInt32 token,BSFixedString key,Json value) {
    if(!Alive(Current) || Current->token!=token)return;
    try {
        std::string path=key.c_str();if(path.size()>256 || path.empty() || path[0]!='/')return;
        Current->result[Json::json_pointer(path)]=std::move(value);
    }catch(...){}
}
void PutInt(StaticFunctionTag*,UInt32 token,BSFixedString key,SInt32 value) {std::lock_guard lock(Mutex);Put(token,key,value);}
void PutBool(StaticFunctionTag*,UInt32 token,BSFixedString key,bool value) {std::lock_guard lock(Mutex);Put(token,key,value);}
void PutFloat(StaticFunctionTag*,UInt32 token,BSFixedString key,float value) {std::lock_guard lock(Mutex);Put(token,key,value);}
void PutString(StaticFunctionTag*,UInt32 token,BSFixedString key,BSFixedString value) {std::lock_guard lock(Mutex);Put(token,key,value.c_str());}
void Finish(StaticFunctionTag*,UInt32 token,BSFixedString error) {
    std::lock_guard lock(Mutex);if(!Alive(Current) || Current->token!=token)return;
    if(error.c_str()[0])Current->result=Error("engine_error",error.c_str());
    Current->finished=true;Changed.notify_all();
}
bool Register(VirtualMachine* vm) {
    constexpr const char* name="CKWT_RuntimeAPI";
    vm->RegisterFunction(new NativeFunction0<StaticFunctionTag,UInt32>("NextRequest",name,NextRequest,vm));
    vm->RegisterFunction(new NativeFunction2<StaticFunctionTag,BSFixedString,UInt32,BSFixedString>("GetString",name,GetString,vm));
    vm->RegisterFunction(new NativeFunction2<StaticFunctionTag,SInt32,UInt32,BSFixedString>("GetInt",name,GetInt,vm));
    vm->RegisterFunction(new NativeFunction2<StaticFunctionTag,UInt32,UInt32,BSFixedString>("GetCount",name,GetCount,vm));
    vm->RegisterFunction(new NativeFunction1<StaticFunctionTag,bool,UInt32>("CanAct",name,CanAct,vm));
    vm->RegisterFunction(new NativeFunction3<StaticFunctionTag,void,UInt32,BSFixedString,SInt32>("PutInt",name,PutInt,vm));
    vm->RegisterFunction(new NativeFunction3<StaticFunctionTag,void,UInt32,BSFixedString,bool>("PutBool",name,PutBool,vm));
    vm->RegisterFunction(new NativeFunction3<StaticFunctionTag,void,UInt32,BSFixedString,float>("PutFloat",name,PutFloat,vm));
    vm->RegisterFunction(new NativeFunction3<StaticFunctionTag,void,UInt32,BSFixedString,BSFixedString>("PutString",name,PutString,vm));
    vm->RegisterFunction(new NativeFunction2<StaticFunctionTag,void,UInt32,BSFixedString>("Finish",name,Finish,vm));
    return true;
}
void Message(F4SEMessagingInterface::Message* message) {
    using M=F4SEMessagingInterface;
    if(message->type==M::kMessage_NewGame || message->type==M::kMessage_PreLoadGame ||
       message->type==M::kMessage_PreSaveGame) {
        std::lock_guard lock(Mutex);++Generation;Session.clear();SessionQuest.clear();SessionSpec.clear();
        Fresh=message->type==M::kMessage_NewGame;FreshOrigin=Fresh?"f4se_new_game":"";Heartbeat.store(0);
        if(Current)Current->finished=true;Changed.notify_all();
    }
}
void Revert(const F4SESerializationInterface*) {
    std::lock_guard lock(Mutex);++Generation;Fresh=false;FreshOrigin.clear();Session.clear();SessionQuest.clear();SessionSpec.clear();
    Heartbeat.store(0);if(Current)Current->finished=true;Changed.notify_all();
}

// Only this Windows logon session can open the pipe. Remote clients are rejected
// by the kernel, independently of JSON validation or the Python client.
PSECURITY_DESCRIPTOR PipeSecurity() {
    HANDLE token{};if(!OpenProcessToken(GetCurrentProcess(),TOKEN_QUERY,&token))return nullptr;
    DWORD size{};GetTokenInformation(token,TokenGroups,nullptr,0,&size);
    std::vector<unsigned char> data(size);
    if(!GetTokenInformation(token,TokenGroups,data.data(),size,&size)){CloseHandle(token);return nullptr;}
    CloseHandle(token);auto groups=reinterpret_cast<TOKEN_GROUPS*>(data.data());
    for(DWORD i=0;i<groups->GroupCount;++i) {
        if((groups->Groups[i].Attributes&SE_GROUP_LOGON_ID)!=SE_GROUP_LOGON_ID)continue;
        LPWSTR sid{};if(!ConvertSidToStringSidW(groups->Groups[i].Sid,&sid))return nullptr;
        auto sddl=std::wstring(L"D:P(A;;GA;;;")+sid+L")";LocalFree(sid);
        PSECURITY_DESCRIPTOR descriptor{};
        if(ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl.c_str(),SDDL_REVISION_1,&descriptor,nullptr))return descriptor;
    }return nullptr;
}
bool Await(HANDLE pipe,OVERLAPPED& over,DWORD timeout,DWORD& transferred) {
    if(WaitForSingleObject(over.hEvent,timeout)!=WAIT_OBJECT_0) {
        CancelIoEx(pipe,&over);GetOverlappedResult(pipe,&over,&transferred,TRUE);return false;
    }return GetOverlappedResult(pipe,&over,&transferred,FALSE)!=FALSE;
}
void Serve() {
    auto security=PipeSecurity();if(!security)return;
    SECURITY_ATTRIBUTES attributes{sizeof(attributes),security,FALSE};
    const auto name=L"\\\\.\\pipe\\CKWTQuestRuntime-"+std::to_wstring(GetCurrentProcessId());
    // Keep one listening handle for the lifetime of the process to reserve name.
    HANDLE pipe=CreateNamedPipeW(name.c_str(),PIPE_ACCESS_DUPLEX|FILE_FLAG_OVERLAPPED|FILE_FLAG_FIRST_PIPE_INSTANCE,
        PIPE_TYPE_MESSAGE|PIPE_READMODE_MESSAGE|PIPE_WAIT|PIPE_REJECT_REMOTE_CLIENTS,1,MaxBytes,MaxBytes,0,&attributes);
    LocalFree(security);if(pipe==INVALID_HANDLE_VALUE)return;
    HANDLE event=CreateEventW(nullptr,TRUE,FALSE,nullptr);if(!event){CloseHandle(pipe);return;}
    for(;;) {
        OVERLAPPED over{};over.hEvent=event;ResetEvent(event);DWORD bytes{};
        BOOL connected=ConnectNamedPipe(pipe,&over);
        if(!connected) {
            auto error=GetLastError();
            if(error==ERROR_IO_PENDING)connected=Await(pipe,over,1000,bytes);
            else connected=error==ERROR_PIPE_CONNECTED;
        }
        if(!connected){DisconnectNamedPipe(pipe);continue;}
        std::vector<char> buffer(MaxBytes);ResetEvent(event);over={};over.hEvent=event;
        bool read=ReadFile(pipe,buffer.data(),static_cast<DWORD>(buffer.size()),&bytes,&over)!=FALSE;
        if(!read && GetLastError()==ERROR_IO_PENDING)read=Await(pipe,over,5000,bytes);
        if(read && bytes && bytes<MaxBytes) {
            Json response;std::string requestId;
            try {
                auto request=Json::parse(buffer.data(),buffer.data()+bytes);
                requestId=request.at("request_id").get<std::string>();
                if(requestId.size()!=32 || request.at("protocol")!=1)throw std::runtime_error("Invalid request envelope");
                response=Dispatch(std::move(request));
            }catch(const std::exception& error){response=Error("invalid_request",error.what());}
            catch(...){response=Error("internal_error","Bridge request failed");}
            response["request_id"]=requestId;response["protocol"]=1;
            auto body=response.dump();
            if(body.size()>=MaxBytes) {
                auto limit=Error("response_too_large","Snapshot exceeds 64 KiB; reduce the configured quest index list");
                limit["request_id"]=requestId;limit["protocol"]=1;body=limit.dump();
            }
            ResetEvent(event);over={};over.hEvent=event;
            bool written=WriteFile(pipe,body.data(),static_cast<DWORD>(body.size()),&bytes,&over)!=FALSE;
            if(!written && GetLastError()==ERROR_IO_PENDING)written=Await(pipe,over,5000,bytes);
            if(written) {
                // DisconnectNamedPipe discards unread buffered messages. A tiny
                // bounded client ACK proves it consumed this reply, without an
                // unbounded FlushFileBuffers wait on an uncooperative client.
                char ack[32]{};ResetEvent(event);over={};over.hEvent=event;
                if(!ReadFile(pipe,ack,sizeof(ack),&bytes,&over) && GetLastError()==ERROR_IO_PENDING)
                    Await(pipe,over,2000,bytes);
            }
        }
        DisconnectNamedPipe(pipe);
    }
}
}
extern "C" {
__declspec(dllexport) F4SEPluginVersionData F4SEPlugin_Version={
    F4SEPluginVersionData::kVersion,1,"CKWTQuestRuntime","CK Quest Workshop",0,0,{Runtime,0},PACKED_F4SE_VERSION};
__declspec(dllexport) bool F4SEPlugin_Load(const F4SEInterface* api) {
    if(!api || api->isEditor || api->runtimeVersion!=Runtime || api->f4seVersion<PACKED_F4SE_VERSION)return false;
    auto papyrus=static_cast<F4SEPapyrusInterface*>(api->QueryInterface(kInterface_Papyrus));
    auto messages=static_cast<F4SEMessagingInterface*>(api->QueryInterface(kInterface_Messaging));
    auto serialization=static_cast<F4SESerializationInterface*>(api->QueryInterface(kInterface_Serialization));
    if(!papyrus || papyrus->interfaceVersion<2 || !messages || !serialization)return false;
    if(!papyrus->Register(Register) || !messages->RegisterListener(api->GetPluginHandle(),"F4SE",Message))return false;
    serialization->SetUniqueID(api->GetPluginHandle(),'WQKC');
    serialization->SetRevertCallback(api->GetPluginHandle(),Revert);
    wchar_t exe[32768]{};if(!GetModuleFileNameW(nullptr,exe,32768))return false;
    Config=std::filesystem::path(exe).parent_path()/L"Tools/CKWorldTools/runtime-registry.json";
    try {std::thread(Serve).detach();}catch(...){return false;}return true;
}
}
