#include <F4SE/F4SE.h>
#include <RE/Fallout.h>
#include <RE/B/BSEffectShaderMaterial.h>
#include "surface_fall.h"
#include <RE/T/TESImageSpace.h>
#include "lake_current.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <string>
#include <numbers>

namespace {
using Clock = std::chrono::steady_clock;
constexpr std::array names{"Night panorama","Dawn panorama","Day panorama","Dusk panorama",
                           "Squall panorama","Afterglow panorama","Drifting mist 1","Drifting mist 2",
                           "Polar arc","Outer folded veil","Low scud 1","Low scud 2"};
struct Layer {
    RE::NiPointer<RE::BSGeometry> geometry;
    RE::NiPointer<RE::BSShaderProperty> shader;
};
std::array<Layer,names.size()> layers;
RE::NiPointer<RE::NiAVObject> bound;
RE::TESWeather* weather = nullptr;
RE::TESWeather* squall = nullptr;
RE::TESWeather* afterglow = nullptr;
RE::TESGlobal* front = nullptr;
RE::TESGlobal* flash = nullptr;
RE::TESGlobal* strikeX = nullptr;
RE::TESGlobal* strikeY = nullptr;
std::array<Layer,32> cloudLobes{};
bool wasLit=false;
bool owned(const RE::TESWeather* w) {return w && (w==weather || w==squall || w==afterglow);}
RE::TESWorldSpace* haven = nullptr;
RE::TESObjectCELL* fallLab = nullptr;
bool inHaven = false;
bool ready = false;
std::ofstream trace;
Clock::time_point nextTick{}, nextTrace{};

float ease(float x) {
    x=std::clamp(x,0.f,1.f);
    return x*x*(3.f-2.f*x);
}
std::array<float,4> weights(float h) {
    // At most two panoramas contribute. Midnight wraps through the same night layer.
    float dawn=ease((h-4.45f)/1.85f), day=ease((h-6.30f)/2.30f);
    float dusk=ease((h-16.6f)/2.05f), night=ease((h-18.65f)/2.65f);
    return {1-dawn+night,dawn-day,day-dusk,dusk-night};
}
float frontAt(int day, float hour) {
    auto pass=[hour](float begin,float end) {
        return ease((hour-begin)/.95f)*ease((end-hour)/1.10f);
    };
    switch(day%5) {
    case 0: return pass(8.4f,12.2f)-pass(14.2f,18.2f);
    case 1: return -pass(11.6f,15.4f);
    case 3: return pass(13.8f,17.8f);
    case 4: return pass(13.4f,17.3f)-pass(6.3f,9.5f);
    default:return 0;
    }
}
void clear() {
    layers={};cloudLobes={};wasLit=false;
    bound.reset();
}
bool findLayer(RE::NiAVObject* root,const char* name,Layer& layer) {
    auto* node=root->GetObjectByName(RE::BSFixedString(name));
    auto* geometry=node?node->IsGeometry():nullptr;
    if(!geometry)return false;
    auto* shader=netimmerse_cast<RE::BSShaderProperty*>(geometry->properties[1].get());
    if(!shader || !shader->material || shader->material->GetType()!=RE::BSShaderMaterial::Type::kEffect)return false;
    layer.geometry.reset(geometry);layer.shader.reset(shader);
    return true;
}
bool bind(RE::NiAVObject* root) {
    std::array<Layer,names.size()> found{};
    for(size_t i=0;i<names.size();++i)
        if(!findLayer(root,names[i],found[i]))return false;
    for(size_t i=0;i<cloudLobes.size();++i) {
        auto name=std::string(i<16?"Squall":"Afterglow")+" charge "+std::to_string((i/8)%2)+" "+std::to_string(i%8);
        if(!findLayer(root,name.c_str(),cloudLobes[i]))return false;
        cloudLobes[i].shader->SetMaterial(cloudLobes[i].shader->material,true);
        cloudLobes[i].geometry->SetAppCulled(true);
    }
    for(auto& layer:found)layer.shader->SetMaterial(layer.shader->material,true);
    layers=std::move(found);
    bound.reset(root);
    return true;
}
void illuminateBank(RE::PlayerCharacter& player,float frontValue) {
    int color=flash?static_cast<int>(flash->value):0;
    bool lit=color>=1 && color<=3 && strikeX && strikeY;
    if(!lit && !wasLit)return;
    const auto position=player.GetPosition();
    const float dx=strikeX?strikeX->value-position.x:0;
    const float dy=strikeY?strikeY->value-position.y:0;
    const float bearing=std::atan2(dx,dy);
    const float high=ease((std::atan2(5100.f-position.z,std::max(1.f,std::hypot(dx,dy)))*180.f/std::numbers::pi_v<float>-26.f)/31.f);
    constexpr std::array<RE::NiColor,3> tint{{{.82f,.92f,1.f},{1.f,.82f,1.f},{1.f,.90f,.71f}}};
    for(size_t i=0;i<cloudLobes.size();++i){
        auto& layer=cloudLobes[i];
        float w=0;
        if(lit && ((i>=16)==(frontValue<0))) {
            const float delta=std::remainder(bearing-float(i%8)*std::numbers::pi_v<float>/4.f,2.f*std::numbers::pi_v<float>);
            const float horizontal=ease(1.f-std::abs(delta)/(std::numbers::pi_v<float>/4.f));
            w=.9f*horizontal*((i/8)%2?high:1.f-high);
        }
        layer.geometry->SetAppCulled(w<.001f);
        if(w>=.001f){
            auto* m=static_cast<RE::BSEffectShaderMaterial*>(layer.shader->material);
            const auto& c=tint[color-1];
            m->baseColor.r=c.r;m->baseColor.g=c.g;m->baseColor.b=c.b;m->baseColor.a=w;
            m->baseColorScale=1.5f;
            layer.shader->SetMaterialAlpha(w);
        }
    }
    wasLit=lit;
}
void tick() {
    auto now=Clock::now();
    if(!ready)return;
    auto* sky=RE::Sky::GetSingleton();
    auto* player=RE::PlayerCharacter::GetSingleton();
    auto* cell=player?player->GetParentCell():nullptr;
    bool lab=fallLab && cell==fallLab;
    bool inside=lab || (haven && cell && cell->IsExterior() && cell->worldSpace==haven);
    if(inside && !lab && RE::UI::GetSingleton() && !RE::UI::GetSingleton()->menuMode)
        LakeCurrent::tick(*player,haven->GetFormID() & 0xff000000u,now,front?front->value:0.f);
    else if((!inside || lab) && (!Shoals::schools.empty() || !LakeCurrent::plants.empty() || !LakeCurrent::floaters.empty() || !PondMotion::colonies.empty() || !LakeCurrent::springs.empty() || LakeCurrent::strength>0.f))LakeCurrent::reset();
    if(inside && sky && RE::UI::GetSingleton() && !RE::UI::GetSingleton()->menuMode){
        float hour=sky->currentGameHour,pressure=front?front->value:0;
        SurfaceFall::tick(*player,*cell,(hour>=19.35f || hour<5.65f || std::abs(pressure)>.30f),lab,pressure);
    }else if(!inside && inHaven)SurfaceFall::reset();
    if(now<nextTick)return;
    nextTick=now+std::chrono::milliseconds(80);
    if(!inside && inHaven && sky && owned(sky->overrideWeather))
        sky->ReleaseWeatherOverride();
    inHaven=inside;
    const float hour=sky?sky->currentGameHour:0;
    if(!std::isfinite(hour))return;
    auto* cal=RE::Calendar::GetSingleton();
    int day=(cal && cal->gameDaysPassed)?static_cast<int>(std::floor(cal->gameDaysPassed->value)):0;
    float signedFront=inside?frontAt(day,hour):0;
    if(front)front->value=signedFront;
    float strength=std::abs(signedFront);
    auto* preferred=strength>.40f?(signedFront>0?squall:afterglow):weather;
    // Empty exterior grids can select Fallout's generic fallback instead of a
    // region weather. Only correct that fallback, inside this exact world.
    if(inside && preferred && sky && sky->currentWeather && !owned(sky->currentWeather)
        && (sky->currentWeather==sky->defaultWeather || sky->currentWeather->GetFormID()==0x15e)
        && (!sky->overrideWeather || owned(sky->overrideWeather)))
        sky->ForceWeather(preferred,true);
    if(!inside || !weather || !sky || !owned(sky->currentWeather) || !sky->auroraRoot) {
        if(bound)clear();
        nextTick=now+std::chrono::milliseconds(420);
        return;
    }
    static const RE::BSFixedString modelName("Safe Haven Cycle");
    auto* root=sky->auroraRoot->GetObjectByName(modelName);
    if(!root) {clear();return;}
    if(root!=bound.get() && !bind(root)) {clear();return;}
    auto w=weights(hour);
    float dry=1-strength;
    float mist=dry*(.15f*w[0]+.41f*w[1]+.035f*w[2]+.10f*w[3])+.25f*strength;
    std::array<float,names.size()> alpha{.88f*w[0]*dry,.66f*w[1]*dry,.55f*w[2]*dry,.74f*w[3]*dry,
        .93f*std::max(0.f,signedFront),.92f*std::max(0.f,-signedFront),
        mist,.67f*mist,.70f*w[0]*dry,.41f*w[0]*dry,.23f*strength,.16f*strength};
    std::array<float,6> envelope{w[0]*dry,w[1]*dry,w[2]*dry,w[3]*dry,std::max(0.f,signedFront),std::max(0.f,-signedFront)};
    constexpr std::array exposure{.80f,.85f,.82f,.92f,.85f,.85f};
    // Convert desired contributions into source-over alpha, near layer first.
    float transmission=1;
    for(int i=5;i>=0;--i) {
        float contribution=alpha[i];
        alpha[i]=contribution/transmission;
        transmission-=contribution;
    }
    for(size_t i=0;i<layers.size();++i) {
        auto* material=static_cast<RE::BSEffectShaderMaterial*>(layers[i].shader->material);
        if(i<envelope.size())material->baseColorScale=exposure[i]*std::sqrt(envelope[i])*(1.f+(flash && i>=4 ? .13f*std::clamp(flash->value,0.f,1.f):0.f));
        layers[i].shader->SetMaterialAlpha(alpha[i]);
        material->baseColor.a=alpha[i];
        layers[i].geometry->SetAppCulled(alpha[i]<=0.f);
    }
    illuminateBank(*player,signedFront);
    if(trace.is_open() && now>=nextTrace) {
        nextTrace=now+std::chrono::milliseconds(500);
        trace<<hour<<','<<day<<','<<signedFront;
        for(auto& layer:layers)trace<<','<<layer.shader->QMaterialAlpha();
        trace<<','<<LakeCurrent::strength<<','<<(LakeCurrent::lake?LakeCurrent::lake->data.normalMagnitude:0.f)<<','<<LakeCurrent::plants.size()<<','<<LakeCurrent::springs.size()<<','<<LakeCurrent::floaters.size()<<','<<LakeCurrent::deflected<<','<<LakeCurrent::leastOutward<<','<<LakeCurrent::driftRange;
        PondMotion::trace(trace,false); trace<<'\n'<<std::flush;
    }
}
void message(F4SE::MessagingInterface::Message* msg) {
    switch(msg->type) {
    case F4SE::MessagingInterface::kPreLoadGame:
        LakeCurrent::reset();LakeCurrent::bindWater(nullptr);ready=false;inHaven=false;clear();SurfaceFall::reset();break;
    case F4SE::MessagingInterface::kGameDataReady:
    case F4SE::MessagingInterface::kPostLoadGame:
    case F4SE::MessagingInterface::kNewGame: {
        clear();
        auto* data=RE::TESDataHandler::GetSingleton();
        LakeCurrent::bindWater(data?data->LookupForm<RE::TESWaterForm>(0xd469,"000UPTFINAL.esp"):nullptr);
        // Older lake records use UnderwaterClearIS, whose negative focus distance
        // blurs the scales on fish directly in front of the player.
        if (auto* lake=LakeCurrent::lake; lake && lake->imageSpace && lake->imageSpace->GetFormID()==0x197c5a) {
            if (auto* clear=data->LookupForm<RE::TESImageSpace>(0x1bbe33,"Fallout4.esm")) lake->imageSpace=clear;
        }
        weather=data?data->LookupForm<RE::TESWeather>(0x40ac,"000UPTFINAL.esp"):nullptr;
        squall=data?data->LookupForm<RE::TESWeather>(0x40ad,"000UPTFINAL.esp"):nullptr;
        afterglow=data?data->LookupForm<RE::TESWeather>(0x40ae,"000UPTFINAL.esp"):nullptr;
        strikeX=data?data->LookupForm<RE::TESGlobal>(0x409d,"000UPTFINAL.esp"):nullptr;
        strikeY=data?data->LookupForm<RE::TESGlobal>(0x409e,"000UPTFINAL.esp"):nullptr;
        flash=data?data->LookupForm<RE::TESGlobal>(0x409c,"000UPTFINAL.esp"):nullptr;
        front=data?data->LookupForm<RE::TESGlobal>(0x409b,"000UPTFINAL.esp"):nullptr;
        haven=data?data->LookupForm<RE::TESWorldSpace>(0xf99,"000UPTFINAL.esp"):nullptr;
        fallLab=data?data->LookupForm<RE::TESObjectCELL>(0x4085,"000UPTFINAL.esp"):nullptr;
        ready=weather && haven && squall && afterglow && front;
        if(!trace.is_open() && std::filesystem::exists("Data/F4SE/Plugins/SafeHavenSkyProbe.flag")) {
            trace.open("Data/F4SE/Plugins/SafeHavenSkyProbe.csv");
            trace<<"hour,calendarDay,front,night,dawn,day,dusk,squall,afterglow,mist1,mist2,curtain1,curtain2,scud1,scud2,lakeStrength,lakeNormal,lakeActive,springs,floaters,bent,leastOutward,driftRange";
            PondMotion::trace(trace,true); trace<<'\n';
        }
        break;
    }
    }
}
}
F4SE_PLUGIN_VERSION=[]() noexcept {
    F4SE::PluginVersionData d{}; d.PluginVersion({1,4,0,0});
    d.PluginName("SafeHavenSky"); d.AuthorName("Safe Haven");
    d.UsesAddressLibraryAE(true); d.IsLayoutDependentAE(true);
    d.CompatibleVersions({REL::Version{1,11,240,0}}); return d;
}();
F4SE_PLUGIN_LOAD(const F4SE::LoadInterface* f4se) {
    if(f4se->IsEditor() || f4se->RuntimeVersion()!=REL::Version{1,11,240,0})return false;
    F4SE::Init(f4se,F4SE::InitInfo{.hook=false});
    if(!F4SE::GetMessagingInterface()->RegisterListener(message))return false;
    F4SE::GetTaskInterface()->AddTaskPermanent(tick);
    return true;
}

