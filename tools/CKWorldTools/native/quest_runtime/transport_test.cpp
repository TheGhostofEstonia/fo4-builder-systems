// Host the real transport without launching Fallout 4 or registering natives.
// Test-only state explicitly stands in for F4SE notifications; no engine calls.
#include "bridge.cpp"
#include <iostream>

bool FreshnessChecks() {
    auto reset=[] {
        Fresh=false;FreshOrigin.clear();Generation=0;Session.clear();SessionQuest.clear();
        SessionSpec.clear();Current.reset();Heartbeat.store(0);
    };
    auto begin=[](bool optIn=true) {
        return Dispatch({{"op","begin_test"},{"quest","TestQuest"},{"disposable",optIn}});
    };
    reset();
    if(begin()["status"]!="fresh_game_required")return false; // Main menu.
    Heartbeat.store(GetTickCount64()-4000);
    if(begin()["status"]!="fresh_game_required")return false; // Expired heartbeat.
    Heartbeat.store(GetTickCount64());
    auto capability=Dispatch({{"op","capabilities"}});
    if(!capability["console_bootstrap_eligible"].get<bool>() || Fresh)return false;
    if(begin(false)["status"]!="opt_in_required" || Fresh || !FreshOrigin.empty())return false;
    auto confirmed=begin();
    if(!confirmed["ok"].get<bool>() || confirmed["origin"]!="console_bootstrap" || Generation!=0)return false;
    auto token=confirmed["session"];
    if(!Fresh || begin()["status"]!="session_active")return false;
    if(!Dispatch({{"op","end_test"},{"quest","TestQuest"},{"session",token}})["ok"].get<bool>())return false;
    for(auto event:{static_cast<int>(F4SEMessagingInterface::kMessage_PreLoadGame),static_cast<int>(F4SEMessagingInterface::kMessage_PreSaveGame),-1}) {
        reset();Heartbeat.store(GetTickCount64());token=begin()["session"];
        if(event<0)Revert(nullptr);
        else {F4SEMessagingInterface::Message message{"F4SE",static_cast<UInt32>(event),0,nullptr};Message(&message);}
        Heartbeat.store(GetTickCount64()); // A later running service must not requalify.
        capability=Dispatch({{"op","capabilities"}});
        if(Generation!=1 || Fresh || !FreshOrigin.empty() || capability["console_bootstrap_eligible"].get<bool>())return false;
        if(begin()["status"]!="fresh_game_required")return false;
        if(Dispatch({{"op","set_stage"},{"quest","TestQuest"},{"stage",10},{"session",token}})["status"]!="invalid_session")return false;
        if(Dispatch({{"op","reset_quest"},{"quest","TestQuest"},{"session",token}})["status"]!="invalid_session")return false;
        if(Dispatch({{"op","evaluate_alias"},{"quest","TestQuest"},{"alias",1},{"session",token}})["status"]!="invalid_session")return false;
    }
    F4SEMessagingInterface::Message newGame{"F4SE",F4SEMessagingInterface::kMessage_NewGame,0,nullptr};Message(&newGame);
    confirmed=begin();
    if(!confirmed["ok"].get<bool>() || confirmed["origin"]!="f4se_new_game" || Generation!=2)return false;
    reset();return true;
}
bool RequestGuardChecks() {
    Fresh=true;FreshOrigin="test_harness";
    auto started=Dispatch({{"op","begin_test"},{"quest","TestQuest"},{"disposable",true}});
    if(!started["ok"].get<bool>())return false;
    auto token=started["session"];
    auto request=Json{{"op","reset_quest"},{"quest","TestQuest"},{"session",token}};
    auto work=std::make_shared<Work>();work->token=901;work->mutation=true;
    work->request=request;work->generation=Generation;work->deadline=Clock::now()+std::chrono::seconds(5);
    Current=work;
    if(Dispatch(request)["status"]!="busy" || !CanAct(nullptr,901) || CanAct(nullptr,900))return false;
    request["op"]="evaluate_alias";request["alias"]=1;
    if(Dispatch(request)["status"]!="busy")return false;
    work->deadline=Clock::now()-std::chrono::seconds(1);
    if(CanAct(nullptr,901))return false;
    work->deadline=Clock::now()+std::chrono::seconds(5);++Generation;
    if(CanAct(nullptr,901))return false;
    work->generation=Generation;SessionExpiry=Clock::now()-std::chrono::seconds(1);
    if(CanAct(nullptr,901) || Dispatch(request)["status"]!="invalid_session")return false;
    Current.reset();Session.clear();SessionQuest.clear();SessionSpec.clear();
    return true;
}
int wmain(int argc,wchar_t** argv) {
    if(argc!=2)return 2;
    Config=argv[1];
    if(!FreshnessChecks()){std::cerr<<"Native freshness callback checks failed\n";return 3;}
    if(!RequestGuardChecks()){std::cerr<<"Native request guard checks failed\n";return 4;}
    Fresh=true;FreshOrigin="test_harness";Generation=1;
    Serve();return 0;
}
