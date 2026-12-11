#include "quest_graph_reconcile.h"
#include <cstdio>
#include <cstdlib>

namespace G = CKWTQuestGraph;
namespace R = CKWTQuestReconcile;
namespace C = CKWTQuest;
namespace {
unsigned checks{};
void Check(bool value, int line) {
    ++checks;
    if (!value) { std::fprintf(stderr, "FAIL at line %d\n", line); std::exit(1); }
}
#define CHECK(...) Check((__VA_ARGS__), __LINE__)
C::Card Card(C::CardKind kind, std::uint16_t index, const wchar_t* quest = L"ReconcileQuest") {
    return {kind, quest, index, {}, {}};
}
void EmptyAndScope() {
    auto graph = G::EmptyTemplate(L"ReconcileQuest");
    R::Snapshot snapshot{graph.questEditorId, C::CardKind::Stage, {}, true};
    auto result = R::Compare(graph, snapshot);
    CHECK(result.ok && result.items.empty() && result.missingCards.empty());
    const auto stage = G::AddNode(graph, G::NodeKind::Stage).id;
    graph.Find(stage)->index = 7;
    const auto objective = G::AddNode(graph, G::NodeKind::Objective).id;
    graph.Find(objective)->index = 7;
    snapshot.cards = {Card(C::CardKind::Stage, 7), Card(C::CardKind::Stage, 20)};
    result = R::Compare(graph, snapshot);
    CHECK(result.ok && result.matched == 1 && result.graphOnly == 0 && result.nativeOnly == 1);
    CHECK(result.items.size() == 2 && result.items[0].node == stage);
    CHECK(result.items[1].presence == R::Presence::NativeOnly && result.items[1].node == 0);
    CHECK(result.missingCards == std::vector<C::Card>{Card(C::CardKind::Stage, 20)});
    snapshot.kind = C::CardKind::Objective;
    snapshot.cards = {Card(C::CardKind::Objective, 7)};
    result = R::Compare(graph, snapshot);
    CHECK(result.ok && result.matched == 1 && result.items.size() == 1 && result.items[0].node == objective);
    snapshot.cards.clear();
    result = R::Compare(graph, snapshot);
    CHECK(result.ok && result.graphOnly == 1 && result.items[0].node == objective);
    CHECK(result.items[0].presence == R::Presence::GraphOnly && result.missingCards.empty());
    const auto before = G::Encode(graph);
    (void)R::Compare(graph, snapshot);
    CHECK(G::Encode(graph) == before); // Reconciliation never mutates graph/native records.
    snapshot.questEditorId = L"reconcilequest";
    CHECK(R::Compare(graph, snapshot).ok);
    snapshot.questEditorId = L"OtherQuest";
    CHECK(!R::Compare(graph, snapshot).ok);
}
void Malformed() {
    auto graph = G::EmptyTemplate(L"ReconcileQuest");
    R::Snapshot good{graph.questEditorId, C::CardKind::Stage, {Card(C::CardKind::Stage, 10)}, true};
    auto expectFailure = [&](R::Snapshot snapshot) {
        auto result = R::Compare(graph, snapshot);
        CHECK(!result.ok && !result.error.empty() && result.items.empty() && result.missingCards.empty());
    };
    auto broken = good; broken.complete = false; expectFailure(broken);
    broken = good; broken.kind = C::CardKind::Reference; expectFailure(broken);
    broken = good; broken.kind = static_cast<C::CardKind>(99); expectFailure(broken);
    broken = good; broken.questEditorId.clear(); expectFailure(broken);
    broken = good; broken.cards.push_back(broken.cards[0]); expectFailure(broken);
    broken = good; broken.cards[0].kind = C::CardKind::Objective; expectFailure(broken);
    broken = good; broken.cards[0].questEditorId = L"OtherQuest"; expectFailure(broken);
    broken = good; broken.cards[0].nativeCellDisplay = L"not a row"; expectFailure(broken);
    broken = good; broken.cards[0].index = 65535; expectFailure(broken);
    broken = good; broken.cards.resize(G::MaxNodes + 1, broken.cards[0]); expectFailure(broken);
    const auto first = G::AddNode(graph, G::NodeKind::Stage).id;
    const auto second = G::AddNode(graph, G::NodeKind::Stage).id;
    graph.Find(second)->index = graph.Find(first)->index;
    CHECK(!R::Compare(graph, good).ok);
    graph.Find(second)->index = 20;
    const auto action = G::AddNode(graph, G::NodeKind::Action).id;
    graph.Find(action)->target = 0; // Incomplete semantic drafts can still reconcile indices.
    CHECK(R::Compare(graph, good).ok);
    graph.nextId = 0;
    CHECK(!R::Compare(graph, good).ok);
}
void ExtremesAndDrafts() {
    auto graph = G::EmptyTemplate(L"ReconcileQuest");
    const auto first = G::AddNode(graph, G::NodeKind::Objective).id;
    graph.Find(first)->index = 0;
    const auto last = G::AddNode(graph, G::NodeKind::Objective).id;
    graph.Find(last)->index = 65535; // None sentinel applies only to stages.
    const auto draft = G::AddNode(graph, G::NodeKind::Objective).id;
    graph.Find(draft)->index = 12;
    R::Snapshot snapshot{graph.questEditorId, C::CardKind::Objective,
        {Card(C::CardKind::Objective, 0), Card(C::CardKind::Objective, 65535)}, true};
    auto result = R::Compare(graph, snapshot);
    CHECK(result.ok && result.matched == 2 && result.graphOnly == 1 && result.nativeOnly == 0);
    CHECK(result.items[0].index == 0 && result.items[1].index == 12 && result.items[2].index == 65535);
    CHECK(!R::Name(R::Presence::Matched).empty());
    CHECK(!R::Name(R::Presence::GraphOnly).empty());
    CHECK(!R::Name(R::Presence::NativeOnly).empty());
}
}
int main() {
    EmptyAndScope(); Malformed(); ExtremesAndDrafts();
    std::printf("Quest reconciliation model: %u checks passed\n", checks);
    return 0;
}
