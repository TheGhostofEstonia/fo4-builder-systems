#include "scenery.h"
#include "wind_field.h"
#include "touchdown.h"
#include "water_surface.h"
#include <RE/Fallout.h>
#include <Windows.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <fstream>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace scenery {
namespace {
using Clock=std::chrono::steady_clock;
enum class Kind { Cherry, Current, Gust, Plant };
enum class Part { Bough, Spray, Spruce, Grass, Flower, Stem };
enum class Pose { Natural, Still, Strong };

struct Pivot{
    RE::NiAVObject* node;
    RE::NiTransform bind;
    Part part;
    float amplitude;
    float phase;
};
struct Placement{
    RE::NiPointer<RE::TESObjectREFR> ref;
    RE::NiPointer<RE::NiAVObject> root;
    std::vector<RE::NiPointer<RE::NiTimeController>> tracks;
    std::vector<Pivot> pivots;
    std::vector<touchdown::Ring> rings;
    Kind kind{};
    unsigned seen{};
    float interval{},next{},lastTrackTime{-1};
    int lastBurst{-1};
    void release(){
        touchdown::release(rings);
        for(auto& pivot:pivots)pivot.node->local=pivot.bind;
        // Restore the original single-controller links before releasing the loaded root.
        for(auto& track:tracks)
            if(track->target && !track->target->controllers)track->target->controllers=track;
        pivots.clear();tracks.clear();root.reset();lastTrackTime=-1;lastBurst=-1;
    }
};
std::unordered_map<std::uint32_t,Placement> placed;
RE::NiPointer<RE::TESObjectREFR> riverSurfaceRef;
RE::NiPointer<RE::NiAVObject> riverSurfaceRoot;
Clock::time_point nextStep{},lastStep{},nextProbe{};
float elapsed=0,nextScan=0;
unsigned scan=0,visit=0;
bool diagnostics=false;
Pose pose=Pose::Natural;
touchdown::Pose ripplePose=touchdown::Pose::Natural;
std::ofstream csv;

unsigned hash(const char* text){
    unsigned v=2166136261u;
    while(*text)v=(v^static_cast<unsigned char>(*text++))*16777619u;
    return v;
}
void bind(Placement& obj,RE::NiAVObject* root){
    obj.release();obj.root.reset(root);
    if(!root)return;
    RE::BSVisit::TraverseScenegraphObjects(root,[&](RE::NiAVObject* node){
        auto* track=node->controllers.get();
        if(track && obj.kind!=Kind::Plant && !track->next && track->target==node && track->IsTransformController()){
            // Owning this link prevents vanilla update traversals rewinding the pose.
            obj.tracks.emplace_back(track);node->controllers.reset();track->Start(0.f);
        }
        std::string_view name=node->name.c_str()?node->name.c_str():"";
        const auto add=[&](Part kind,float amplitude){
            auto rest=node->local;
            // Cherry controllers animate rotation about their identity bind orientation.
            if(obj.kind==Kind::Cherry)rest.rotate.MakeIdentity();
            obj.pivots.push_back({node,rest,kind,amplitude,float(hash(name.data())%1000)*.00628318f});
        };
        if(obj.kind==Kind::Cherry){
            if(name.starts_with("Bough") && track)add(Part::Bough,3.8f);
            else if(name.starts_with("Spray") && track)add(Part::Spray,3.0f);
        }else if(obj.kind==Kind::Plant){
            if(name=="WindSpruceLower")add(Part::Spruce,2.1f);
            else if(name=="WindSpruceMiddle")add(Part::Spruce,3.3f);
            else if(name=="WindSpruceUpper")add(Part::Spruce,4.7f);
            else if(name.starts_with("WindGrass") && node->IsNode())add(Part::Grass,6.6f);
            else if(name.starts_with("WindFlower") && node->IsNode())add(Part::Flower,4.7f);
            else if(name.starts_with("WindStem") && node->IsNode())add(Part::Stem,7.f);
        }
        return RE::BSVisitControl::kContinue;
    });
    if(obj.kind==Kind::Current || obj.kind==Kind::Gust)
        touchdown::bind(obj.rings,*root,obj.tracks);
}
void discover(RE::TESObjectCELL& cell,const RE::NiPoint3& player){
    ++scan;
    const unsigned owner=cell.GetFormID()&0xff000000u;
    RE::TESObjectREFR* surface=nullptr;
    cell.ForEachReference([&](RE::TESObjectREFR* r){
        if(!r)return RE::BSContainer::ForEachResult::kContinue;
        auto* base=r->GetObjectReference();
        if(!base || (base->GetFormID()&0xff000000u)!=owner)return RE::BSContainer::ForEachResult::kContinue;
        const auto b=base->GetFormID()&0xffffffu;
        if(b==0x3711 && (r->GetFormID()&0xffffffu)==0x398d){
            surface=r;
            return RE::BSContainer::ForEachResult::kContinue;
        }
        Kind kind;
        if(b==0x36a4)kind=Kind::Cherry;
        else if((b>=0x36a5 && b<=0x36b4))kind=Kind::Current;
        else if((b>=0x36b5 && b<=0x36b8))kind=Kind::Gust;
        else if((b>=0x36b9 && b<=0x3710))kind=Kind::Plant;
        else return RE::BSContainer::ForEachResult::kContinue;
        auto& obj=placed[r->GetFormID()];obj.kind=kind;obj.ref.reset(r);obj.seen=scan;
        const auto distance=(r->GetPosition()-player).SqrLength();
        // Close foliage and every filmed water reach get full update rate.
        // Distant rear-bank trees and small plants share the same sampled field at a lower rate.
        obj.interval=kind!=Kind::Plant || distance<1900.f*1900.f?0.f:
                     distance<3500.f*3500.f?.064f:.118f;
        return RE::BSContainer::ForEachResult::kContinue;
    });
    riverSurfaceRef.reset(surface);
    for(auto it=placed.begin();it!=placed.end();){
        if(it->second.seen==scan){++it;continue;}
        it->second.release();it=placed.erase(it);
    }
}
RE::NiMatrix3 storedRotation(const RE::NiPoint3& a,float angle){
    // NetImmerse stores the three physical basis vectors as rows.
    const float s=std::sin(angle),c=std::cos(angle),d=1.f-c;
    const float x=a.x,y=a.y,z=a.z;
    return {c+x*x*d,x*y*d+z*s,x*z*d-y*s,0,
            y*x*d-z*s,c+y*y*d,y*z*d+x*s,0,
            z*x*d+y*s,z*y*d-x*s,c+z*z*d,0};
}
void drivePivot(const Pivot& pivot,const gardenWind::Sample& wind,bool hold,float offset){
    auto* n=pivot.node;
    const RE::NiPoint3 direction{gardenWind::east,gardenWind::north,0};
    const RE::NiPoint3 axis{-gardenWind::north,gardenWind::east,0};
    const auto& parent=n->parent->world.rotate;
    const float ripple=hold?0.f:.035f*std::sin(elapsed*1.74f+pivot.phase+offset)*(1.f-.7f*wind.gust);
    const float amount=(wind.strength+ripple)*pivot.amplitude;
    if(pivot.part==Part::Grass || pivot.part==Part::Flower){
        n->local.translate=pivot.bind.translate+(parent*direction)*amount;
    }else{
        const bool authored=pivot.part==Part::Bough || pivot.part==Part::Spray;
        // In natural play the existing cherry keyframes provide secondary flutter.
        const auto base=authored && !hold?n->local.rotate:pivot.bind.rotate;
        n->local.rotate=base*storedRotation(parent*axis,amount*.0174532925f);
    }
}
void initializeProbe(){
    ++visit;
    diagnostics=bool(std::ifstream("Data/F4SE/Plugins/MoonGardenWindProbe.flag"));
    if(!diagnostics || csv.is_open())return;
    csv.open("Data/F4SE/Plugins/MoonGardenWind.csv",std::ios::trunc);
    csv<<"visit,uptimeMs,gardenSeconds,gustEvent,gustEnvelope,windStrength,dirX,dirY,burstSeconds,mode,cherries,currents,gustReaches,plants,sprucePivots,grassPivots,flowerPivots,rootsUpdated,updateMicroseconds,burstNativeSample,burstInstancePhase,ringCount,activeRings,currentRingClock,currentRingRadius,currentRingAlpha,gustRingClock,gustRingRadius,gustRingAlpha,waterFlowLayers,waterMirrorU,waterGlintsU,gustRingDrawScale,gustRingWorldBound,gustRingNodeCulled,gustRingGeometryCulled,ripplePose\n";
}
void samplePose(){
    std::ifstream input("Data/F4SE/Plugins/MoonGardenWindPose.txt");
    std::string value;input>>value;
    pose=value=="still"?Pose::Still:value=="strong"?Pose::Strong:Pose::Natural;
    std::ifstream ripple("Data/F4SE/Plugins/MoonGardenRipplePose.txt");
    value.clear();ripple>>value;
    ripplePose=value=="show"?touchdown::Pose::Show:value=="hide"?touchdown::Pose::Hide:touchdown::Pose::Natural;
}
void sampleBurst(RE::NiTimeController& controller,RE::NiUpdateData& update){
    // A placed model may receive an engine-generated controller phase. A finite
    // release must instead evaluate the NIF's interpolator at the event's exact age.
    constexpr unsigned managerControlled=0x20,computeScaledTime=0x40,forceUpdate=0x80;
    const auto flags=controller.flags.flags;
    controller.flags.flags=(flags & ~(managerControlled|computeScaledTime))|forceUpdate;
    controller.scaledTime=std::clamp(update.time,controller.loKeyTime,controller.hiKeyTime);
    controller.Update(update);
    controller.flags.flags=flags;
}
}

void pause(){lastStep={};}
void reset(){
    waterSurface::bind(nullptr);
    riverSurfaceRoot.reset();riverSurfaceRef.reset();
    for(auto& [id,obj]:placed)obj.release();
    placed.clear();nextStep={};lastStep={};nextProbe={};
    elapsed=0;nextScan=0;scan=0;pose=Pose::Natural;ripplePose=touchdown::Pose::Natural;diagnostics=false;
}
std::size_t controllerCount(std::uint32_t localReference){
    for(const auto& [id,obj]:placed)if((id&0xffffffu)==localReference)return obj.tracks.size();
    return 0;
}
void advance(RE::TESObjectCELL& cell,const RE::NiPoint3& player,Clock::time_point now){
    if(now<nextStep)return;
    const auto began=Clock::now();
    if(lastStep!=Clock::time_point{})elapsed+=std::min(.2f,std::chrono::duration<float>(now-lastStep).count());
    lastStep=now;nextStep=now+std::chrono::milliseconds(30);
    if(!scan)initializeProbe();
    if(elapsed>=nextScan){discover(cell,player);nextScan=elapsed+1.25f;}
    auto* surface=riverSurfaceRef?riverSurfaceRef->Get3D():nullptr;
    if(surface!=riverSurfaceRoot.get()){
        waterSurface::bind(surface);
        riverSurfaceRoot.reset(surface);
    }
    waterSurface::advance(elapsed);
    const bool trace=diagnostics && now>=nextProbe;
    if(trace){samplePose();nextProbe=now+std::chrono::milliseconds(200);}
    auto field=gardenWind::at(elapsed);
    const bool hold=pose!=Pose::Natural;
    if(hold)field.strength=pose==Pose::Strong?1.f:0.f;
    std::array<unsigned,4> refs{};unsigned spruce=0,grass=0,flowers=0,updated=0;
    for(auto& [id,obj]:placed){
        auto* root=obj.ref->Get3D();
        if(obj.root.get()!=root)bind(obj,root);
        if(!root)continue;
        if(trace){
            ++refs[static_cast<std::size_t>(obj.kind)];
            for(const auto& p:obj.pivots){
                spruce+=p.part==Part::Spruce;grass+=p.part==Part::Grass;
                flowers+=p.part==Part::Flower || p.part==Part::Stem;
            }
        }
        if((obj.pivots.empty() && obj.tracks.empty()) || elapsed<obj.next)continue;
        obj.next=elapsed+obj.interval;
        RE::NiUpdateData update{};update.time=elapsed;
        if(obj.kind==Kind::Cherry)update.time+=float(id&15u)*.57f;
        const bool ringStudy=diagnostics && (id&0xffffffu)==0x37bdu;
        if(obj.kind==Kind::Gust){
            // CLAMP clips are authored at invisible scale at both ends.
            if(field.burstSeconds<0 && obj.lastTrackTime==0 && !ringStudy)continue;
            update.time=std::max(0.f,field.burstSeconds);
            if(obj.lastBurst!=field.event || update.time<obj.lastTrackTime){
                for(auto& track:obj.tracks)track->Start(0.f);
                obj.lastBurst=field.event;
            }
        }
        for(auto& track:obj.tracks){
            if(obj.kind==Kind::Gust)sampleBurst(*track,update);
            else track->Update(update);
        }
        for(auto& ring:obj.rings)touchdown::update(ring,obj.kind==Kind::Current,
                                                  ringStudy?ripplePose:touchdown::Pose::Natural);
        obj.lastTrackTime=update.time;
        for(const auto& p:obj.pivots)drivePivot(p,field,hold,float(id&31u)*.14f);
        update.flags=1;root->UpdateDownwardPass(update,0);++updated;
    }
    if(trace && csv){
        const auto focus=placed.find((cell.GetFormID()&0xff000000u)|0x37bdu);
        const RE::NiTimeController* burst=focus!=placed.end() && !focus->second.tracks.empty()?focus->second.tracks.front().get():nullptr;
        const auto west=placed.find((cell.GetFormID()&0xff000000u)|0x37aeu);
        const auto ordinaryRing=west==placed.end()?touchdown::Witness{}:touchdown::witness(west->second.rings);
        const auto gustRing=focus==placed.end()?touchdown::Witness{}:touchdown::witness(focus->second.rings);
        unsigned ringCount=0,activeRings=0;
        for(const auto& [id,obj]:placed){
            ringCount+=static_cast<unsigned>(obj.rings.size());
            for(const auto& r:obj.rings)activeRings+=r.shown;
        }
        auto microseconds=std::chrono::duration_cast<std::chrono::microseconds>(Clock::now()-began).count();
        csv<<visit<<','<<GetTickCount64()<<','<<elapsed<<','<<field.event<<','<<field.gust<<','<<field.strength
           <<','<<gardenWind::east<<','<<gardenWind::north<<','<<field.burstSeconds<<','
           <<(pose==Pose::Natural?"natural":pose==Pose::Strong?"strong":"still");
        for(auto n:refs)csv<<','<<n;
        csv<<','<<spruce<<','<<grass<<','<<flowers<<','<<updated<<','<<microseconds
           <<','<<(burst?burst->scaledTime:-1.f)<<','<<(burst?burst->phase:0.f)
           <<','<<ringCount<<','<<activeRings<<','<<ordinaryRing.clock<<','<<ordinaryRing.radius<<','<<ordinaryRing.alpha
           <<','<<gustRing.clock<<','<<gustRing.radius<<','<<gustRing.alpha<<','<<waterSurface::activeLayers()
           <<','<<waterSurface::observedU(0)<<','<<waterSurface::observedU(1)
           <<','<<gustRing.drawScale<<','<<gustRing.drawBound<<','<<gustRing.culled<<','<<gustRing.geometryCulled
           <<','<<(ripplePose==touchdown::Pose::Show?"show":ripplePose==touchdown::Pose::Hide?"hide":"natural")<<std::endl;
    }
}
}
