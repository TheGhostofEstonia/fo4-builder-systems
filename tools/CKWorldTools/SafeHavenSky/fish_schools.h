#pragma once
#include "fish_habitats.h"
#include <RE/Fallout.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <vector>

namespace Shoals {
using P = RE::NiPoint3;
using Node = RE::NiPointer<RE::NiAVObject>;
constexpr int count = 12;
struct Fish {
    Node body, tail;
    P pos{}, vel{}, escape{};
    float alarm{}, beat{}, size{};
};
enum class Hunt { hidden, strike, returning };
struct Pike {
    Node body, tail;
    P pos{}, vel{}, facing{1,0,0};
    float time{}, beat{};
    int quarry{};
    Hunt state{Hunt::hidden};
    bool placed{};
};
struct School {
    Pike pike;
    RE::NiPointer<RE::TESObjectREFR> ref;
    Node root;
    const Habitat* bed{};
    std::array<Fish,count> fish;
    float phase{};
    bool seen{};
};
inline std::vector<School> schools;
inline void bind(RE::TESObjectREFR* ref) {
    auto* root=ref->Get3D();
    if (!root) return;
    for (auto& s:schools) if (s.ref.get()==ref && s.root.get()==root) {s.seen=true;return;}
    School s{};
    for (auto& site:sites) if (site.ref==(ref->GetFormID()&0xffffff)) s.bed=&site;
    if (!s.bed) return;
    s.ref.reset(ref);s.root.reset(root);s.seen=true;
    s.phase=float(s.bed->ref%3)*1.8f;
    for (int i=0;i<count;++i) {
        char name[16];
        auto& f=s.fish[i];
        std::snprintf(name,sizeof(name),"Swim%02d",i);f.body.reset(root->GetObjectByName(RE::BSFixedString(name)));
        std::snprintf(name,sizeof(name),"Tail%02d",i);f.tail.reset(root->GetObjectByName(RE::BSFixedString(name)));
        if (!f.body || !f.tail) return;
        f.pos={95.f+19.f*(i%4-1.5f),24.f*(i/4-1),5.f*std::cos(float(i)*2.f)};
        f.vel={0,20,0};f.beat=i*2.39f;f.size=.78f+.055f*((i*7)%9);
    }
    s.pike.body.reset(root->GetObjectByName(RE::BSFixedString("PikeSwim")));
    s.pike.tail.reset(root->GetObjectByName(RE::BSFixedString("PikeTail")));
    schools.push_back(std::move(s));
}
inline float lengthXY(P p){return std::hypot(p.x,p.y);}
inline P dir(P p){float len=std::sqrt(p.Dot(p));return len>.001f?p*(1.f/len):P{};}
inline P limit(P p,float maximum){float len=std::sqrt(p.Dot(p));return len>maximum?p*(maximum/len):p;}
inline float floorZ(const School& s,P at) {
    auto origin=s.ref->GetPosition();
    int gx=int(std::floor(origin.x/128.f))-2,gy=int(std::floor(origin.y/128.f))-2;
    float u=std::clamp((origin.x+at.x)/128.f-gx,0.f,3.999f),v=std::clamp((origin.y+at.y)/128.f-gy,0.f,3.999f);
    int i=int(u),j=int(v);u-=i;v-=j;
    auto h=s.bed->height+j*5+i;
    float a=h[0],b=h[1],c=h[5],d=h[6];
    if (((gx+i+gy+j)&1)==0) return u>=v?a+(b-a)*u+(d-b)*v:a+(d-c)*u+(c-a)*v;
    return u+v<=1?a+(b-a)*u+(c-a)*v:d+(c-d)*(1-u)+(b-d)*(1-v);
}
inline RE::NiMatrix3 heading(P v) {
    P forward=dir(v), side=dir(P{-v.y,v.x,0.f}),up=forward.Cross(side);
    return {forward.x,side.x,up.x,0,forward.y,side.y,up.y,0,forward.z,side.z,up.z,0};
}
// A pike holds beside a loaded weed crown until a shiner enters striking range.
inline void hunt(School& s,const auto& weeds,float dt) {
    auto& p=s.pike;
    if(!p.body || !p.tail)return;
    P home=s.ref->GetPosition(),cover{};
    float best=1.e10f;
    for(const auto& w:weeds) {
        if(w.ref->Get3D()!=w.root.get())continue;
        P at=w.leaf->world.translate-home;
        if(lengthXY(at)>178.f || std::abs(at.z)>78.f)continue;
        P offset=at-P{83,26,0};
        float score=offset.Dot(offset);
        if(score<best){best=score;cover=at;}
    }
    if(best==1.e10f)return;
    cover.z=std::clamp(cover.z-5.f,-40.f,36.f);
    if(!p.placed){p.pos=cover;p.placed=true;}
    p.time+=dt;
    int nearest=0;
    float range=1.e10f;
    for(int i=0;i<count;++i) {
        P between=s.fish[i].pos-p.pos;
        float d=between.Dot(between);
        if(d<range){range=d;nearest=i;}
    }
    if(p.state==Hunt::hidden && p.time>7.f && range<115.f*115.f &&
       (p.pos-cover).Dot(p.pos-cover)<28.f*28.f) {
        p.state=Hunt::strike;p.time=0;p.quarry=nearest;
    }
    if(p.state==Hunt::strike && p.time>1.55f) {
        p.state=Hunt::returning;p.time=0;
    }
    P delta=cover-p.pos;
    if(p.state==Hunt::returning && delta.Dot(delta)<10.f*10.f) {
        p.state=Hunt::hidden;p.time=0;
    }
    P target=delta;
    float maxSpeed=p.state==Hunt::hidden?12.f:49.f;
    if(p.state==Hunt::strike) {
        target=s.fish[p.quarry].pos+s.fish[p.quarry].vel*.17f-p.pos;
        maxSpeed=143.f;
    }
    P desired=limit(target*(p.state==Hunt::strike?5.4f:2.f),maxSpeed);
    p.vel+=(desired-p.vel)*(1.f-std::exp(-dt*(p.state==Hunt::strike?8.f:3.f)));
    p.pos+=p.vel*dt;
    float top=-328.f-home.z-15.f;
    p.pos.z=std::clamp(p.pos.z,std::min(top,floorZ(s,p.pos)+18.f-home.z),top);
    P look=p.state==Hunt::hidden?s.fish[nearest].pos-p.pos:p.vel;
    look.z=std::clamp(look.z,-.24f*lengthXY(look),.24f*lengthXY(look));
    if(lengthXY(look)>1.f) {
        // Turn through the shortest yaw arc even if the quarry crosses directly behind.
        float yaw=std::atan2(p.facing.y,p.facing.x);
        yaw+=std::clamp(std::remainder(std::atan2(look.y,look.x)-yaw,6.2831853f),-5.f*dt,5.f*dt);
        p.facing={std::cos(yaw),std::sin(yaw),p.facing.z+(dir(look).z-p.facing.z)*std::min(dt*5.f,1.f)};
    }
    auto& body=p.body->local;body.translate=p.pos;body.rotate=heading(p.facing);
    p.beat+=dt*(2.1f+lengthXY(p.vel)*.074f);
    float a=(.12f+.2f*std::min(lengthXY(p.vel)/90.f,1.f))*std::sin(p.beat);
    auto& tail=p.tail->local;
    // Local tail pivot belongs to the NIF. The parent carries all locomotion.
    tail.rotate=RE::NiMatrix3{std::cos(a),-std::sin(a),0,0,std::sin(a),std::cos(a),0,0,0,0,1,0};
}
inline void tick(RE::PlayerCharacter& player,float elapsed,float dt,float storm,
                 const std::vector<P>& vents,const auto& weeds) {
    static std::ofstream trace;
    static const bool logging=std::filesystem::exists("Data/F4SE/Plugins/UPTFishProbe.flag");
    static float nextTrace=0;
    bool log=logging && elapsed>=nextTrace;
    if (log) {
        nextTrace=elapsed+.22f;
        if(!trace.is_open()) {
            trace.open("Data/F4SE/Plugins/UPTFishProbe.csv");
            trace<<"seconds,school,fish,x,y,z,swimming,playerX,playerY,playerZ,alarm,speed,ventRange,avoid,weedRange,bedClearance,hunt,pikeX,pikeY,pikeZ\n";
        }
    }
    P swimmer=player.GetPosition()+P{0,0,37.f};
    bool swimming=player.IsSwimming();
    dt=std::min(dt,.09f);
    for(auto& s:schools) {
        if(s.ref->Get3D()!=s.root.get())continue;
        P home=s.ref->GetPosition(), relative=swimmer-home;
        s.phase+=dt*(.31f+.038f*storm);
        hunt(s,weeds,dt);
        std::array<P,count> prior;
        for(int i=0;i<count;++i)prior[i]=s.fish[i].pos;
        std::array<float,count> ventRange{},weedRange{},avoid{};
        for(int i=0;i<count;++i) {
            auto& f=s.fish[i];
            float phase=s.phase+.148f*(i%4-1.5f);
            float lane=18.f*(i/4-1);
            // An elongated circuit crosses the weed bed twice per lap. The
            // projected path would cross the plume without the radial steering.
            P goal{(116.f+lane)*std::cos(phase), (31.f+lane)*std::sin(phase)+13.f*std::sin(2*phase),
                   5.f*(i/4-1)+6.f*std::sin(phase*1.6f+i*.65f)};
            P tangent{-35.f*std::sin(phase),12.f*std::cos(phase)+8.f*std::cos(2*phase),0};
            P desired=tangent+(goal-f.pos)*.98f;
            P predicted=f.pos+f.vel*.34f;
            ventRange[i]=weedRange[i]=9999.f;
            for(P vent:vents) {
                P delta=home+predicted-vent;delta.z=0;
                float r=lengthXY(delta),reach=84.f+storm*9.f;
                if(r<reach) {
                    P away=dir(delta);
                    float force=(1-r/reach)*225.f;
                    desired+=away*force+P{-away.y,away.x,0}*(force*.5f);
                    avoid[i]=std::max(avoid[i],force);
                }
            }
            for(const auto& w:weeds) {
                P delta=home+predicted-w.ref->GetPosition();
                float d=std::sqrt(delta.Dot(delta));
                weedRange[i]=std::min(weedRange[i],d);
                if(d<48.f)desired+=dir(delta)*(65.f*(1-d/48.f));
            }
            for(int j=0;j<count;++j) if(i!=j) {
                P apart=f.pos-prior[j];float d=std::sqrt(apart.Dot(apart));
                if(d<21.f)desired+=dir(apart)*((21.f-d)*2.8f);
            }
            P fromSwimmer=f.pos-relative;
            float distance=std::sqrt(fromSwimmer.Dot(fromSwimmer));
            f.alarm=std::max(0.f,f.alarm-dt*.24f);
            P danger{};
            if(swimming && distance<112.f)danger=fromSwimmer;
            auto& p=s.pike;
            P fromPike=f.pos-p.pos;
            if(p.placed && p.state==Hunt::strike && fromPike.Dot(fromPike)<104.f*104.f &&
               (danger.Dot(danger)==0 || fromPike.Dot(fromPike)<danger.Dot(danger)))danger=fromPike;
            if(danger.Dot(danger)>.001f) {
                f.escape=dir(danger);
                f.alarm=std::max(f.alarm,std::clamp((121.f-std::sqrt(danger.Dot(danger)))/48.f,0.f,1.f));
            }
            P flee=f.escape;float spread=.60f*std::sin(i*2.4f);
            desired=desired*(1.f-.78f*f.alarm)+(flee+P{-flee.y*spread,flee.x*spread,.12f*std::cos(float(i))})*(118.f*f.alarm);
            float radius=lengthXY(f.pos);
            if(radius>142.f)desired-=dir(P{f.pos.x,f.pos.y,0})*((radius-142.f)*3.1f);
            desired=limit(desired,49.f+67.f*f.alarm);
            f.vel+=(desired-f.vel)*(1.f-std::exp(-dt*(3.1f+2.2f*f.alarm)));
            f.pos+=f.vel*dt;
            // Keep the entire fish outside the vent throat and inside the wet
            // volume even during a close-range escape into a bank.
            for(P vent:vents) {
                P delta=home+f.pos-vent;delta.z=0;
                float r=lengthXY(delta);
                if(r<44.f && r>.001f) {
                    P away=delta*(1.f/r);f.pos+=away*(44.f-r);
                    f.vel-=away*std::min(0.f,f.vel.Dot(away));
                    r=44.f;
                }
                ventRange[i]=std::min(ventRange[i],r);
            }
            float radiusNow=lengthXY(f.pos);
            if(radiusNow>184.f) {f.pos.x*=184.f/radiusNow;f.pos.y*=184.f/radiusNow;}
            float low=std::max(-21.f,floorZ(s,f.pos)+13.f-home.z);
            float high=std::min(22.f,-328.f-home.z-16.f);
            f.pos.z=std::clamp(f.pos.z,std::min(low,high),high);
            float speed=std::sqrt(f.vel.Dot(f.vel));
            if(speed>1.f) {
                P facing=f.vel;facing.z=std::clamp(facing.z,-.26f*lengthXY(facing),.26f*lengthXY(facing));
                if(lengthXY(facing)>1.f)f.body->local.rotate=heading(facing);
            }
            f.beat+=dt*(7.f+.10f*speed+3.f*f.alarm);
            auto& body=f.body->local;body.translate=f.pos;body.scale=f.size;
            auto& tail=f.tail->local;
            float a=(.28f+.17f*f.alarm)*std::sin(f.beat);
            tail.rotate=RE::NiMatrix3{std::cos(a),-std::sin(a),0,0,std::sin(a),std::cos(a),0,0,0,0,1,0};
        }
        RE::NiUpdateData update{};update.flags=1;s.root->UpdateDownwardPass(update,0);
        if(log)for(int i=0;i<count;++i) {
            auto& f=s.fish[i];P w=f.body->world.translate;
            trace<<elapsed<<','<<s.bed->ref<<','<<i<<','<<w.x<<','<<w.y<<','<<w.z<<','<<swimming<<','<<swimmer.x<<','<<swimmer.y<<','<<swimmer.z<<','<<f.alarm<<','<<std::sqrt(f.vel.Dot(f.vel))<<','<<ventRange[i]<<','<<avoid[i]<<','<<weedRange[i]<<','<<w.z-floorZ(s,f.pos)<<','<<int(s.pike.state)<<','<<home.x+s.pike.pos.x<<','<<home.y+s.pike.pos.y<<','<<home.z+s.pike.pos.z<<'\n';
        }
    }
    if(log)trace.flush();
}
}
