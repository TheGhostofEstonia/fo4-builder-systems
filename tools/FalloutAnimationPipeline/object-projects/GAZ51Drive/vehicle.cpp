#include <F4SE/F4SE.h>
#include <RE/Fallout.h>
#include <Windows.h>
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <fstream>
#include <filesystem>
#include "driver_steering.h"
#include "drive_model.h"

namespace {
using P=RE::NiPoint3;
using Clock=std::chrono::steady_clock;
constexpr float U=69.99125f, PI=3.14159265f;
constexpr drive_model::Tuning tuning{};
constexpr float maxForwardSpeed=tuning.topSpeed;
// The truck ships in the consolidated 000UPTFINAL.esp. build_plugin.py and the
// game tests produce the standalone UPTGAZ51Drive.esp. Drive whichever is loaded.
struct Home { const char* plugin; unsigned truck,seat,climb; };
constexpr std::array<Home,3> homes{{{"000UPTFINAL.esp",0x1efb2,0x1efb3,0x40fb},{"000UPTFINAL.esp",0x40f9,0x40fa,0x40fb},{"UPTGAZ51Drive.esp",0x801,0x803,0x804}}};
constexpr std::array<const char*,4> hubs={"FrontL","FrontR","RearL","RearR"};
constexpr std::array<const char*,4> spins={"FrontLSpin","FrontRSpin","RearLSpin","RearRSpin"};
enum class Entry { idle, opening, climbing, handoff, sitting };
std::atomic_bool entryRequested{};
std::atomic_int pendingSeatTransfer{};
int transferSequence{}; // main-thread only
bool claimSeatTransfer(std::monostate,int ticket){
    return ticket>0 && pendingSeatTransfer.compare_exchange_strong(ticket,0);
}
RE::BSScript::IVirtualMachine* scriptVM{};
struct Drive {
    Entry entry{Entry::idle};
    float entryElapsed{},unsupportedTime{},landingTime{};
    bool landing{};
    P samplePosition{},bodyVelocity{};
    Clock::time_point sampledAt{};
    SteeringRig thirdPerson,firstPerson;
    bool powered{},initialized{},mounted{},driving{},passengerOpen{},toggleDown{},ownsCamera{},restoreFirst{},chase{},viewKeyDown{};
    bool exitPending{},boardingView{};
    Clock::time_point nextSeatMove{};
    RE::ObjectRefHandle savedCameraIgnore{},truckCameraIgnore{};
    float savedZoom{},savedTargetZoom{};
    float motorSpeed{},verticalSpeed{},steer{},roll{},door{},passenger{},cycle{},lastHeading{};
    P lastPosition{},velocity{};
    std::array<float,4> compression{};
    Clock::time_point last{},nextLog{};
} state;
bool ready{};
Clock::time_point nextPoll{};
bool trace=false;
std::ofstream logFile;
float approach(float x,float target,float step){return x+std::clamp(target-x,-step,step);}
bool key(int k){return (GetAsyncKeyState(k)&0x8000)!=0;}
bool focused(){DWORD pid{};GetWindowThreadProcessId(GetForegroundWindow(),&pid);return pid==GetCurrentProcessId();}
const Home* activeHome{};
const Home* home(){return activeHome;}
const Home* nearbyHome(RE::PlayerCharacter* player){
    if(!player || !player->GetParentCell())return nullptr;
    auto* data=RE::TESDataHandler::GetSingleton();
    if(!data)return nullptr;
    const Home* found=nullptr;
    float best=8192.f;
    for(const auto& h:homes){
        auto* ref=data->LookupForm<RE::TESObjectREFR>(h.truck,h.plugin);
        auto* cell=ref?ref->GetParentCell():nullptr;
        if(!cell||!ref->Get3D())continue;
        auto* pc=player->GetParentCell();
        if(cell!=pc && (!cell->IsExterior()||!pc->IsExterior()||cell->worldSpace!=pc->worldSpace))continue;
        if(activeHome==&h && (state.mounted||state.entry!=Entry::idle||state.exitPending))return &h;
        float distance=(ref->GetPosition()-player->GetPosition()).Length();
        if(distance<best){best=distance;found=&h;}
    }
    return found;
}
RE::TESObjectREFR* getRef(unsigned Home::*id){
    auto* data=RE::TESDataHandler::GetSingleton();
    const Home* h=home();
    return data&&h?data->LookupForm<RE::TESObjectREFR>(h->*id,h->plugin):nullptr;
}
void rotate(RE::NiAVObject* root,const char* name,P axis,float angle,float lift=0,bool move=false){
    auto* n=root->GetObjectByName(RE::BSFixedString(name));
    if(!n)return;
    // Store the rotated basis axes as Ni columns about the exported part's local pivot.
    const float x=axis.x,y=axis.y,z=axis.z,c=std::cos(angle),s=-std::sin(angle),t=1-c;
    auto& m=n->local.rotate.entry;
    m[0]={c+x*x*t,x*y*t-z*s,x*z*t+y*s,0};
    m[1]={y*x*t+z*s,c+y*y*t,y*z*t-x*s,0};
    m[2]={z*x*t-y*s,z*y*t+x*s,c+z*z*t,0};
    if(move)n->local.translate.z=.482f*U+lift;
    RE::NiUpdateData update{};n->Update(update);
}
// Reuse the two normal POV transitions identified by the installed DevBench adapter.
void setDriverPov(RE::PlayerCamera* camera,bool first){
    using SetPov=void(*)(RE::PlayerCamera*);
    static REL::Relocation<SetPov> setFirst{REL::ID(2248339)},setThird{REL::ID(2248347)};
    (first?setFirst:setThird)(camera);
}
// Keep the camera attached to the actor. Free camera consumes the same movement
// input as the truck and can remain detached across furniture transitions.
void releaseCamera(){
    state.firstPerson.bind(nullptr);state.thirdPerson.bind(nullptr);
    auto* camera=RE::PlayerCamera::GetSingleton();
    if(state.ownsCamera&&camera){
        if(camera->collisionIgnoredReference==state.truckCameraIgnore)
            camera->collisionIgnoredReference=state.savedCameraIgnore;
        if(camera->QCameraEquals(RE::CameraStates::k3rdPerson)||camera->QCameraEquals(RE::CameraStates::kFirstPerson))
            setDriverPov(camera,state.restoreFirst);
        auto third=camera->GetState<RE::ThirdPersonState>();
        third->targetZoomOffset=state.savedTargetZoom;
        third->currentZoomOffset=state.savedZoom;
    }
    state.ownsCamera=false;
    state.boardingView=false;
    state.viewKeyDown=false;
}
bool takeCamera(RE::TESObjectREFR* truck){
    auto* camera=RE::PlayerCamera::GetSingleton();
    if(!camera)return false;
    if(state.ownsCamera)return true;
    if(camera->QCameraEquals(RE::CameraStates::kFree))camera->ToggleFreeCameraMode(false);
    state.restoreFirst=camera->QCameraEquals(RE::CameraStates::kFirstPerson);
    state.savedCameraIgnore=camera->collisionIgnoredReference;
    state.truckCameraIgnore=truck->GetHandle();
    camera->collisionIgnoredReference=state.truckCameraIgnore;
    auto third=camera->GetState<RE::ThirdPersonState>();
    state.savedZoom=third->currentZoomOffset;
    state.savedTargetZoom=third->targetZoomOffset;
    state.ownsCamera=true;
    state.chase=false;
    return true;
}
void updateCamera(RE::TESObjectREFR* truck,bool switchView){
    auto* camera=RE::PlayerCamera::GetSingleton();
    const bool starting=!state.ownsCamera;
    if(!takeCamera(truck))return;
    if(starting||(switchView&&!state.viewKeyDown)){
        if(switchView&&!state.viewKeyDown)state.chase=!state.chase;
        setDriverPov(camera,!state.chase);
        if(state.chase){
            auto third=camera->GetState<RE::ThirdPersonState>();
            third->targetZoomOffset=third->currentZoomOffset=1.f;
        }
    }
    state.viewKeyDown=switchView;
}
bool keypad(int number,int navigationKey){
    // Windows sends the navigation virtual key for a keypad key with Num Lock off.
    return key(VK_NUMPAD0+number)||key(navigationKey);
}
void stepOutside(RE::PlayerCharacter* player,RE::TESObjectCELL* cell,P pos,const RE::NiMatrix3& rot){
    P outside=pos+rot*P{2.1f*U,.20f*U,0};
    RE::bhkPickData ground;
    ground.castQuery.m_filterData.m_collisionFilterInfo=42;
    ground.SetStartEnd(outside+P{0,0,110},outside-P{0,0,160});
    (void)cell->Pick(ground);
    if(ground.HasHit())outside.z+=112-270*ground.GetHitFraction();
    player->SetPosition(outside,true);
}
// Use Fallout's cell-aware MoveTo when the seat was saved in a different
// part of the world. The destination comes from the visible truck, even
// when the seat's old cell and its picking mesh are not loaded.
void alignParkedDoor(RE::TESObjectREFR* truck,RE::TESObjectREFR* seat,RE::bhkWorld* wrapper,
                     P position,float heading,Clock::time_point now){
    const P angle{0,0,heading};
    auto* root=seat->Get3D();
    const float refDistance=(seat->GetPosition()-position).Length();
    if(!root || refDistance>2.f*U){
        if(now<state.nextSeatMove)return;
        auto* destination=truck->GetParentCell();
        if(!destination)return;
        using Move=void(*)(RE::TESObjectREFR*,std::uint32_t*,RE::TESObjectCELL*,RE::TESWorldSpace*,const P*,const P*);
        static REL::Relocation<Move> move{REL::ID(2254251)};
        static REL::Relocation<const std::uint32_t*> invalidHandle{REL::ID(4795988)};
        auto handle=*invalidHandle;
        state.nextSeatMove=now+std::chrono::seconds(1);
        move(seat,&handle,destination,destination->IsExterior()?destination->worldSpace:nullptr,&position,&angle);
        seat->AddChange(RE::CHANGE_TYPES::kRefrMove);
        return; // Cell attachment can replace both the scene node and its body.
    }
    const float sn=std::sin(heading),cs=std::cos(heading);
    if(refDistance>1.f || std::abs(std::remainder(seat->data.angle.z-heading,2*PI))>.01f ||
       (root->world.translate-position).Length()>1.f){
        seat->SetLocationOnReference(position);
        seat->SetAngleOnReference(angle);
        seat->Update3DPosition(true);
        root=seat->Get3D();
    }
    auto* hit=root&&root->collisionObject?root->collisionObject->IsbhkNPCollisionObject():nullptr;
    if(!hit||!hit->system||!hit->system->systemInstance)return;
    auto* world=wrapper->m_worldNP.get();
    if(hit->system->systemInstance->m_world.get()!=world)return;
    RE::hknpBodyId id;hit->GetBodyId(id);
    if(id.m_value>=static_cast<unsigned>(world->m_bodyManager.m_bodies.size())||!wrapper->IsBodyAdded(id))return;
    const auto* body=hit->GetBody();
    if(!body)return;
    const auto filter=body->m_collisionFilterInfo;
    if((filter&0x7Fu)!=15u)world->SetBodyCollisionFilterInfo(id,(filter&~0x7Fu)|15u);
    RE::hkTransformf transform{};
    if(!hit->GetTransform(transform))return;
    const auto& t=transform.m_translation;
    if((P{t.x*U,t.y*U,t.z*U}-position).Length()<=1.f &&
       std::abs(transform.m_rotation[0].x-cs)<.005f && std::abs(transform.m_rotation[0].y+sn)<.005f &&
       std::abs(transform.m_rotation[2].z-1.f)<.001f)return;
    transform.m_rotation=RE::hkRotationf{{cs,-sn,0,0},{sn,cs,0,0},{0,0,1,0}};
    transform.m_translation={position.x/U,position.y/U,position.z/U,0};
    hit->SetTransform(transform);
}

// Driving moves the rigid body. Save the reference's position and orientation
// as well, so the mesh and the furniture stream back into the same location.
void storeTruckPose(RE::TESObjectREFR* truck,P position,const RE::NiMatrix3& rotation){
    P angle{};
    rotation.ToEulerAnglesXYZ(angle);
    truck->SetLocationOnReference(position);
    truck->SetAngleOnReference(angle);
    truck->AddChange(RE::CHANGE_TYPES::kRefrMove);
}
void tick(){
    const auto now=Clock::now();
    if(!ready||now<nextPoll)return;
    nextPoll=now+std::chrono::milliseconds(state.mounted||state.entry!=Entry::idle||state.cycle>0||state.door>.01f?0:100);
    auto* ui=RE::UI::GetSingleton();
    if(!ui || ui->freezeFramePause || ui->GetMenuOpen(RE::BSFixedString("LoadingMenu")) ||
       ui->GetMenuOpen(RE::BSFixedString("Console")) || ui->GetMenuOpen(RE::BSFixedString("PauseMenu"))){
        state.last=now;
        return;
    }
    auto* player=RE::PlayerCharacter::GetSingleton();
    const auto* selected=nearbyHome(player);
    if(selected!=activeHome){
        pendingSeatTransfer=0;releaseCamera();state={};activeHome=selected;
        if(selected)REX::INFO("Active GAZ-51 {:X}, driver seat {:X}",selected->truck,selected->seat);
    }
    auto* truck=getRef(&Home::truck);auto* seat=getRef(&Home::seat);
    if(!player||!truck||!seat||!player->currentProcess)return;
    auto* root=truck->Get3D();auto* cell=truck->GetParentCell();
    if(!root){pendingSeatTransfer=0;releaseCamera();state={};entryRequested=false;return;}
    auto* col=root->collisionObject ? root->collisionObject->IsbhkNPCollisionObject():nullptr;
    if(!col||!col->system||!col->system->systemInstance)return;
    auto* bodyWorld=col->system->systemInstance->m_world.get();
    // A persistent reference can be owned by the worldspace cell while its
    // collision is attached to the loaded exterior grid around the driver.
    auto sharesWorld=[&](RE::TESObjectCELL* c){
        return c&&c->GetbhkWorld()&&c->GetbhkWorld()->m_worldNP.get()==bodyWorld;
    };
    if(!sharesWorld(cell))cell=player->GetParentCell();
    if(!bodyWorld||!sharesWorld(cell))return;
    auto* wrapper=cell->GetbhkWorld();
    auto* world=wrapper->m_worldNP.get();
    if(world->m_simulationStage.underlying()!=std::to_underlying(RE::hknpWorld::SimulationStage::kDone))return;
    RE::hknpBodyId id;col->GetBodyId(id);
    if(id.m_value>=static_cast<unsigned>(world->m_bodyManager.m_bodies.size())||!wrapper->IsBodyAdded(id)||!col->GetBody())return;
    auto& d=state;
    P pos=root->world.translate;
    const float elapsed=std::max(0.f,std::chrono::duration<float>(now-d.last).count());
    const float animationDt=std::min(elapsed,.06f);
    const float dt=std::max(animationDt,.005f);
    if(!d.initialized){
        col->SetMotionType(RE::hknpMotionPropertiesId::Preset::kKeyframed);
        std::array<float,4> heights{};int hits=0;
        for(int i=0;i<4;i++){
            P top=pos+root->world.rotate.Transpose()*P{(i%2?-1.f:1.f)*1.39f*U,(i<2?-1.65f:1.65f)*U,0};
            top.z+=180;
            RE::bhkPickData pick;pick.castQuery.m_filterData.m_collisionFilterInfo=42;
            pick.SetStartEnd(top,top+P{0,0,-500});(void)cell->Pick(pick);
            if(pick.HasHit()&&pick.GetBody()!=col->GetBody())heights[hits++]=top.z-500*pick.GetHitFraction();
        }
        if(trace)REX::INFO("Parking surface {} at {}, {}, {}, {}",hits,heights[0],heights[1],heights[2],heights[3]);
        if(hits==4){
            float ground=*std::max_element(heights.begin(),heights.end());
            if(std::abs(ground-pos.z)<180 && std::abs(pos.z-ground-2.f)>0.5f){
                pos.z=ground+2.f;
                RE::hkTransformf transform{};
                if(col->GetTransform(transform)){transform.m_translation.z=pos.z/U;col->SetTransform(transform);}
                d.initialized=true;d.lastPosition=pos;d.last=now;
                truck->SetLocationOnReference(pos);truck->Update3DPosition(true);
                return; // Reacquire the collision and scene pointers after repositioning.
            }
        }
        d.initialized=true;d.lastPosition=pos;
    }
    d.last=now;
    const P renderPos=pos;
    if(d.powered){const auto& t=col->GetBody()->m_transform.m_translation;pos={t.x*U,t.y*U,t.z*U};}
    auto used=player->currentProcess->GetOccupiedFurniture().get();
    bool mounted=used.get()==seat;
    const auto sit=player->DoGetSitSleepState();
    if(d.driving&&(!mounted||sit!=RE::SIT_SLEEP_STATE::kIsSitting))d.exitPending=true;
    bool driving=mounted&&sit==RE::SIT_SLEEP_STATE::kIsSitting&&!d.exitPending;
    // Ni stores the three world basis axes consecutively, matching Havok rotation columns.
    const auto rot=root->world.rotate.Transpose();
    // The furniture origin is below the cushion. The seated animation raises
    // the pelvis to the 1.29 m bench and leaves room above the head.
    constexpr P seatOffset{.43f*U,.24f*U,.67f*U};
    const P seatPos=pos+rot*seatOffset;
    P fwd=rot*P{0,-1,0},right=rot*P{1,0,0};
    float heading=std::atan2(fwd.x,fwd.y);
    if(d.exitPending&&!mounted&&sit==RE::SIT_SLEEP_STATE::kNormal){
        if(!used)stepOutside(player,cell,pos,rot);
        d.exitPending=false;
    }
    if(!mounted&&!d.exitPending)alignParkedDoor(truck,seat,wrapper,seatPos,heading,now);
    if(entryRequested.exchange(false) && d.entry==Entry::idle && !used &&
        sit==RE::SIT_SLEEP_STATE::kNormal && (player->GetPosition()-seatPos).Length()<220.f){
        d.entry=Entry::opening;
        d.entryElapsed=0;
        if(takeCamera(truck)){
            d.boardingView=true;
            auto* camera=RE::PlayerCamera::GetSingleton();
            setDriverPov(camera,false);
            auto third=camera->GetState<RE::ThirdPersonState>();
            third->targetZoomOffset=third->currentZoomOffset=1.f;
        }
    }
    if(d.entry!=Entry::idle){
        d.entryElapsed+=elapsed*(d.entry==Entry::climbing?RE::BSTimer::QGlobalTimeMultiplier():1.f);
        const bool cancelled=(used&&!mounted)||(!mounted&&(player->GetPosition()-seatPos).Length()>220.f)
            ||(d.entry==Entry::sitting&&!mounted&&d.entryElapsed>5.f)
            ||sit==RE::SIT_SLEEP_STATE::kWantToStand;
        if(cancelled){
            pendingSeatTransfer=0;
            if(!used && (d.entry==Entry::climbing||d.entry==Entry::handoff))
                player->currentProcess->StopCurrentIdle(player,true,false);
            if(!used && sit==RE::SIT_SLEEP_STATE::kNormal && (player->GetPosition()-seatPos).Length()<U)
                stepOutside(player,cell,pos,rot);
            REX::INFO("Boarding ended before seat confirmation (phase {}, sit {}, mounted {})",int(d.entry),int(sit),mounted);
            d.entry=Entry::idle;
            releaseCamera();
        }else if(driving){
            pendingSeatTransfer=0;
            REX::INFO("Boarding confirmed by driver furniture");
            d.entry=Entry::idle;
            d.cycle=1.15f;
        }
    }
    {
        // Parked collision blocks a pedestrian. During the sit animation the
        // seated character must not push the chassis away from its own seat.
        auto info=col->GetBody()->m_collisionFilterInfo;
        auto layer=(mounted||d.exitPending||d.entry!=Entry::idle)?19u:29u;
        if((info&0x7Fu)!=layer)world->SetBodyCollisionFilterInfo(id,(info&~0x7Fu)|layer);
        if(mounted!=d.mounted){d.cycle=1.6f;d.mounted=mounted;}
    }
    if(driving&&!d.driving){
        d.lastHeading=heading;d.lastPosition=pos;d.velocity={};d.motorSpeed=0;d.verticalSpeed=0;
        d.landing=false;d.unsupportedTime=0;d.landingTime=0;d.sampledAt=now;d.samplePosition=pos;d.bodyVelocity={};

    }
    if(!driving&&d.driving){
        releaseCamera();
        if(d.powered)world->SetBodyVelocity(id,{0,0,0,0},{0,0,0,0});
        col->SetMotionType(RE::hknpMotionPropertiesId::Preset::kKeyframed);
        storeTruckPose(truck,pos,root->world.rotate);
        d.powered=false;d.cycle=1.6f;
    }
    d.driving=driving;
    d.cycle=std::max(0.f,d.cycle-animationDt);

    d.door=approach(d.door,(d.entry!=Entry::idle||d.cycle>.65f)?1.f:0.f,animationDt*2.7f);
    if(focused()&&mounted&&keypad(7,VK_HOME)&&!d.toggleDown)d.passengerOpen=!d.passengerOpen;
    d.toggleDown=keypad(7,VK_HOME);
    d.passenger=approach(d.passenger,d.passengerOpen?1.f:0.f,animationDt*2.7f);
    rotate(root,"DoorL",{0,0,1},-1.08f*d.door);rotate(root,"DoorR",{0,0,1},1.08f*d.passenger);
    auto activateSeat=[&]{
        pendingSeatTransfer=0;
        d.entry=Entry::sitting;
        d.entryElapsed=0;
        if(!seat->ActivateRef(player,nullptr,1,true,true,false)){
            d.entry=Entry::idle;
            stepOutside(player,cell,pos,rot);
            releaseCamera();
            REX::INFO("Driver furniture rejected default activation");
        }
    };
    if(d.entry==Entry::opening && d.door>=1.f){
        auto* data=RE::TESDataHandler::GetSingleton();
        const Home* h=home();
        auto* clip=data&&h?data->LookupForm<RE::TESIdleForm>(h->climb,h->plugin):nullptr;
        const P previous=player->GetPosition(),angle=player->data.angle;
        if(clip){
            player->SetPosition(seatPos,true);
            player->SetAngleOnReference(P{0,0,heading});
        }
        d.entryElapsed=0;
        if(clip&&player->currentProcess->PlayIdle(*player,clip,nullptr)){
            d.entry=Entry::climbing;
        }else{
            if(clip){player->SetPosition(previous,true);player->SetAngleOnReference(angle);}
            activateSeat();
        }
    }else if(d.entry==Entry::climbing || d.entry==Entry::handoff){
        // The entire clip is authored relative to this marker. Physics can let
        // a standing actor drop off the cushion until furniture owns the actor.
        if(!used && sit==RE::SIT_SLEEP_STATE::kNormal && (player->GetPosition()-seatPos).Length()>1.f)
            player->SetPosition(seatPos,true);
        if(d.entry==Entry::climbing && d.entryElapsed>=driver_pose::seatTime){
            // Let the seated graph supersede the held pose. Stopping the idle
            // here used to show a frame of standing back at the approach point.
            d.entry=Entry::handoff;
            d.entryElapsed=0;
            if(transferSequence==INT_MAX)transferSequence=0;
            const int ticket=++transferSequence;
            pendingSeatTransfer=ticket;
            const bool queued=scriptVM && scriptVM->DispatchStaticCall("UPTGAZ51Entry","SeatDriver",nullptr,seat,ticket);
            REX::INFO("Boarding reached seat marker, snap queued {}",queued);
            if(!queued)d.entryElapsed=1.f;
        }else if(d.entry==Entry::handoff && d.entryElapsed>=1.f){
            // A queued Papyrus call can be delayed or its snap rejected. Only
            // issue default activation if the engine has not started seating.
            pendingSeatTransfer=0;
            if(!used && sit==RE::SIT_SLEEP_STATE::kNormal){
                REX::INFO("Seat snap unconfirmed, using default furniture activation");
                player->currentProcess->StopCurrentIdle(player,true,false);
                activateSeat();
            }else{
                d.entry=Entry::sitting;
                d.entryElapsed=0;
            }
        }
    }
    int contacts=0,throttle=0,turn=0;
    float speed=0,grade=0;
    bool sliding=false;
    if(driving){
        bool input=focused()&&!ui->GetMenuOpen(RE::BSFixedString("PipboyMenu"))&&!ui->GetMenuOpen(RE::BSFixedString("DialogueMenu"));
        throttle=input?(int(key('W')||keypad(8,VK_UP))-int(key('S')||keypad(2,VK_DOWN))):0;
        turn=input?(int(key('A')||keypad(4,VK_LEFT))-int(key('D')||keypad(6,VK_RIGHT))):0;
        if(!d.powered&&throttle){
            // Global TCL disables the current cell's entire Havok step. The
            // engine toggle restores both its global flag and the current world.
            static REL::Relocation<const bool*> noCollision{REL::ID(4796317)};
            auto* playerCell=player->GetParentCell();
            if(!wrapper->m_enabled && *noCollision && playerCell && playerCell->GetbhkWorld()==wrapper){
                using ToggleCollision=void(*)(RE::TES*);
                static REL::Relocation<ToggleCollision> toggleCollision{REL::ID(2192101)};
                if(auto* tes=RE::TES::GetSingleton())toggleCollision(tes);
            }
            col->SetMotionType(RE::hknpMotionPropertiesId::Preset::kDynamic);
            d.powered=true;
        }
        // A powered body can join a sleeping Havok island again at a stop.
        // Wake the actual chassis on demand, even if the motor is already on.
        const bool asleep=!col->GetBody()->m_flags.any(RE::hknpCollisionFlags::kIsActive);
        if(d.powered&&asleep&&throttle){
            RE::bhkWorld::Activate(root,true,false,true);
            world->ActivateBody(id);
        }
        const bool brake=input&&(key(VK_SPACE)||keypad(5,VK_CLEAR));
        const drive_model::Controls controls{throttle,turn,brake};
        drive_model::Motion motion{d.motorSpeed,d.steer};
        drive_model::steering(motion,controls,dt,tuning);
        d.steer=motion.steer;
        P velocity=(pos-d.lastPosition)*(1.f/(U*dt));
        if(velocity.Length()>30.f)velocity={};
        d.velocity=d.velocity*.55f+velocity*.45f;
        speed=d.velocity.Dot(fwd);
        float rideError=0,pitch=0,bank=0;
        const P up=rot*P{0,0,1};
        const float sampleSeconds=std::chrono::duration<float>(now-d.sampledAt).count();
        if(sampleSeconds>=.04f){
            d.bodyVelocity=sampleSeconds<=.25f?(pos-d.samplePosition)*(1.f/(U*sampleSeconds)):P{};
            d.samplePosition=pos;d.sampledAt=now;
        }
        for(int i=0;i<4;i++){
            float x=(i%2?-1.f:1.f)*(i<2?.7925f:.825f),y=i<2?-1.65f:1.65f;
            P start=pos+rot*P{x*U,y*U,1.58f*U};
            P end=start-up*(1.93f*U);
            RE::bhkPickData pick;pick.castQuery.m_filterData.m_collisionFilterInfo=42;pick.SetStartEnd(start,end);(void)cell->Pick(pick);
            const bool hit=pick.HasHit()&&pick.GetBody()!=col->GetBody();
            float compression=hit?std::clamp(1.68f-1.93f*pick.GetHitFraction(),0.f,.44f):0.f;
            const float rate=std::clamp((compression-d.compression[i])/dt,-2.f,2.f);
            if(hit&&compression>0){
                contacts++;
                rideError+=1.58f-1.93f*pick.GetHitFraction();
                float force=std::clamp(98.f*compression+8.f*rate,0.f,35.f)*.25f;
                pitch+=y*force/4.f;bank+=x*force/1.5f;
            }
            d.compression[i]=compression;
            rotate(root,hubs[i],{0,0,1},i<2?d.steer:0,(compression-.10f)*U,true);
        }
        // Havok resolves the body's translation, rotation, contacts and gravity.
        // Integrate the motor in simulation-sized steps. Refeeding a finite difference of
        // interpolated render positions into the rigid body can amplify contact impulses.
        // Start from rest when waking, instead of accumulating road speed while
        // the solver is asleep. Havok processes an activation at the next step.
        if(asleep)d.motorSpeed=0;
        // Preserve the solver's linear and angular momentum through free fall and impact.
        // Require two loaded wheels and a settled vertical speed before driving out of a landing.
        if(!contacts || up.z<.35f){
            d.unsupportedTime+=animationDt;
            if(d.unsupportedTime>=.06f)d.landing=true;
            d.landingTime=0;
        }else{
            d.unsupportedTime=0;
            if(d.landing){
                if(contacts>=2 && std::abs(d.bodyVelocity.z)<2.6f)d.landingTime+=animationDt;
                else d.landingTime=0;
                if(d.landingTime>=.10f){
                    d.verticalSpeed=d.bodyVelocity.z;
                    d.motorSpeed=std::clamp(d.bodyVelocity.Dot(fwd),-3.f,maxForwardSpeed);
                    d.landing=false;
                }
            }
        }
        const bool traction=contacts>0 && up.z>=.35f && !d.landing;
        // The chassis pitch along the heading is the road grade the wheels climb.
        grade=std::clamp(fwd.z,-1.f,1.f);
        if(traction){
            motion.speed=d.motorSpeed;
            drive_model::longitudinal(motion,controls,grade,dt,tuning);
            d.motorSpeed=motion.speed;
        }
        if(traction){
            // Damp velocity toward the measured ride height. Accumulating gravity
            // here as well as in Havok produced repeated corrections at rest.
            float goal=std::clamp(7.f*rideError/contacts+.10f,-3.f,2.6f);
            d.verticalSpeed+=(goal-d.verticalSpeed)*(-std::expm1(-12.f*dt));
        }
        P horizontal{fwd.x,fwd.y,0};const float length=horizontal.Length();
        if(length>.01f)horizontal=horizontal*(1.f/length);
        P v=horizontal*d.motorSpeed;v.z=d.verticalSpeed;
        const auto turning=drive_model::yaw(d.motorSpeed,d.steer,tuning);
        sliding=contacts&&turning.sliding;
        float yaw=contacts?turning.rate:0;
        P stabilize=up.Cross(P{0,0,1})*5.f;
        if(focused()&&keypad(0,VK_INSERT)){
            d.exitPending=true;
            releaseCamera();
            player->StopInteractingQuick(true,false,true);
            return;
        }
        if(!d.boardingView || d.door<=.01f){
            if(d.boardingView){
                setDriverPov(RE::PlayerCamera::GetSingleton(),true);
                d.boardingView=false;
            }
            updateCamera(truck,input&&keypad(9,VK_PRIOR));
        }
        if(d.powered&&traction&&(!asleep||throttle))world->SetBodyVelocity(id,{v.x,v.y,v.z,0},{stabilize.x+right.x*pitch*dt+fwd.x*bank*dt,stabilize.y+right.y*pitch*dt+fwd.y*bank*dt,yaw,0});
        d.roll=std::remainder(d.roll+speed*dt/.472f,2*PI);
        for(auto name:spins)rotate(root,name,{1,0,0},d.roll);
        rotate(root,"Handwheel",{-.0873f,.7635f,.6400f},driver_pose::lock*d.steer/.49f);
        // Keep vanilla sitting/standing behavior and camera on the actual driver.
        if(d.powered && (truck->GetPosition()-pos).Length()>1.f)
            storeTruckPose(truck,pos,root->world.rotate);
        const bool seatMoved=(seat->GetPosition()-seatPos).Length()>1;
        const bool seatTurned=std::abs(std::remainder(seat->data.angle.z-heading,2*PI))>.01f;
        if(seatMoved||seatTurned){
            seat->SetLocationOnReference(seatPos);
            seat->SetAngleOnReference(P{0,0,heading});
            seat->Update3DPosition(false);
        }
        const P rider=renderPos+rot*seatOffset;
        if((player->GetPosition()-rider).Length()>1.f)player->SetPosition(rider,true);
        P view=player->data.angle;view.z+=std::remainder(heading-d.lastHeading,2*PI);
        if(std::abs(std::remainder(heading-d.lastHeading,2*PI))>.001f)player->SetAngleOnReference(view);d.lastHeading=heading;
        auto* third=player->Get3D(false);
        auto* first=player->Get3D(true);
        d.thirdPerson.apply(third,rot,renderPos,d.steer/.49f,false);
        d.firstPerson.apply(first!=third?first:nullptr,rot,renderPos,d.steer/.49f,true);
    }
    d.lastPosition=pos;
    if(trace&&now>=d.nextLog){
        d.nextLog=now+std::chrono::milliseconds(driving?12:150);
        logFile<<pos.x<<','<<pos.y<<','<<pos.z<<','<<int(sit)<<','<<mounted<<','<<driving<<','<<throttle<<','<<turn<<','<<contacts<<','<<d.steer<<','<<d.roll<<','<<d.door<<','<<d.passenger;
        for(auto c:d.compression)logFile<<','<<c;
        logFile<<','<<heading<<','<<col->GetBody()->m_motionId.m_value<<','<<player->GetPosition().z<<','<<col->GetBody()->m_flags.underlying()<<','<<col->GetBody()->m_transform.m_translation.z*U<<','<<GetTickCount64()<<','<<focused()<<','<<keypad(8,VK_UP)<<','<<player->GetAlpha()<<','<<player->is3rdPersonModelShown<<','<<RE::PlayerCamera::GetSingleton()->curPlayerVisible<<','<<RE::PlayerCamera::GetSingleton()->GetState<RE::ThirdPersonState>()->currentZoomOffset<<','<<d.motorSpeed<<','<<renderPos.x<<','<<renderPos.y<<','<<renderPos.z<<','<<d.ownsCamera<<','<<grade<<','<<sliding<<'\n'<<std::flush;
    }
}
bool requestEntry(std::monostate){
    entryRequested=true;
    return true;
}
bool registerBoarding(RE::BSScript::IVirtualMachine* vm){
    scriptVM=vm;
    vm->BindNativeMethod("UPTGAZ51Entry","ClaimSeatTransfer",claimSeatTransfer);
    vm->BindNativeMethod("UPTGAZ51Entry","RequestEntry",requestEntry);
    return true;
}
void message(F4SE::MessagingInterface::Message* m){
    switch(m->type){
    case F4SE::MessagingInterface::kPreLoadGame:pendingSeatTransfer=0;entryRequested=false;ready=false;releaseCamera();state={};break;
    case F4SE::MessagingInterface::kPostLoadGame:
    case F4SE::MessagingInterface::kNewGame:
    case F4SE::MessagingInterface::kGameDataReady:pendingSeatTransfer=0;state={};ready=true;break;
    }
}
}
F4SE_PLUGIN_VERSION=[]() noexcept {F4SE::PluginVersionData v{};v.PluginVersion({0,4,1,0});v.PluginName("UPTGAZ51Drive");v.AuthorName("UPT");v.UsesAddressLibraryAE(true);v.IsLayoutDependentAE(true);v.CompatibleVersions({REL::Version{1,11,240,0}});return v;}();
F4SE_PLUGIN_LOAD(const F4SE::LoadInterface* f4se){
    if(f4se->IsEditor()||f4se->RuntimeVersion()!=REL::Version{1,11,240,0})return false;
    F4SE::Init(f4se,F4SE::InitInfo{.hook=false});
    trace=std::filesystem::exists("Data/F4SE/Plugins/UPTGAZ51Drive.trace");
    if(trace){logFile.open("Data/F4SE/Plugins/UPTGAZ51Drive.csv");logFile<<"x,y,z,sit,mounted,drive,throttle,turn,contacts,steer,spin,door,passenger,fl,fr,rl,rr,heading,motion,playerZ,bodyFlags,bodyZ,ms,focus,num8,actorAlpha,thirdPersonVisible,cameraFade,zoom,motor,renderX,renderY,renderZ,vehicleCamera,grade,sliding\n";}
    if(!F4SE::GetPapyrusInterface()->Register(registerBoarding))return false;
    if(!F4SE::GetMessagingInterface()->RegisterListener(message))return false;
    F4SE::GetTaskInterface()->AddTaskPermanent(tick);
    return true;
}
