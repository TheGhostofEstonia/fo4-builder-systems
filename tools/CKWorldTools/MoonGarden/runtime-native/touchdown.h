#pragma once
#include <RE/Fallout.h>
#include <RE/B/BSGeometry.h>
#include <RE/B/BSShaderMaterial.h>
#include <RE/B/BSShaderProperty.h>
#include <RE/N/NiFloatExtraData.h>
#include <RE/N/NiRTTI.h>
#include <algorithm>
#include <cmath>
#include <string>
#include <string_view>
#include <vector>

namespace touchdown {
constexpr float lifetime=1.45f;
constexpr float parkedRadius=13.f;
enum class Pose { Natural, Show, Hide };

struct Ring {
    RE::NiTimeController* clock;
    RE::NiAVObject* petal;
    RE::NiAVObject* node;
    RE::BSGeometry* geometry;
    RE::BSShaderProperty* shader;
    float contact,originalScale,originalAlpha;
    bool firstPetal,shown=false;
};

inline void bind(std::vector<Ring>& rings,RE::NiAVObject& root,
                 const std::vector<RE::NiPointer<RE::NiTimeController>>& tracks){
    static const RE::BSFixedString contactKey("MoonGardenTouchdown");
    for(const auto& track:tracks){
        auto* petal=static_cast<RE::NiAVObject*>(track->target);
        if(!petal || !petal->name.c_str())continue;
        const auto name=std::string(petal->name.c_str())+" ripple";
        auto* node=root.GetObjectByName(RE::BSFixedString(name.c_str()));
        if(!node)continue;
        auto* extra=netimmerse_cast<RE::NiFloatExtraData*>(node->GetExtraData(contactKey));
        auto* surface=node->GetObjectByName(RE::BSFixedString((name+" surface").c_str()));
        auto* geometry=surface?surface->IsGeometry():nullptr;
        if(!extra || !geometry)continue;
        for(const auto& prop:geometry->properties){
            auto* shader=netimmerse_cast<RE::BSShaderProperty*>(prop.get());
            if(!shader || !shader->material)continue;
            // Fallout pools equal effect materials across separate properties at load.
            // The unique flag makes the engine clone and own this ring's mutable alpha.
            shader->SetMaterial(shader->material,true);
            if(!shader->material)continue;
            rings.push_back({track.get(),petal,node,geometry,shader,extra->GetValue(),node->local.scale,
                             shader->QMaterialAlpha(),std::string_view(petal->name.c_str()).ends_with(" petal 01")});
            node->local.scale=parkedRadius;
            shader->SetMaterialAlpha(0);
            break;
        }
    }
}

inline void release(std::vector<Ring>& rings){
    for(const auto& r:rings){
        r.node->local.scale=r.originalScale;
        r.shader->SetMaterialAlpha(r.originalAlpha);
    }
    rings.clear();
}

inline void update(Ring& r,bool loop,Pose pose){
    // The engine assigns a random phase to each loop. Read the actual native
    // sample after the petal interpolator has run, including across clip wrap.
    float age=r.clock->scaledTime-r.contact;
    if(loop && age<0)age+=r.clock->hiKeyTime-r.clock->loKeyTime;
    const bool held=r.firstPetal && pose==Pose::Show;
    const bool wet=held || (!(r.firstPetal && pose==Pose::Hide) && age>=0 && age<lifetime && r.petal->local.scale>.035f);
    if(!wet){
        if(r.shown){
            r.node->local.scale=parkedRadius;
            r.shader->SetMaterialAlpha(0);
            r.shown=false;
        }
        return;
    }
    r.shown=true;
    if(held){
        r.node->local.scale=9.f;
        r.shader->SetMaterialAlpha(.93f);
        return;
    }
    const float u=age/lifetime;
    const float radius=1.05f+11.45f*(1.f-(1.f-u)*(1.f-u));
    const float fadeIn=std::min(1.f,.24f+age/.075f);
    const float fadeOut=1.f-u*u*(3.f-2.f*u);
    r.node->local.scale=radius;
    r.shader->SetMaterialAlpha(.93f*fadeIn*fadeOut);
}

struct Witness {float clock=-1,radius=0,alpha=0,drawScale=0,drawBound=0;bool culled=false,geometryCulled=false;};
inline Witness witness(const std::vector<Ring>& rings){
    for(const auto& r:rings){
        if(r.firstPetal)
            return {r.clock->scaledTime,r.shown?r.node->local.scale:0.f,r.shader->QMaterialAlpha(),
                    r.geometry->world.scale,r.geometry->worldBound.fRadius,r.node->GetAppCulled(),r.geometry->GetAppCulled()};
    }
    return {};
}
}
