#pragma once
#include <RE/Fallout.h>
#include <RE/B/BSGeometry.h>
#include <RE/B/BSShaderMaterial.h>
#include <RE/B/BSShaderProperty.h>
#include <RE/N/NiRTTI.h>
#include <array>
#include <cmath>

namespace waterSurface {
struct Layer {
    const char* name;
    float cyclesPerSecond;
    RE::NiPointer<RE::BSShaderProperty> property;
    std::array<RE::NiPoint2,2> rest{};
};
inline std::array<Layer,2> layers{{
    {"River current mirror",.37f/8.f,{}},
    {"River current glints",.27f/5.f,{}}
}};

inline void bind(RE::NiAVObject* root) {
    for (auto& layer:layers) {
        if (layer.property && layer.property->material) {
            for (int i=0;i<2;++i) layer.property->material->texCoordOffset[i]=layer.rest[i];
        }
        layer.property.reset();
        if (!root) continue;
        auto* node=root->GetObjectByName(RE::BSFixedString(layer.name));
        auto* shape=node?node->IsGeometry():nullptr;
        if (!shape) continue;
        for (auto& slot:shape->properties) {
            auto* p=netimmerse_cast<RE::BSShaderProperty*>(slot.get());
            if (!p || !p->material || p->material->GetType()!=RE::BSShaderMaterial::Type::kEffect) continue;
            layer.property.reset(p);
            for (int i=0;i<2;++i) layer.rest[i]=p->material->texCoordOffset[i];
            break;
        }
    }
}

inline void advance(float activeGardenSeconds) {
    for (auto& layer:layers) {
        if (!layer.property || !layer.property->material) continue;
        // U increases along each river. Subtracting the phase carries crests downstream.
        // Fallout stores material coordinates in two alternating constant-buffer slots.
        const float phase=std::fmod(activeGardenSeconds*layer.cyclesPerSecond,1.f);
        for (int i=0;i<2;++i)
            layer.property->material->texCoordOffset[i].x=layer.rest[i].x-phase;
    }
}

inline std::size_t activeLayers() {
    return static_cast<std::size_t>(bool(layers[0].property))+static_cast<std::size_t>(bool(layers[1].property));
}
inline float observedU(std::size_t i) {
    return layers[i].property && layers[i].property->material ?
        layers[i].property->material->texCoordOffset[0].x : 0.f;
}
}
