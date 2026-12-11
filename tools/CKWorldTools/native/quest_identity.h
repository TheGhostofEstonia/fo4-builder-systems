// Exact CK137 read-only dialog identity and owning-quest checks.
// Native accessors supply forms; typed field reads never modify or clone them.
#pragma once
#include "editor_identity.h"
#include <cstdint>
#include <cstring>
#include <initializer_list>

namespace CKWTQuestNative {
using OriginalFn = void*(*)(HWND);
using FindExtraFn = void*(*)(HWND, std::uint8_t);
using PayloadFn = void*(*)(void*);
inline OriginalFn Original{};
inline FindExtraFn FindExtra{};
inline PayloadFn Copy1{}, Copy16{};
inline unsigned char* Base{};
constexpr std::uintptr_t QuestVtable = 0x3039f20, SceneVtable = 0x302d838;
constexpr std::uintptr_t InfoVtable = 0x3042180, TopicVtable = 0x30406e8;
constexpr std::uintptr_t Copy1Vtable = 0x2fe0b90, Copy16Vtable = 0x2fe0e00;

inline bool Local(HWND window) {
    DWORD pid{};
    return IsWindow(window) && GetWindowThreadProcessId(window, &pid) == GetCurrentThreadId() &&
           pid == GetCurrentProcessId();
}
template<class T> inline bool Read(const void* object, std::size_t offset, T& value) {
    auto address = reinterpret_cast<std::uintptr_t>(object);
    if (!address || address > UINTPTR_MAX - offset) return false;
    address += offset;
    MEMORY_BASIC_INFORMATION memory{};
    if (!VirtualQuery(reinterpret_cast<const void*>(address), &memory, sizeof(memory)) ||
        memory.State != MEM_COMMIT || (memory.Protect & (PAGE_NOACCESS | PAGE_GUARD))) return false;
    const auto start = reinterpret_cast<std::uintptr_t>(memory.BaseAddress);
    if (address < start || address - start > memory.RegionSize ||
        sizeof(T) > memory.RegionSize - (address - start)) return false;
    __try { std::memcpy(&value, reinterpret_cast<const void*>(address), sizeof(T)); return true; }
    __except (EXCEPTION_EXECUTE_HANDLER) { return false; }
}
inline bool Type(const void* form, std::uintptr_t vtable) {
    void* actual{};
    return Base && Read(form, 0, actual) && actual == Base + vtable;
}
inline void* OriginalOf(HWND window) {
    if (!Original || !Local(window)) return nullptr;
    __try { return Original(window); }
    __except (EXCEPTION_EXECUTE_HANDLER) { return nullptr; }
}
inline void* ExtraOf(HWND window, std::uint8_t kind) {
    if (!FindExtra || !Local(window)) return nullptr;
    __try { return FindExtra(window, kind); }
    __except (EXCEPTION_EXECUTE_HANDLER) { return nullptr; }
}
inline void* Payload(void* extra, PayloadFn getter) {
    if (!extra || !getter) return nullptr;
    __try { return getter(extra); }
    __except (EXCEPTION_EXECUTE_HANDLER) { return nullptr; }
}
inline void* WorkingOf(HWND window) {
    void* extra = ExtraOf(window, 1);
    // Ref-handle Extra1 has a different native vtable and is not this route.
    return Type(extra, Copy1Vtable) ? Payload(extra, Copy1) : nullptr;
}
inline void* QuestOfRoot(HWND root) {
    void* form = OriginalOf(root);
    if (Type(form, QuestVtable)) return form;
    form = WorkingOf(root);
    return Type(form, QuestVtable) ? form : nullptr;
}
inline void* TargetForm(HWND window) {
    void* form = OriginalOf(window);
    if (Type(form, SceneVtable) || Type(form, InfoVtable)) return form;
    form = WorkingOf(window);
    if (Type(form, SceneVtable) || Type(form, InfoVtable)) return form;
    void* extra = ExtraOf(window, 16);
    if (!Type(extra, Copy16Vtable)) return nullptr;
    form = Payload(extra, Copy16);
    return Type(form, SceneVtable) ? form : nullptr;
}
inline std::uint32_t QuestId(const void* quest) {
    std::uint32_t value{};
    return Type(quest, QuestVtable) && Read(quest, 0x14, value) ? value : 0;
}
inline std::uint32_t ParentQuestId(const void* form) {
    void* quest{};
    if (Type(form, SceneVtable)) {
        if (!Read(form, 0xb0, quest)) return 0;
    } else if (Type(form, InfoVtable)) {
        void* topic{};
        if (!Read(form, 0x30, topic) || !Type(topic, TopicVtable) || !Read(topic, 0x50, quest)) return 0;
    } else return 0;
    return QuestId(quest);
}
inline bool Initialize() {
    Original = nullptr; FindExtra = nullptr; Copy1 = nullptr; Copy16 = nullptr; Base = nullptr;
    if (!CKWTNative::ExactCKFile()) return false;
    auto* base = reinterpret_cast<unsigned char*>(GetModuleHandleW(nullptr));
    struct Guard { std::uintptr_t rva; std::array<unsigned char, 8> bytes; };
    const Guard guards[] = {
        {0x712ba0,{0x48,0x83,0xec,0x28,0xba,0xeb,0xff,0xff}},
        {0x712aa0,{0x40,0x53,0x48,0x83,0xec,0x20,0x8b,0xda}},
        {0x703b20,{0x48,0x8b,0x41,0x18,0xc3,0xcc,0xcc,0xcc}},
        {0x7018f0,{0x48,0x8b,0x41,0x18,0xc3,0xcc,0xcc,0xcc}}};
    for (const auto& guard : guards)
        if (std::memcmp(base + guard.rva, guard.bytes.data(), guard.bytes.size())) return false;
    Base = base;
    Original = reinterpret_cast<OriginalFn>(base + 0x712ba0);
    FindExtra = reinterpret_cast<FindExtraFn>(base + 0x712aa0);
    Copy1 = reinterpret_cast<PayloadFn>(base + 0x703b20);
    Copy16 = reinterpret_cast<PayloadFn>(base + 0x7018f0);
    return true;
}
inline std::uintptr_t RecordToken(HWND root) {
    return reinterpret_cast<std::uintptr_t>(QuestOfRoot(root));
}
inline bool MatchesStageQuest(HWND root, HWND target) {
    if (!Local(root) || !Local(target)) return false;
    const auto expected = QuestId(QuestOfRoot(root));
    if (!expected) return false;
    // A phase may be owned by the scene window. Find the nearest actual Scene
    // or INFO record; never infer data ownership just from a Quest HWND owner.
    std::array<HWND, 64> pending{}; pending[0] = target;
    std::size_t count = 1;
    for (std::size_t index = 0; index < count; ++index) {
        HWND window = pending[index];
        if (!Local(window)) continue;
        if (void* form = TargetForm(window)) return ParentQuestId(form) == expected;
        for (HWND next : {GetParent(window), GetWindow(window, GW_OWNER)}) {
            if (!Local(next)) continue;
            bool seen = false;
            for (std::size_t i = 0; i < count; ++i) seen |= pending[i] == next;
            if (!seen) { if (count == pending.size()) return false; pending[count++] = next; }
        }
    }
    return false;
}
} // namespace CKWTQuestNative
