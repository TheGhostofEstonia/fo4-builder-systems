// Read-only comparison against one complete, currently inspected native page.
#pragma once
#include "quest_graph.h"
#include <map>
#include <set>

namespace CKWTQuestReconcile {
namespace G = CKWTQuestGraph;

struct Snapshot {
    std::wstring questEditorId;
    CKWTQuest::CardKind kind{CKWTQuest::CardKind::Stage};
    std::vector<CKWTQuest::Card> cards;
    bool complete{};
};

enum class Presence { Matched, GraphOnly, NativeOnly };
struct Item {
    Presence presence{};
    std::uint16_t index{};
    std::uint32_t node{}; // Zero for native rows that have no graph node.
};
struct Result {
    bool ok{};
    std::wstring error;
    std::vector<Item> items;
    std::vector<CKWTQuest::Card> missingCards;
    std::size_t matched{}, graphOnly{}, nativeOnly{};
};

inline std::wstring_view Name(Presence presence) {
    switch (presence) {
    case Presence::Matched: return L"Index present on captured native page";
    case Presence::GraphOnly: return L"Graph draft / index absent from captured native page";
    case Presence::NativeOnly: return L"Native row has no graph node";
    }
    return L"Unknown";
}

// Matching means index presence only. It cannot establish stable record identity,
// diagnose renumbering, or establish the state of a different native page.
inline Result Compare(const G::Document& graph, const Snapshot& snapshot) {
    Result result;
    const auto fail = [&](const wchar_t* message) {
        result.error = message;
        return result;
    };
    if (!snapshot.complete)
        return fail(L"The native page snapshot is incomplete; refresh it before comparing.");
    if (snapshot.kind != CKWTQuest::CardKind::Stage && snapshot.kind != CKWTQuest::CardKind::Objective)
        return fail(L"Only a native Quest Stages or Quest Objectives snapshot can be compared.");
    const CKWTQuest::Card scope{snapshot.kind, snapshot.questEditorId, 0, {}, {}};
    if (!CKWTQuest::Valid(scope) || !CKWTQuest::SameQuest(scope, graph.questEditorId))
        return fail(L"The native snapshot belongs to a different or unnamed quest.");
    if (snapshot.cards.size() > G::MaxNodes)
        return fail(L"The native snapshot exceeds the workspace row limit.");
    if (!G::Detail::Structural(graph))
        return fail(L"The graph document is malformed; no comparison was performed.");

    std::map<std::uint16_t, const CKWTQuest::Card*> native;
    for (const auto& card : snapshot.cards) {
        if (!CKWTQuest::Valid(card) || card.kind != snapshot.kind ||
            !CKWTQuest::SameQuest(card, snapshot.questEditorId) ||
            (card.kind == CKWTQuest::CardKind::Stage && card.index == 65535) ||
            !native.emplace(card.index, &card).second)
            return fail(L"The native snapshot contains a malformed, out-of-scope or duplicate row.");
    }
    const auto kind = snapshot.kind == CKWTQuest::CardKind::Stage ? G::NodeKind::Stage : G::NodeKind::Objective;
    std::map<std::uint16_t, std::uint32_t> nodes;
    for (const auto& node : graph.nodes) {
        if (node.kind == kind && !nodes.emplace(node.index, node.id).second)
            return fail(L"The graph has duplicate indices in this page's node kind; resolve them before comparing.");
    }
    for (const auto& [index, id] : nodes) {
        const bool present = native.contains(index);
        result.items.push_back({present ? Presence::Matched : Presence::GraphOnly, index, id});
        if (present) ++result.matched;
        else ++result.graphOnly;
    }
    for (const auto& [index, card] : native) {
        if (nodes.contains(index)) continue;
        result.items.push_back({Presence::NativeOnly, index, 0});
        result.missingCards.push_back(*card);
        ++result.nativeOnly;
    }
    result.ok = true;
    return result;
}
} // namespace CKWTQuestReconcile
