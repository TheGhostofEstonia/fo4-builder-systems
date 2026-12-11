#pragma once
#include <RE/Fallout.h>
#include <array>
#include <cmath>
#include <ostream>
#include <vector>

namespace PondMotion {
// The surface installer checks these stable base IDs during deployment.
constexpr unsigned first = 0x11bdc, kinds = 7;
struct Colony {
    RE::NiPointer<RE::TESObjectREFR> ref;
    RE::NiPointer<RE::NiAVObject> root, anchor, surface, bloom;
    unsigned kind;
    RE::NiPoint3 flow{}, intended{};
};
inline std::vector<Colony> colonies;

inline void bind(RE::TESObjectREFR* ref, unsigned kind) {
    static const RE::BSFixedString anchorName("PondAnchor"), surfaceName("PondSurface"), bloomName("PondBloom");
    auto* root = ref->Get3D();
    if (!root) return;
    auto* anchor = root->GetObjectByName(anchorName);
    auto* surface = root->GetObjectByName(surfaceName);
    auto* bloom = root->GetObjectByName(bloomName);
    if (anchor && surface && ((kind>=3 && kind!=5) || bloom)) {
        colonies.push_back({RE::NiPointer<RE::TESObjectREFR>(ref), RE::NiPointer<RE::NiAVObject>(root),
            RE::NiPointer<RE::NiAVObject>(anchor), RE::NiPointer<RE::NiAVObject>(surface),
            RE::NiPointer<RE::NiAVObject>(bloom),kind});
    }
}

inline void bindFlow(const std::vector<RE::NiPoint3>& springs) {
    for (auto& plant:colonies) {
        const auto p=plant.ref->GetPosition();
        const float heading=.23f*std::sin(p.y/1060.f)+.16f*std::cos(p.x/800.f);
        plant.flow={std::cos(heading),std::sin(heading),0.f};
        const auto background=plant.flow;
        float nearest=210.f;
        for (const auto& vent:springs) {
            const auto delta=p-vent;
            const float distance=std::hypot(delta.x,delta.y);
            if (distance<1.f || distance>=nearest) continue;
            nearest=distance;
            const float mix=std::clamp((210.f-distance)/130.f,0.f,.85f);
            plant.flow=background*(1.f-mix)+RE::NiPoint3{delta.x/distance,delta.y/distance,0.f}*mix;
            plant.flow*=1.f/std::max(.01f,plant.flow.Length());
        }
    }
}

inline void tick(float elapsed, float storm) {
    for (auto& plant : colonies) {
        if (plant.ref->Get3D()!=plant.root.get()) continue;
        const auto p=plant.ref->GetPosition();
        const bool tethered=plant.kind<3, bank=plant.kind==6;
        // Moving crests share a world-space phase across neighbouring colonies.
        // Slow surges reverse within the cover patch and never change a saved REFR.
        const float phase=p.x*.008f+p.y*.0045f;
        const float surge=std::sin(.56f*elapsed+phase);
        const float cross=std::sin(.37f*elapsed+p.y*.009f-p.x*.003f);
        const float swell=.73f*std::sin(1.13f*elapsed+phase)+.27f*std::sin(1.79f*elapsed+1.6f*phase);
        const float chop=std::sin(2.17f*elapsed+phase*1.83f);
        const float dx=plant.flow.x, dy=plant.flow.y;
        const float along=(bank? .55f : tethered? 1.65f : 2.85f)*(1.f+2.f*storm)*surge
                        +storm*(bank?1.2f:tethered?1.6f:2.4f);
        const float lateral=(bank?.30f:tethered?.85f:1.55f)*(1.f+1.45f*storm)*cross;
        const float lift=bank?0.f:(.46f+.91f*storm)*swell+.27f*storm*chop;
        auto& surface=plant.surface->local;
        // NiAVObject's downward pass uses the stored parent basis by columns.
        // Read it at the driven bone's parent, including the placed yaw and scale.
        const auto& parent=plant.surface->parent->world;
        const auto& worldToLocal=parent.rotate;
        plant.intended={dx*along-dy*lateral,dy*along+dx*lateral,lift};
        surface.translate=(worldToLocal*plant.intended)*(1.f/std::max(.01f,parent.scale));
        // Resolve tilt in the same frame as the flow, also on rotated placements.
        const auto flow=worldToLocal*plant.flow;
        const float roll=(bank?.052f:.016f)*(1.f+2.1f*storm)*swell;
        const float pitch=(bank?.067f:.017f)*(1.f+1.9f*storm)*std::cos(1.13f*elapsed+phase);
        surface.rotate.FromEulerAnglesXYZ(flow.x*roll-flow.y*pitch,flow.y*roll+flow.x*pitch,
            bank?0.f:(tethered?.014f:.039f)*(1.f+storm)*cross);
        if (plant.bloom) {
            const float sway=(.067f+.13f*storm)*std::sin(1.13f*elapsed+phase-.66f);
            const float back=(.040f+.062f*storm)*std::cos(.83f*elapsed+phase);
            RE::NiMatrix3 bend;
            bend.FromEulerAnglesXYZ(-flow.y*sway+flow.x*back,flow.x*sway+flow.y*back,0.f);
            auto& flower=plant.bloom->local;
            flower.rotate=surface.rotate*bend;
            // Pivot above the pads. Both influences meet continuously at the stalk.
            const RE::NiPoint3 pivot{0.f,0.f,plant.kind==5?4.5f:2.5f};
            flower.translate=surface.translate+surface.rotate*pivot-flower.rotate*pivot;
        }
        RE::NiUpdateData update{}; update.flags=1;
        plant.root->UpdateDownwardPass(update,0);
    }
}

// Extend the opt-in sky trace with the same rendered reference for each type.
inline void trace(std::ostream& out, bool header) {
    std::array<const Colony*,kinds> sample{};
    if (!header) for (const auto& p:colonies) {
        auto& selected=sample[p.kind];
        if (p.ref->Get3D()==p.root.get() && (!selected || p.ref->GetFormID()<selected->ref->GetFormID())) selected=&p;
    }
    for (unsigned i=0;i<kinds;++i) {
        if (header) {
            for (auto label:{"ref","x","y","z","anchor","bloomTilt","currentError"}) out<<",pond"<<i<<label;
        } else if (auto* p=sample[i]) {
            const auto displacement=p->surface->world.translate-p->root->world.translate;
            const auto anchor=p->anchor->world.translate-p->root->world.translate;
            const RE::NiPoint3 up{0,0,1};
            float tilt=p->bloom?(p->bloom->world.rotate*up-p->surface->world.rotate*up).Length():0.f;
            out<<','<<p->ref->GetFormID()<<','<<displacement.x<<','<<displacement.y<<','<<displacement.z<<','<<anchor.Length()<<','<<tilt<<','<<(displacement-p->intended).Length();
        } else out<<",0,0,0,0,0,0,0";
    }
}
}
