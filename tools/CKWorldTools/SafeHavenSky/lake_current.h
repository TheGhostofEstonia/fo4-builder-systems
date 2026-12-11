#pragma once
#include <RE/Fallout.h>
#include <chrono>
#include "spring_forms.h"
#include "pond_motion.h"
#include "fish_schools.h"
#include <RE/B/BSWaterShaderMaterial.h>
#include <RE/T/TESWaterForm.h>
#include <algorithm>
#include <cmath>
#include <vector>

// The engine leaves ornamental skins at their bind time. Advance their authored
// transform tracks on the game thread while the player is within viewing range.
namespace LakeCurrent {
using Clock = std::chrono::steady_clock;
struct Plant {
    RE::NiPointer<RE::TESObjectREFR> ref;
    RE::NiPointer<RE::NiAVObject> root;
    RE::NiPointer<RE::NiTimeController> track;
    float phase;
    RE::NiPoint3 outflow{};
};
inline std::vector<Plant> plants;
struct Floater {
    RE::NiPointer<RE::TESObjectREFR> ref;
    RE::NiPointer<RE::NiAVObject> root, leaf;
    float phase;
};
inline std::vector<Floater> floaters;
inline std::vector<RE::NiPoint3> springs;
inline unsigned deflected = 0;
inline float leastOutward = 0.f, driftRange = 0.f;

inline Clock::time_point nextScan{}, nextFrame{};
inline const auto origin = Clock::now();

// Only the lake's own WATR is modified. Capture its authored values on binding.
inline RE::TESWaterForm* lake = nullptr;
inline RE::WaterShaderData calm{};
inline float strength = 0.f;
inline void applyWater(float amount) {
    if (!lake) return;
    auto& d = lake->data;
    d.normalMagnitude = calm.normalMagnitude * (1.f + 1.8f * amount);
    for (int i=0; i<3; ++i) {
        d.amplitude[i] = calm.amplitude[i] * (1.f + (2.1f+.35f*i)*amount);
        d.noiseWindSpeeds[i] = calm.noiseWindSpeeds[i] * (1.f + 1.6f*amount);
    }
    lake->needUpdate = true;
    if (auto* material = lake->waterShaderMaterial) {
        material->normalsAmplitude.r = d.amplitude[0];
        material->normalsAmplitude.g = d.amplitude[1];
        material->normalsAmplitude.b = d.amplitude[2];
        material->updateConstants = true;
    }
}
inline void bindWater(RE::TESWaterForm* form) {
    if (lake && strength > 0) applyWater(0);
    lake = form;
    if (lake) calm = lake->data;
    strength = 0.f;
}

inline void releaseTracks() {
    for (auto& plant : plants) {
        auto* track = plant.track.get();
        if (track->target && !track->target->controllers) track->target->controllers = plant.track;
    }
    plants.clear();
    floaters.clear();
    PondMotion::colonies.clear();
    springs.clear();
    nextScan = {};
}

inline void reset() {
    Shoals::schools.clear();
    releaseTracks();
    if (strength > 0.f) applyWater(0.f);
    strength = 0.f;
}

inline void tick(RE::PlayerCharacter& player, unsigned owner, Clock::time_point now, float pressure) {
    if (now < nextFrame) return;
    const float dt = std::clamp(std::chrono::duration<float>(now - nextFrame).count()+.032f, .01f, .25f);
    const float target = std::clamp(std::abs(pressure),0.f,1.f);
    float wave = strength + (target-strength)*(1.f-std::exp(-dt/1.8f));
    if (std::abs(wave-target)<.001f) wave=target;
    if (wave!=strength) { strength=wave; applyWater(strength); }
    nextFrame = now + std::chrono::milliseconds(32);
    if (now >= nextScan) {
        releaseTracks();
        nextScan = now + std::chrono::milliseconds(950);
        static const RE::BSFixedString tip("CurrentTip"), fronds("DriftFronds");
        auto* world = RE::TES::GetSingleton();
        if (!world) return;
        for(auto& school:Shoals::schools) school.seen=false;
        world->ForEachReferenceInRange(&player, 2800.f, [&](RE::TESObjectREFR* ref) {
            auto* base = ref ? ref->GetObjectReference() : nullptr;
            if (base && (base->GetFormID() & 0xff000000u) == owner) {
                const auto local = base->GetFormID() & 0xffffffu;
                if (local>=PondMotion::first && local<PondMotion::first+PondMotion::kinds)
                    PondMotion::bind(ref,local-PondMotion::first);
                if (local == Shoals::baseID) Shoals::bind(ref);
                if (local == springVent) springs.push_back(ref->GetPosition());
                if (local >= firstFloater && local < springVent) {
                    auto* root = ref->Get3D();
                    auto* leaf = root ? root->GetObjectByName(fronds) : nullptr;
                    if (leaf && leaf != root) {
                        auto pos = ref->GetPosition();
                        floaters.push_back({RE::NiPointer<RE::TESObjectREFR>(ref), RE::NiPointer<RE::NiAVObject>(root),
                            RE::NiPointer<RE::NiAVObject>(leaf), pos.x*.019f+pos.y*.013f});
                    }
                }
                if (local >= 0x8827 && local <= 0x883a) {
                    auto* root = ref->Get3D();
                    auto* node = root ? root->GetObjectByName(tip) : nullptr;
                    auto* track = node ? node->controllers.get() : nullptr;
                    if (track && !track->next && track->target == node && track->IsTransformController()) {
                        auto p = ref->GetPosition();
                        plants.push_back({RE::NiPointer<RE::TESObjectREFR>(ref), RE::NiPointer<RE::NiAVObject>(root),
                            RE::NiPointer<RE::NiTimeController>(track), p.x*.0012f+p.y*.0006f+12.f});
                        node->controllers.reset();
                        track->Start(0.f);
                    }
                }
            }
            return RE::BSContainer::ForEachResult::kContinue;
        });
        std::erase_if(Shoals::schools,[](const auto& school){return !school.seen;});
        PondMotion::bindFlow(springs);
        // Use the nearest outlet in the same layer of the lake. Convert its
        // radial direction to the skin's coordinates once per discovery pass.
        for (auto& plant : plants) {
            float best = 176.f;
            for (const auto& vent : springs) {
                auto delta = plant.ref->GetPosition() - vent;
                float r = std::hypot(delta.x,delta.y);
                if (r < 1.f || r >= best || std::abs(delta.z)>85.f) continue;
                best = r;
                float gain = std::clamp((176.f-r)/100.f,0.f,1.f);
                gain = gain*gain*(3.f-2.f*gain);
                const auto local = plant.root->world.rotate.Transpose()*RE::NiPoint3{delta.x/r,delta.y/r,0.f};
                plant.outflow = local*gain;
            }
        }
    }
    const float elapsed = std::chrono::duration<float>(now-origin).count();
    Shoals::tick(player,elapsed,dt,strength,springs,floaters);
    PondMotion::tick(elapsed,strength);
    driftRange = 0.f;
    for (auto& weed : floaters) {
        if (weed.ref->Get3D()!=weed.root.get()) continue;
        float phase = elapsed*.47f+weed.phase;
        // The modeled fronds have identity bind transforms and oscillate about
        // their authored position, including after reload or range re-entry.
        auto& pose = weed.leaf->local;
        pose.translate = {8.f*std::sin(phase), 3.8f*std::cos(.72f*phase), 3.0f*std::sin(1.23f*phase)};
        pose.rotate.FromEulerAnglesXYZ(.057f*std::sin(phase*.82f),.087f*std::cos(phase),.083f*std::sin(phase*.6f));
        RE::NiUpdateData update{}; update.flags=1; weed.root->UpdateDownwardPass(update,0);
        driftRange = std::max(driftRange,std::abs(pose.translate.x));
    }
    deflected = 0;
    leastOutward = 1.f;
    for (auto& plant : plants) {
        if (plant.ref->Get3D() != plant.root.get()) continue;
        RE::NiUpdateData update{};
        update.time = elapsed + plant.phase;
        plant.track->Update(update);
        if (strength > 0.f) {
            // Add downstream drag and a travelling gust to the authored calm bend.
            auto* tip = static_cast<RE::NiAVObject*>(plant.track->target);
            RE::NiMatrix3 bend;
            float pulse = elapsed*1.35f + plant.phase;
            bend.FromEulerAnglesXYZ(.033f*strength*std::sin(pulse*1.6f),
                                    -strength*(.23f+.093f*std::sin(pulse)),0.f);
            tip->local.rotate = bend * tip->local.rotate;
        }
        float gain = std::hypot(plant.outflow.x,plant.outflow.y);
        if (gain > .001f) {
            auto* tip = static_cast<RE::NiAVObject*>(plant.track->target);
            // Rotate the observed tip axis toward a pulsing radial lean. Away
            // from the mouth, smoothly hand orientation back to wind/current.
            auto up = tip->local.rotate * RE::NiPoint3{0.f,0.f,1.f};
            float lean = .62f+.064f*std::sin(elapsed*1.52f+plant.phase);
            RE::NiPoint3 aim{up.x*(1.f-gain)+plant.outflow.x*lean,
                             up.y*(1.f-gain)+plant.outflow.y*lean,0.f};
            aim.z = std::sqrt(std::max(.01f,1.f-aim.x*aim.x-aim.y*aim.y));
            auto cross = up.Cross(aim);
            float factor = 1.f/(1.f+up.Dot(aim));
            RE::NiMatrix3 turn;
            float v[3]{cross.x,cross.y,cross.z};
            for (int i=0;i<3;i++) for (int j=0;j<3;j++)
                turn[i][j]=(i==j?up.Dot(aim):0.f)+v[i]*v[j]*factor;
            turn[0][1]-=v[2];turn[0][2]+=v[1];turn[1][0]+=v[2];
            turn[1][2]-=v[0];turn[2][0]-=v[1];turn[2][1]+=v[0];
            tip->local.rotate = turn*tip->local.rotate;
        }
        update.flags = 1;
        plant.root->UpdateDownwardPass(update, 0);
        if (gain>.70f) {
            auto* tip = static_cast<RE::NiAVObject*>(plant.track->target);
            auto worldUp = tip->world.rotate * RE::NiPoint3{0.f,0.f,1.f};
            auto outward = plant.root->world.rotate * plant.outflow;
            leastOutward = std::min(leastOutward,worldUp.Dot(outward)/gain);
            ++deflected;
        }
    }
}
}
