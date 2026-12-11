#pragma once
#include <RE/Fallout.h>
namespace SurfaceFall {
void reset();
void tick(RE::PlayerCharacter& player, RE::TESObjectCELL& cell, bool active, bool lab, float front);
}
