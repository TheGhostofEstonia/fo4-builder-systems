#pragma once
#include <chrono>
#include <cstddef>
#include <cstdint>
namespace RE { class TESObjectCELL; class NiPoint3; }
namespace scenery {
void advance(RE::TESObjectCELL& cell,const RE::NiPoint3& player,std::chrono::steady_clock::time_point now);
void pause();
void reset();
std::size_t controllerCount(std::uint32_t localReference);
}
