#include <F4SE/F4SE.h>
#include <RE/Fallout.h>
#include <DearModdingUI/Client.h>
#include <DearModdingUI/UI.h>
#include <Windows.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <array>
#include <bit>
#include <unordered_map>

namespace {
using P = RE::NiPoint3;
using Clock = std::chrono::steady_clock;
constexpr const char* plugin = "000UPTFINAL.esp";
constexpr float range = 2400.f;
constexpr float heatPerSecond = 16.f;
constexpr float jacketHeatPerSecond = 10.f;
constexpr float damagePerSecond = 42.f;
bool ready{}, held{}, active{}, latched{}, gated{}, previousHandler{}, overheated{};
float heat{}, idleSeconds{};
float activeHeatRate{heatPerSecond};
Clock::time_point beamStarted{};
unsigned activation{};
RE::TESObjectWEAP* item{};
RE::BSSoundHandle loop;
std::ofstream trace;
RE::ObjectRefHandle renderer;
RE::BSScript::IVirtualMachine* scriptVM{};
Clock::time_point nextMove{};
void bindRenderer(std::monostate, RE::TESObjectREFR* ref){
    renderer=ref?ref->GetHandle():RE::ObjectRefHandle{};
    if(trace)trace<<"renderer "<<(ref?ref->GetFormID():0)<<std::endl;
}
bool registerAPI(RE::BSScript::IVirtualMachine* vm){
    scriptVM=vm;
    vm->BindNativeMethod("M7Optics","BindRenderer",bindRenderer);
    return true;
}
RE::PlayerControls* registered{};
Clock::time_point previous{}, nextStatus{};

std::atomic<int> meter{};
std::atomic<bool> hot{}, visible{};
dmui::Client hud("upt.seamcutter","M-7 Seam Cutter",{1,0});
std::optional<DMUI_PageHandle> page;
bool demand{};

std::atomic<int> oreHud{-1}, oreRemaining{}, orePercent{};
void initHUD() {
    if (!hud.Connect()) { if(trace) trace<<"HUD connection "<<hud.LastResult()<<std::endl; return; }
    dmui::PageDescriptor desc{.id="upt.seamcutter.thermal",.displayName="M-7 thermal monitor",.kind=DMUI_PAGE_KIND_OVERLAY};
    page=hud.AddPage(desc,[] {
        if (!visible.load()) return;
        const int ore=oreHud.load();
        char status[80];
        if(ore>=0 && ore<3){
            const char* names[]={"Copper","Lead","Aluminum"};
            if(oreRemaining.load())sprintf_s(status,"%s  %d%% cut  |  %d left",names[ore],orePercent.load(),oreRemaining.load());
            else sprintf_s(status,"%s  |  Seam exhausted",names[ore]);
        }else sprintf_s(status,"%s",hot.load()?"M-7   /   THERMAL LOCK":"M-7   /   CORE HEAT");
        dmui::ui::TextUnformatted(status);
        char label[32];
        sprintf_s(label,"%d%% heat",meter.load());
        dmui::ui::ProgressBar(meter.load()/100.f,{210,22},label);
    });
    if(page){
        DMUI_ManagedOverlayOptions o{};
        o.structSize=sizeof(o); o.anchor=DMUI_OVERLAY_ANCHOR_BOTTOM_RIGHT;
        o.offset={32,140}; o.opacity=.88f; o.contentScale=1; o.backgroundVisible=1;
        o.borderVisible=1; o.allowArrangement=0;
        (void)hud.ConfigureOverlay(*page,o);
    }
    if(trace) trace<<"HUD registration "<<bool(page)<<" status "<<hud.LastResult()<<std::endl;
}
void show(bool value) {
    visible=value; hot=overheated; meter=int(std::lround(heat));
    if(page && value!=demand) {
        bool ok=value?hud.RequestFrame(*page):hud.ReleaseFrame(*page);
        if(ok) demand=value;
    }
}
bool focused(){DWORD pid{}; GetWindowThreadProcessId(GetForegroundWindow(),&pid); return pid==GetCurrentProcessId();}
bool gameplay() {
    auto ui=RE::UI::GetSingleton();
    return ui && ui->GetMenuOpen(RE::BSFixedString("HUDMenu")) && !ui->menuMode &&
        !ui->GetMenuOpen(RE::BSFixedString("Console")) && !ui->GetMenuOpen(RE::BSFixedString("VATSMenu"));
}
class Trigger final:public RE::PlayerInputHandler {
public:
    using RE::PlayerInputHandler::PlayerInputHandler;
    bool ShouldHandleEvent(const RE::InputEvent* e) override {
        if(!gated || !e)return false;
        auto b=e->As<RE::ButtonEvent>();
        if(!b)return false;
        auto name=e->QUserEvent();
        return name=="PrimaryAttack";
    }
    void OnButtonEvent(const RE::ButtonEvent* e) override { held=e->QPressed(); }
};
void setGate(RE::PlayerControls* controls,bool on) {
    if(!controls || !controls->attackHandler) return;
    if(on && !gated){ previousHandler=controls->attackHandler->inputEventHandlingEnabled;
        controls->attackHandler->inputEventHandlingEnabled=false; gated=true; held=false; }
    if(!on && gated){ controls->attackHandler->inputEventHandlingEnabled=previousHandler; gated=false; held=false; }
}
void stopCut();
void shutter();
void endBeam() {
    if(!active)return;
    active=false;
    shutter();stopCut();
    if(loop.IsValid())loop.FadeOutAndRelease(90);
    if(trace)trace<<"beam-end "<<activation<<" heat "<<heat<<" seconds "
        <<std::chrono::duration<float>(Clock::now()-beamStarted).count()<<std::endl;
}
void beginBeam(RE::PlayerCharacter* pc,const RE::BGSObjectInstance& weapon) {
    auto ref=renderer.get();
    if(!ref || !ref->Get3D())return;
    static auto jacketKeyword=RE::TESDataHandler::GetSingleton()->LookupForm<RE::BGSKeyword>(0x4155,plugin);
    auto keywords=weapon.instanceData?weapon.instanceData->GetKeywordData():nullptr;
    activeHeatRate=(keywords && jacketKeyword && keywords->HasKeyword(jacketKeyword))?jacketHeatPerSecond:heatPerSecond;
    beamStarted=Clock::now();
    active=true; ++activation;
    auto snd=RE::TESForm::GetFormByID<RE::BGSSoundDescriptorForm>(0xEB267);
    auto audio=RE::BSAudioManager::GetSingleton();
    if(snd && audio && audio->GetSoundHandle(loop,snd,0,0)){
        loop.SetObjectToFollow(pc->Get3D());
        loop.SetFrequency(1.35f);
        loop.FadeInPlay(80);
    }
    if(trace)trace<<"beam-start "<<activation<<" heat "<<heat<<" rate "<<activeHeatRate<<std::endl;
}
RE::NiAVObject* muzzle(RE::NiAVObject* root) {
    return root?root->GetObjectByName(RE::BSFixedString("M7Muzzle")):nullptr;
}
struct Hit { P point; RE::TESObjectREFR* ref{}; bool hit{}; P normal{0,0,1}; };
#include "mining.inl"
RE::NiCamera* viewCamera(RE::NiNode* root){
    for(auto& child:root->children){
        if(!child)continue;
        if(auto camera=netimmerse_cast<RE::NiCamera*>(child.get()))return camera;
        if(auto node=child->IsNode())if(auto camera=viewCamera(node))return camera;
    }
    return nullptr;
}
Hit pick(RE::TESObjectCELL* cell,P a,P b){
    RE::bhkPickData pickData;
    pickData.castQuery.m_filterData.m_collisionFilterInfo=42;
    pickData.SetStartEnd(a,b);
    (void)cell->Pick(pickData);
    if(!pickData.HasHit())return {b};
    auto obj=pickData.GetNiAVObject();
    auto& normal=pickData.result.normal;
    P n{normal.x,normal.y,normal.z};
    if(n.Unitize()<.01f)n={0,0,1};
    if(n.Dot(b-a)>0)n=n*-1.f;
    return {a+(b-a)*std::clamp(pickData.GetHitFraction(),0.f,1.f),obj?RE::TESObjectREFR::FindReferenceFor3D(obj):nullptr,true,n};
}
Hit pickBeyondOperator(RE::TESObjectCELL* cell,P start,P end,RE::PlayerCharacter* pc){
    auto axis=end-start;
    if(axis.Unitize()<.01f)return {end};
    // The third-person camera sits behind the shooter's capsule. Advance only
    // across self hits, leaving nearby props and other actors in the ray.
    for(unsigned i=0;i<64 && (end-start).Dot(axis)>0.f;++i){
        auto hit=pick(cell,start,end);
        if(hit.ref!=pc)return hit;
        start=hit.point+axis*2.f;
    }
    return {end};
}
void place(P origin,const Hit& hit){
    auto ref=renderer.get();
    if(!ref)return;
    auto root=ref->Get3D();
    if(!root)return;
    auto d=hit.point-origin;
    float length=d.Unitize();
    if(length<.1f){shutter();return;}
    ref->SetLocationOnReference(origin);
    // Reference Euler rotations apply heading before pitch. Solve for the
    // transformed local +Y axis to keep the optical tip on the collision point.
    ref->SetAngleOnReference({std::atan2(-d.z,d.y),0,std::asin(std::clamp(d.x,-1.f,1.f))});
    ref->Update3DPosition(false);
    root->SetAppCulled(false);
    auto art=root->GetObjectByName(RE::BSFixedString("M7OpticalStream"));
    if(!art)art=root;
    art->SetAppCulled(false);
    art->local.scale=length/512.f;
    if(auto node=art->IsNode())for(auto& shape:node->children){
        if(!shape || !shape->IsTriShape())continue;
        float radial=512.f/std::max(32.f,length);
        shape->local.rotate.entry[0][0]=radial;
        shape->local.rotate.entry[2][2]=radial;
    }
    RE::NiUpdateData update{};root->Update(update);
}
void tick(){
    if(!ready)return;
    auto now=Clock::now();
    float dt=previous==Clock::time_point{}?0:std::clamp(std::chrono::duration<float>(now-previous).count(),0.f,.1f);
    previous=now;
    auto pc=RE::PlayerCharacter::GetSingleton();
    auto ctl=RE::PlayerControls::GetSingleton();
    auto cam=RE::PlayerCamera::GetSingleton();
    if(!pc || !ctl || !cam || !pc->currentProcess || !pc->Get3D())return;
    if(!item){ auto data=RE::TESDataHandler::GetSingleton(); if(data)item=data->LookupForm<RE::TESObjectWEAP>(0x416f,plugin); }
    if(!item)return;
    restorePlates(now);launchChunks(now);observeChunk(now);
    if(pc->GetParentCell()!=fxCell){clearFX();fxCell=pc->GetParentCell();}
    if(auto ref=renderer.get())fx.bind(ref->Get3D());
    if(ctl!=registered){ctl->RegisterHandler(new Trigger(ctl->data));registered=ctl;}
    RE::BGSObjectInstance equipped(nullptr,nullptr);
    auto eq=pc->GetEquippedItem(&equipped,{0});
    bool owns=eq && eq->object==item;
    if(owns && now>=nextMove){
        nextMove=now+std::chrono::seconds(1);
        auto ref=renderer.get();
        if(ref && ref->GetParentCell()!=pc->GetParentCell() && scriptVM)
            scriptVM->DispatchStaticCall("M7Optics","FollowOperator",nullptr,ref.get(),pc);
    }
    bool playing=gameplay() && focused();
    bool wasGated=gated;
    setGate(ctl,owns && playing);
    if(!gated && !wasGated && heat<=0 && !visible)return;
    auto first=muzzle(pc->firstPerson3D.get()),third=muzzle(pc->Get3D(false));
    bool down=gated && held;
    if(!down)latched=false;
    if(!playing || !owns || !down || overheated || !pc->GetWeaponMagicDrawn()){
        endBeam();
        if(down && !latched && !overheated && !pc->GetWeaponMagicDrawn())pc->DrawWeaponMagicHands(true);
    }
    if(playing){
        if(!active && owns && down && !latched && !overheated && pc->GetWeaponMagicDrawn() && (first||third))
            beginBeam(pc,*eq);
        if(active){
            auto cell=pc->GetParentCell();
            auto camera=cam->cameraRoot.get();
            if(!cell || !cell->GetbhkWorld() || !camera){endBeam();show(owns);return;}
            auto start=camera->world.translate;
            float yaw{}, pitch{};pc->GetEyeAngles(yaw,pitch);
            P direction{std::sin(yaw)*std::cos(pitch),std::cos(yaw)*std::cos(pitch),-std::sin(pitch)};
            if(auto view=viewCamera(camera)){
                view->ViewPointToRay(0.f,0.f,&start,&direction);
                direction.Unitize();
            }
            // Pick along the reticle, then from the emitter so close cover blocks contact.
            auto target=pickBeyondOperator(cell,start+direction*2.f,start+direction*range,pc);
            auto physical=third?third:first;
            auto origin=physical->world.translate;
            auto path=target.point-origin;
            Hit impact=target;
            if(path.Length()>2.f){
                path.Unitize();
                auto obstruction=pickBeyondOperator(cell,origin+path*1.5f,target.point+path*.25f,pc);
                if(obstruction.hit)impact=obstruction;
            }
            mine(pc,impact,origin,dt);
            place(origin,impact);emit(origin,impact,dt);
            if(impact.ref && impact.ref!=pc){
                if(auto actor=impact.ref->As<RE::Actor>()){
                    auto hp=RE::ActorValue::GetSingleton()->health;
                    float damage=std::min(damagePerSecond*dt,std::max(0.f,actor->GetActorValue(*hp)));
                    if(damage>0){actor->ModActorValue(RE::ACTOR_VALUE_MODIFIER::kDamage,*hp,-damage);actor->HandleHealthDamage(pc,damage);}
                }
            }
            idleSeconds=0; heat=std::min(100.f,heat+activeHeatRate*dt);
            if(heat>=100){overheated=true;latched=true;endBeam();}
            if(trace && now>=nextStatus){
                auto ref=renderer.get();
                auto end=ref && ref->Get3D()?ref->Get3D()->GetObjectByName(RE::BSFixedString("BeamEnd")):nullptr;
                trace<<"contact "<<activation<<" xyz "<<impact.point.x<<" "<<impact.point.y<<" "<<impact.point.z
                    <<" ref "<<(impact.ref?impact.ref->GetFormID():0)<<" hit "<<impact.hit<<" muzzle "<<origin.x<<" "<<origin.y<<" "<<origin.z
                    <<" actual "<<(end?end->world.translate.x:0)<<" "<<(end?end->world.translate.y:0)<<" "<<(end?end->world.translate.z:0)
                    <<" camera "<<start.x<<" "<<start.y<<" "<<start.z<<" direction "<<direction.x<<" "<<direction.y<<" "<<direction.z
                    <<" endpoint_error "<<(end?(end->world.translate-impact.point).Length():-1.f)<<std::endl;
            }
        }else{
            idleSeconds+=dt;
            if(overheated || idleSeconds>=.35f)heat=std::max(0.f,heat-dt*(overheated?20.f:28.f));
            if(overheated && heat<=0){overheated=false;if(trace)trace<<"vent-complete"<<std::endl;}
        }
    }
    updateResidue(playing?dt:0.f);
    if(first)vent(pc->firstPerson3D.get(),owns && overheated);
    if(third)vent(pc->Get3D(false),owns && overheated);
    show(owns && playing);
    if(trace && now>=nextStatus){nextStatus=now+std::chrono::milliseconds(250);
        trace<<"state "<<activation<<" "<<active<<" "<<heat<<" "<<overheated<<" "<<down<<" "<<playing<<" "<<bool(first)<<" "<<bool(third)<<std::endl;}
}
struct Saved { float heat; std::uint32_t locked; };
void save(const F4SE::SerializationInterface* io){Saved s{heat,overheated};io->WriteRecord('HEAT',1,&s,sizeof(s));
    for(auto [id,mask]:brokenPlates){std::uint32_t pair[]{id,mask};io->WriteRecord('SEAM',2,pair,sizeof(pair));}
}
void load(const F4SE::SerializationInterface* io){std::uint32_t type,version,length;while(io->GetNextRecordInfo(type,version,length)){
    if(type=='SEAM' && (version==1 || version==2) && length==8){std::uint32_t pair[2]{};
        if(io->ReadRecordData(pair,sizeof(pair))!=sizeof(pair))continue;
        unsigned mask=pair[1];
        if(version==1){if(mask>capacity)continue;mask=(1u<<mask)-1;}
        if(mask && mask<=allPlates)
            if(auto id=io->ResolveFormID(pair[0]))brokenPlates[*id]=mask;
        continue;
    }
    Saved s{};if(type=='HEAT' && version==1 && length==sizeof(s) && io->ReadRecordData(s)==sizeof(s) && std::isfinite(s.heat)){
        heat=std::clamp(s.heat,0.f,100.f);overheated=s.locked && heat>0;
    }
}}
void reset(const F4SE::SerializationInterface*){heat=0;overheated=false;latched=false;stopCut();clearFX();brokenPlates.clear();kicks.clear();observedChunk={};nextRestore={};}
void message(F4SE::MessagingInterface::Message* m){
    switch(m->type){
    case F4SE::MessagingInterface::kPostPostLoad:initHUD();break;
    case F4SE::MessagingInterface::kPreLoadGame:
        for(auto [id,mask]:brokenPlates)applyPlates(RE::TESForm::GetFormByID<RE::TESObjectREFR>(id),0);
        endBeam();clearFX();setGate(RE::PlayerControls::GetSingleton(),false);show(false);ready=false;previous={};break;
    case F4SE::MessagingInterface::kPostLoadGame:
    case F4SE::MessagingInterface::kNewGame:
    case F4SE::MessagingInterface::kGameDataReady:ready=true;previous={};held=false;latched=false;break;
    }
}
}
F4SE_PLUGIN_VERSION=[]() noexcept {F4SE::PluginVersionData d{};d.PluginVersion({1,0,0,0});d.PluginName("M7SeamCutter");d.AuthorName("UPT");d.UsesAddressLibraryAE(true);d.IsLayoutDependentAE(true);d.CompatibleVersions({REL::Version{1,11,240,0}});return d;}();
F4SE_PLUGIN_LOAD(const F4SE::LoadInterface* f4se){
    if(f4se->IsEditor() || f4se->RuntimeVersion()!=REL::Version{1,11,240,0})return false;
    F4SE::Init(f4se,F4SE::InitInfo{.hook=false});
    if(std::filesystem::exists("Data/F4SE/Plugins/M7SeamCutter.trace"))trace.open("Data/F4SE/Plugins/M7SeamCutter.log");
    auto io=F4SE::GetSerializationInterface();
    io->SetUniqueID('M7SC');io->SetSaveCallback(save);io->SetLoadCallback(load);io->SetRevertCallback(reset);
    if(!F4SE::GetPapyrusInterface()->Register(registerAPI))return false;
    if(!F4SE::GetMessagingInterface()->RegisterListener(message))return false;
    F4SE::GetTaskInterface()->AddTaskPermanent(tick);
    return true;
}
