#include "surface_fall.h"
#include <RE/B/BSEffectShaderMaterial.h>
#include <RE/G/GridCellArray.h>
#include <RE/E/EXTERIOR_DATA.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <random>
#include <string>
#include <vector>

namespace SurfaceFall {
namespace {
using P=RE::NiPoint3;
using Clock=std::chrono::steady_clock;
constexpr P up{0,0,1};
constexpr float step=.16f;
struct Contact {
    P p{}, n{0,0,1};
    float fraction=2;
    bool water=false;
    RE::ObjectRefHandle ref{};
    unsigned id=0;
};
struct Sprite {
    RE::NiPointer<RE::BSGeometry> mesh;
    RE::NiPointer<RE::BSShaderProperty> shader;
};
enum class Motion { falling, resting, sliding, loose };
struct Flake {
    Sprite sprite;
    P begin{},end{},origin{},localPos{},localNormal{};
    Contact hit;
    float age=-1,segment=0,flight=0,rest=0,phase=0,speed=0,size=0,lifetime=0;
    Motion motion=Motion::falling;
    P velocity{};
    float motionTime=0, sample=0, adhesion=0;
};
struct Ring {Sprite sprite;P p{},n{};float age=2,radius=0;};
struct Tile {RE::NiTransform transform,inverse;float x0,y0,x1,y1,z;unsigned id;};
std::array<Flake,160> flakes;
std::array<Ring,32> rings;
unsigned nextRing=0;
std::vector<Tile> waterTiles;
std::vector<RE::TESObjectCELL*> wetCells;
RE::TESObjectCELL* space=nullptr;
RE::NiPointer<RE::NiAVObject> root;
RE::ObjectRefHandle source;
std::mt19937 rng(17011);
float random(float a,float b){return std::uniform_real_distribution<float>(a,b)(rng);}
Clock::time_point last{},nextScan{};
std::ofstream log;
float weatherFront=0;
bool laboratory=false;
struct Gust {
    float elapsed=0, quiet=5, duration=5, bearing=0, strength=0;
    bool blowing=false;
} gust;
P catchment{};
unsigned groupRemaining=0;
void record(const char* type,unsigned index,const Contact& h,float scale){
    if(log.is_open())log<<std::chrono::duration<double>(Clock::now().time_since_epoch()).count()<<','<<laboratory<<','<<weatherFront<<','<<type<<','<<index<<','<<h.id<<','<<h.p.x<<','<<h.p.y<<','<<h.p.z<<','<<h.n.x<<','<<h.n.y<<','<<h.n.z<<','<<scale<<'\n';
}
bool bindSprite(Sprite& s,const std::string& name){
    auto node=root->GetObjectByName(RE::BSFixedString(name.c_str()));
    auto geom=node?node->IsGeometry():nullptr;
    auto prop=geom?netimmerse_cast<RE::BSShaderProperty*>(geom->properties[1].get()):nullptr;
    if(!prop || !prop->material){
        if(log.is_open() && name=="Falling fleck 0")record("missingShape",0,{},node?1:0);
        return false;
    }
    s.mesh.reset(geom);s.shader.reset(prop);prop->SetMaterial(prop->material,true);
    geom->SetAppCulled(true);return true;
}
void hide(Sprite& s){if(s.mesh)s.mesh->SetAppCulled(true);}
// NetImmerse stores its basis vectors in rows. CommonLib's matrix-vector
// operator multiplies by columns, so convert at the scene-graph boundary.
RE::NiTransform transformOf(RE::NiAVObject& node){
    auto t=node.world;t.rotate=t.rotate.Transpose();return t;
}
void place(Sprite& s,const RE::NiTransform& inverse,P p,P n,float yaw,float size,float alpha){
    P along{std::cos(yaw),std::sin(yaw),0};
    P y=n.UnitCross(along),x=y.Cross(n);
    RE::NiMatrix3 rot{x.x,y.x,n.x,0,x.y,y.y,n.y,0,x.z,y.z,n.z,0};
    s.mesh->local.translate=inverse*p;
    s.mesh->local.rotate=(inverse.rotate*rot).Transpose();
    s.mesh->local.scale=size*inverse.scale;
    s.shader->SetMaterialAlpha(alpha);
    static_cast<RE::BSEffectShaderMaterial*>(s.shader->material)->baseColor.a=alpha;
    s.mesh->SetAppCulled(false);
    RE::NiUpdateData update{};s.mesh->UpdateTransformAndBounds(update);
}
void discard(){
    for(auto& f:flakes){hide(f.sprite);f=Flake{};}
    for(auto& r:rings){hide(r.sprite);r=Ring{};}
    root.reset();nextRing=0;gust={};groupRemaining=0;
}
bool attach(RE::NiAVObject* model){
    discard();root.reset(model);
    for(size_t i=0;i<flakes.size();++i)if(!bindSprite(flakes[i].sprite,"Falling fleck "+std::to_string(i))){discard();return false;}
    for(size_t i=0;i<rings.size();++i)if(!bindSprite(rings[i].sprite,"Water wave "+std::to_string(i))){discard();return false;}
    return true;
}
void scan(RE::PlayerCharacter& player,RE::TESObjectCELL& cell,bool lab){
    auto* data=RE::TESDataHandler::GetSingleton();
    auto* base=data->LookupForm<RE::BGSMovableStatic>(lab?0x4084:0x40a7,"000UPTFINAL.esp");
    auto* tes=RE::TES::GetSingleton();if(!base || !tes)return;
    waterTiles.clear();wetCells.clear();
    auto rememberCell=[](RE::TESObjectCELL* c){if(c && c->HasWater())wetCells.push_back(c);};
    if(cell.IsInterior())rememberCell(&cell);
    else if(auto g=tes->gridCells;g && g->dimension<32 && g->gridCell){
        for(unsigned i=0;i<g->dimension*g->dimension;++i)rememberCell(g->gridCell[i].cell);
    }
    auto visit=[&](RE::TESObjectREFR* r){
        auto obj=r->GetObjectReference();auto model=r->Get3D();
        if(obj==base && model)source=r->GetHandle();
        auto a=obj?obj->As<RE::TESObjectACTI>():nullptr;
        if(a && a->waterForm && model){
            const auto& b=a->boundData;
            // Rectangular FO4 water activators include Water1024 and its scaled variants.
            // Nonplanar volumes are handled only by their actual Havok water hits.
            if(b.boundMin.z==b.boundMax.z && b.boundMax.x>b.boundMin.x && b.boundMax.y>b.boundMin.y){
                auto t=transformOf(*model);
                waterTiles.push_back({t,t.Invert(),float(b.boundMin.x),float(b.boundMin.y),float(b.boundMax.x),float(b.boundMax.y),float(b.boundMin.z),r->GetFormID()});
            }
        }
        return RE::BSContainer::ForEachResult::kContinue;
    };
    if(cell.IsInterior())cell.ForEachReferenceInRange(player.GetPosition(),6500,visit);
    else tes->ForEachReferenceInRange(&player,6500,visit);
    if(log.is_open()){
        Contact h;auto ref=source.get();h.id=ref?ref->GetFormID():0;
        if(ref)h.p=ref->GetPosition();
        record("scan",unsigned(waterTiles.size()),h,root?1:0);
    }
}
Contact cast(RE::TESObjectCELL& cell,P a,P b){
    Contact best;
    P start=a;
    const P span=b-a;
    const float length=span.Length();
    if(length<.0001f)return best;
    const P direction=span*(1.f/length);
    for(unsigned pass=0;pass<8 && (b-start).Dot(direction)>0;++pass){
        RE::bhkPickData ray;
        if(auto wrapper=cell.GetbhkWorld())ray.castWorld=wrapper->m_worldNP.get();
        ray.castQuery.m_filterData.m_collisionFilterInfo=static_cast<unsigned>(RE::COL_LAYER::kDroppingPick);
        ray.SetStartEnd(start,b);
        auto* picked=cell.Pick(ray);
        if(!ray.HasHit())break;
        P point=start+(b-start)*std::clamp(ray.GetHitFraction(),0.f,1.f);
        auto node=picked?picked:ray.GetNiAVObject();
        auto ref=node?RE::TESObjectREFR::FindReferenceFor3D(node):nullptr;
        auto body=ray.GetBody();
        int layer=body?int(body->m_collisionFilterInfo&127):0;
        int shapeLayer=int(ray.result.hitBodyInfo.shapeCollisionFilterInfo.storage.GetCollisionLayer());
        // Unidentified, unowned helper planes are present above some interior
        // cells. They have no visible receiving surface; continue the same ray.
        // A placed water plane also has a thicker collision volume. Its sides
        // and broad bounds do not describe the rotated, visible water surface.
        const bool boundedWater=ref && std::any_of(waterTiles.begin(),waterTiles.end(),
            [&](const Tile& tile){return tile.id==ref->GetFormID();});
        if((!ref && !node && !layer && !shapeLayer) || boundedWater || (ref && ref==RE::PlayerCharacter::GetSingleton())){
            start=point+direction*.75f;
            continue;
        }
        best.p=point;best.fraction=std::clamp((point-a).Dot(direction)/length,0.f,1.f);
        auto& n=ray.result.normal;best.n={n.x,n.y,n.z};
        if(best.n.Unitize()<.01f)best.n=up;
        if(best.n.Dot(span)>0)best.n=best.n*-1.f;
        best.water=shapeLayer==int(RE::COL_LAYER::kWater) || layer==int(RE::COL_LAYER::kWater);
        if(ref){best.id=ref->GetFormID();best.ref=ref->GetHandle();}
        break;
    }
    for(const auto& t:waterTiles){
        auto x=t.inverse*a,y=t.inverse*b;
        if(x.z<t.z || y.z>t.z || x.z-y.z<.0001f)continue;
        float f=(x.z-t.z)/(x.z-y.z);
        auto p=x+(y-x)*f;
        if(f<=best.fraction+.0001f && p.x>=t.x0 && p.x<=t.x1 && p.y>=t.y0 && p.y<=t.y1)
            best={a+(b-a)*f,t.transform.rotate*up,f,true,{},t.id};
    }
    for(auto c:wetCells){
        float z=c->waterHeight;
        if((!std::isfinite(z) || std::abs(z)>1e6f) && c->worldSpace)z=c->worldSpace->defaultWaterHeight;
        if(!std::isfinite(z) || a.z<z || b.z>z || a.z-b.z<.0001f)continue;
        float f=(a.z-z)/(a.z-b.z);auto p=a+(b-a)*f;
        if(f>best.fraction+.0001f)continue;
        if(c->IsExterior()){
            auto coord=c->GetCoordinates();
            if(!coord || coord->cellX!=std::floor(p.x/4096.f) || coord->cellY!=std::floor(p.y/4096.f))continue;
        }
        best={p,up,f,true,{},c->GetFormID()};
    }
    return best;
}
P trajectory(const Flake& f,float t){
    float a=f.phase;
    return f.origin+P{12*(std::sin(a+t*1.16f)-std::sin(a))+2.7f*t,
                      9*(std::cos(a+t*.89f)-std::cos(a))+1.8f*t,-f.speed*t};
}
void plan(Flake& f,RE::TESObjectCELL& cell){
    f.begin=trajectory(f,f.flight);f.end=trajectory(f,f.flight+step);
    f.hit=cast(cell,f.begin,f.end);
    f.segment=0;
}
void spawn(Flake& f,RE::TESObjectCELL& cell,P player,unsigned i){
    float a=random(0,6.2832f),r=(i%4?random(26,340):random(330,1050));
    P o=player+P{r*std::cos(a),r*std::sin(a),540};
    // Five nearby landings form a patch; keep distant and solitary flakes in the mix.
    if(i%4){
        if(!groupRemaining || (catchment-player).SqrLength()>700.f*700.f){
            catchment={o.x,o.y,player.z};groupRemaining=5;
        }
        --groupRemaining;
        o.x=catchment.x+random(-18,18);o.y=catchment.y+random(-18,18);
    }
    auto h=cast(cell,o,o-P{0,0,2200});
    float top=h.fraction<=1? h.p.z:player.z-150;
    f.origin={o.x,o.y,std::max(player.z-100,top)+random(28,f.age<0?320:385)};
    f.age=0;f.flight=0;f.phase=random(0,6.2832f);f.speed=random(33,63);
    f.size=random(.9f,1.65f);f.motion=Motion::falling;f.velocity={};
    f.adhesion=random(.19f,.52f);f.lifetime=random(2.4f,5.1f);plan(f,cell);
}
void updateGust(float dt){
    gust.elapsed+=dt;
    const bool storm=std::abs(weatherFront)>.30f;
    if(!gust.blowing && gust.elapsed>=gust.quiet){
        auto* sky=RE::Sky::GetSingleton();
        float wind=sky && std::isfinite(sky->windAngle)?sky->windAngle:0;
        gust.bearing=wind+random(-.52f,.52f);
        gust.duration=storm?random(5.2f,7.2f):random(6.4f,8.0f);
        gust.blowing=true;gust.elapsed=0;record("gustBegin",0,{},gust.duration);
    }
    if(!gust.blowing){gust.strength=0;return;}
    if(gust.elapsed>=gust.duration){
        gust.blowing=false;gust.elapsed=0;gust.strength=0;
        gust.quiet=storm?random(6.5f,9.5f):random(10,14);
        record("gustEnd",0,{},gust.quiet);return;
    }
    gust.strength=std::sin(3.141593f*gust.elapsed/gust.duration)*(storm?1.f:.78f);
}
void splash(Flake& f,unsigned i,bool swept){
    const auto& hit=f.hit;
    auto& ring=rings[nextRing++%rings.size()];ring.p=hit.p;ring.n=hit.n;ring.age=0;ring.radius=random(7.5f,13.5f);
    for(const auto& tile:waterTiles)if(tile.id==hit.id){
        auto p=tile.inverse*hit.p;
        float shore=std::min({p.x-tile.x0,tile.x1-p.x,p.y-tile.y0,tile.y1-p.y})*tile.transform.scale;
        ring.radius=std::clamp(shore*.95f,0.f,ring.radius);break;
    }
    record(swept?"sweptRipple":"ripple",i,hit,ring.radius);
    f.age=-1;hide(f.sprite);
}
void deposit(Flake& f,unsigned i){
    f.motion=Motion::resting;f.rest=0;f.velocity={};
    if(auto ref=f.hit.ref.get();ref && ref->Get3D()){
        auto inverse=transformOf(*ref->Get3D()).Invert();
        f.localPos=inverse*f.hit.p;f.localNormal=inverse.rotate*f.hit.n;
    }
    record("settle",i,f.hit,f.lifetime);
}
void moveLoose(Flake& f,unsigned i,RE::TESObjectCELL& cell,float dt,P wind){
    const P a=f.begin;
    f.velocity+=(wind*.46f-P{0,0,230})*dt;
    f.velocity.z=std::max(f.velocity.z,-220.f);
    auto h=cast(cell,a,a+f.velocity*dt);
    if(h.fraction>1){f.begin=a+f.velocity*dt;return;}
    f.hit=h;
    if(h.water){splash(f,i,true);return;}
    if(h.n.z>=.17f){
        f.begin=h.p+h.n*.30f;f.motion=Motion::sliding;record("touchdown",i,h,f.velocity.Length());
    }else{
        f.begin=h.p+h.n*.65f;
    }
    f.velocity-=h.n*std::min(0.f,f.velocity.Dot(h.n));
}
void sweep(Flake& f,unsigned i,RE::TESObjectCELL& cell,const RE::NiTransform& inv,float dt){
    const P wind=P{std::sin(gust.bearing),std::cos(gust.bearing),0}*(89.f*gust.strength);
    // Advance collision at fixed short intervals, interpolate the actual supported path for rendering.
    constexpr float interval=.075f;
    f.segment+=dt;
    while(f.segment>=interval){
        f.segment-=interval;f.end=f.begin;
        if(f.motion==Motion::loose)moveLoose(f,i,cell,interval,wind);
        else{
            const P n=f.hit.n;
            P force=wind-P{0,0,255};
            force-=n*force.Dot(n);
            f.velocity-=n*f.velocity.Dot(n);
            f.velocity=(f.velocity+force*interval)*(1.f/(1.f+interval*(gust.strength>.08f?1.12f:2.8f)));
            if(f.velocity.Length()>147)f.velocity*=147.f/f.velocity.Length();
            P target=f.begin+f.velocity*interval;
            auto barrier=cast(cell,f.begin+n*.65f,target+n*.65f);
            if(barrier.fraction<=1 && barrier.water){f.hit=barrier;splash(f,i,true);return;}
            if(barrier.fraction<=1 && barrier.n.z<.17f){
                target=barrier.p+barrier.n*.75f;
                f.velocity-=barrier.n*std::min(0.f,f.velocity.Dot(barrier.n));
            }
            auto below=cast(cell,target+up*6.f,target-up*9.f);
            if(below.fraction>1 || below.n.z<.17f || (below.water && below.p.z<target.z-.6f)){
                f.motion=Motion::loose;record("ledge",i,f.hit,f.velocity.Length());
                moveLoose(f,i,cell,interval,wind);
            }else if(below.water){f.hit=below;splash(f,i,true);return;}
            else{
                f.hit=below;f.begin=below.p+below.n*.30f;
                f.motionTime+=interval;
                if(gust.strength<.10f && f.motionTime>.65f && (f.velocity.Length()<16.f || n.z>.92f)){
                    deposit(f,i);break;
                }
            }
        }
        if(f.age<0)return;
        f.sample+=interval;
        if(f.sample>=.35f && f.motion==Motion::sliding){record("slide",i,f.hit,f.velocity.Length());f.sample=0;}
    }
    if(f.age<0)return;
    const P p=f.motion==Motion::resting?f.begin:f.end+(f.begin-f.end)*std::min(1.f,f.segment/interval);
    place(f.sprite,inv,p,f.motion==Motion::loose?up:f.hit.n,f.phase+f.motionTime*.25f,f.size,.95f);
}
void simulate(Flake& f,unsigned i,RE::TESObjectCELL& cell,P player,const RE::NiTransform& inv,float dt){
    if(f.age<0 || (f.begin-player).SqrLength()>1650.f*1650.f || f.age>65)spawn(f,cell,player,i);
    f.age+=dt;
    if(f.motion==Motion::sliding || f.motion==Motion::loose){sweep(f,i,cell,inv,dt);return;}
    if(f.motion==Motion::resting){
        f.rest+=dt;
        if(f.hit.ref){
            auto ref=f.hit.ref.get();auto node=ref?ref->Get3D():nullptr;
            if(!node){f.age=-1;hide(f.sprite);return;}
            auto t=transformOf(*node);f.hit.p=t*f.localPos;f.hit.n=t.rotate*f.localNormal;
        }
        f.begin=f.hit.p+f.hit.n*.30f;
        place(f.sprite,inv,f.begin,f.hit.n,f.phase,f.size,.94f);
        if(f.rest>=f.lifetime && gust.strength>f.adhesion*(.65f+.35f*f.hit.n.z)){
            f.end=f.begin;f.segment=0;f.sample=0;f.motionTime=0;f.motion=Motion::sliding;
            record("release",i,f.hit,f.rest);
        }
        return;
    }
    f.segment+=dt;
    if(f.segment>=step && f.hit.fraction>1){
        float excess=f.segment-step;f.flight+=step;plan(f,cell);f.segment=excess;
    }
    if(f.hit.fraction<=1 && f.segment>=step*f.hit.fraction){
        if(f.hit.water){splash(f,i,false);return;}
        if(f.hit.n.z<.17f){spawn(f,cell,player,i);hide(f.sprite);return;}
        deposit(f,i);
        place(f.sprite,inv,f.hit.p+f.hit.n*.30f,f.hit.n,f.phase,f.size,.94f);
        if(log.is_open() && i%5==0){
            auto t=transformOf(*f.sprite.mesh);Contact drawn=f.hit;
            drawn.p=t.translate;drawn.n=t.rotate*up;
            record("drawn",i,drawn,(drawn.p-f.hit.p).Length());
        }
        return;
    }
    float t=f.flight+f.segment,a=f.phase+t*1.2f;
    P n{.76f*std::sin(a),.58f*std::cos(a*1.18f),.68f};n.Unitize();
    place(f.sprite,inv,trajectory(f,t),n,a*.72f,f.size,std::min(1.f,f.age*3.f)*.93f);
}
}
void reset(){discard();source={};space=nullptr;wetCells.clear();waterTiles.clear();nextScan={};last={};}
void tick(RE::PlayerCharacter& player,RE::TESObjectCELL& cell,bool active,bool lab,float front){
    if(space!=&cell){reset();space=&cell;}
    if(!active){if(root)discard();return;}
    auto now=Clock::now();float dt=std::chrono::duration<float>(now-last).count();
    if(dt<.026f)return;
    last=now;dt=std::min(dt,.095f);
    if(now>=nextScan){
        nextScan=now+std::chrono::seconds(1);scan(player,cell,lab);
        if(!log.is_open() && std::filesystem::exists("Data/F4SE/Plugins/SafeHavenSkyProbe.flag")){
            log.open("Data/F4SE/Plugins/SafeHavenSurface.csv");log.precision(12);
            log<<"time,lab,front,event,index,ref,x,y,z,nx,ny,nz,lifeOrRadius\n";
        }
        if(log.is_open())log.flush();
    }
    auto r=source.get();auto model=r?r->Get3D():nullptr;
    if(!model){if(root)discard();return;}
    if(root.get()!=model && !attach(model))return;
    laboratory=lab;weatherFront=front;updateGust(dt);
    auto inv=transformOf(*model).Invert();auto p=player.GetPosition();
    for(unsigned i=0;i<flakes.size();++i)simulate(flakes[i],i,cell,p,inv,dt);
    for(auto& ring:rings){
        ring.age+=dt;
        if(ring.age>=1.15f){hide(ring.sprite);continue;}
        float t=ring.age/1.15f;
        place(ring.sprite,inv,ring.p+ring.n*.52f,ring.n,0,ring.radius*(.10f+.90f*(1-(1-t)*(1-t))),(1-t)*.64f);
    }
}
}
