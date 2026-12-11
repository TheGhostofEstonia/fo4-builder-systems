#include "quest_cards.h"
#include <cstdio>
#include <cstdlib>

using namespace CKWTQuest;
namespace {
int checks = 0;
void Check(bool result, int line) {
    ++checks;
    if (!result) { std::fprintf(stderr, "FAIL at line %d\n", line); std::exit(1); }
}
#define CHECK(...) Check((__VA_ARGS__), __LINE__)

Card Numbered(CardKind kind, std::wstring quest, std::uint16_t index) {
    return {kind, std::move(quest), index, {}, {}};
}
void RoundTrip(const Card& card) {
    const auto encoded = Encode(card);
    CHECK(encoded.has_value());
    const auto decoded = Decode(*encoded);
    CHECK(decoded && *decoded == card);
    std::wstring crlf;
    for (wchar_t c : *encoded) { if (c == L'\n') crlf += L'\r'; crlf += c; }
    CHECK(Decode(crlf) == decoded);
}
}

int main() {
    auto stage = Numbered(CardKind::Stage, L"1Quest_Main", 0);
    auto objective = Numbered(CardKind::Objective, L"1QUEST_main", 65535);
    Card reference{CardKind::Reference, {}, 0, L"T\u00f6\u00f6koda \u65e5\u672c",
                   L"Door \u00e4\u00f6\u00fc \U0001f6aa [00001234]"};
    RoundTrip(stage); RoundTrip(objective); RoundTrip(reference);
    RoundTrip(Numbered(CardKind::Stage, L"_", 65535));
    RoundTrip(Numbered(CardKind::Objective, std::wstring(99, L'9'), 0));
    Card maxLabels{CardKind::Reference, {}, 0, std::wstring(1024, L'\u65e5'), std::wstring(1024, L'x')};
    RoundTrip(maxLabels);
    CHECK(SameQuest(stage, objective));
    CHECK(SameQuest(objective, stage));
    CHECK(!SameQuest(stage, L"AnotherQuest"));
    CHECK(!SameQuest(stage, L"1Quest_Main_"));
    CHECK(!SameQuest(reference, reference));
    CHECK(!SameQuest(stage, L"1Quest_Main\n"));
    CHECK(Fragment(stage, L"1quest_main") == L"SetStage(0)");
    CHECK(Fragment(Numbered(CardKind::Stage, L"Q", 65535), L"q") == L"SetStage(65535)");
    CHECK(Fragment(objective, L"1quest_main", ObjectiveAction::Show) == L"SetObjectiveDisplayed(65535, true)");
    CHECK(Fragment(objective, L"1quest_main", ObjectiveAction::Complete) == L"SetObjectiveCompleted(65535, true)");
    CHECK(Fragment(objective, L"1quest_main", ObjectiveAction::Fail) == L"SetObjectiveFailed(65535, true)");
    CHECK(!Fragment(stage, L"WrongQuest"));
    CHECK(!Fragment(stage, stage.questEditorId, ObjectiveAction::Show));
    CHECK(!Fragment(objective, objective.questEditorId));
    CHECK(!Fragment(objective, objective.questEditorId, static_cast<ObjectiveAction>(999)));
    CHECK(!Fragment(reference, L"Q", ObjectiveAction::Show));

    for (std::wstring_view invalid : {L"", L"Q-X", L"Q X", L"Q.X", L"\u00c4Q", L"Q\nSetStage(3)", L"Q\t"}) {
        auto card = stage; card.questEditorId = invalid;
        CHECK(!Encode(card)); CHECK(!Fragment(card, invalid));
    }
    auto bad = stage; bad.questEditorId.assign(100, L'Q'); CHECK(!Encode(bad));
    bad = stage; bad.kind = static_cast<CardKind>(999); CHECK(!Encode(bad));
    bad = stage; bad.nativeCellDisplay = L"Unexpected"; CHECK(!Encode(bad));
    bad = reference; bad.questEditorId = L"Q"; CHECK(!Encode(bad));
    bad = reference; bad.index = 1; CHECK(!Encode(bad));
    bad = reference; bad.nativeCellDisplay.clear(); CHECK(!Encode(bad));
    bad = reference; bad.referenceDisplay.clear(); CHECK(!Encode(bad));
    bad = maxLabels; bad.referenceDisplay += L'x'; CHECK(!Encode(bad));
    bad = maxLabels; bad.nativeCellDisplay += L'x'; CHECK(!Encode(bad));

    for (wchar_t control : {L'\0', L'\n', L'\r', L'\t', wchar_t(0x1f), wchar_t(0x7f),
                            wchar_t(0x85), wchar_t(0x9f), wchar_t(0x2028), wchar_t(0x2029)}) {
        bad = reference; bad.nativeCellDisplay += control; CHECK(!Encode(bad));
        bad = reference; bad.referenceDisplay += control; CHECK(!Encode(bad));
    }
    bad = reference; bad.referenceDisplay = std::wstring(1, wchar_t(0xd800)); CHECK(!Encode(bad));
    bad.referenceDisplay = std::wstring(1, wchar_t(0xdc00)); CHECK(!Encode(bad));
    bad.referenceDisplay = {wchar_t(0xd800), L'A'}; CHECK(!Encode(bad));

    const std::wstring prefix = L"CKWT Quest Card v1\nkind=stage\nquest=Q\nindex=";
    for (std::wstring_view number : {L"", L"65536", L"99999", L"4294967296", L"-1", L"+1",
                                     L"1.0", L" 1", L"1 ", L"0x10", L"1e2", L"1;SetStage(9)"})
        CHECK(!Decode(prefix + std::wstring(number)));
    CHECK(Decode(prefix + L"0")->index == 0);
    CHECK(Decode(prefix + L"65535")->index == 65535);
    const auto encoded = *Encode(stage);
    CHECK(!Decode(encoded + L"\n"));
    CHECK(!Decode(encoded + L"\nextra=unaccepted"));
    CHECK(!Decode(encoded + L"\r"));
    CHECK(!Decode(encoded + std::wstring(1, L'\0')));
    CHECK(!Decode(L"CKWT Quest Card v2\nkind=stage\nquest=Q\nindex=1"));
    CHECK(!Decode(L"CKWT Quest Card v1\nkind=action\nquest=Q\nindex=1"));
    CHECK(!Decode(L"CKWT Quest Card v1\nkind=Stage\nquest=Q\nindex=1"));
    CHECK(!Decode(L"CKWT Quest Card v1\nkind=reference\nquest=Q\nindex=1"));
    CHECK(!Decode(L"CKWT Quest Card v1\nkind=stage\ncell=C\nreference=R"));
    CHECK(!Decode(L"CKWT Quest Card v1\nkind=reference\ncell=C\nreference=R\nindex=1"));
    CHECK(!Decode(L"CKWT Quest Card v1\nkind=reference\ncell=C\rkind=stage\nreference=R"));
    CHECK(!Decode(L"CKWT Quest Card v1\nkind=stage\nindex=1\nquest=Q"));
    CHECK(!Decode(std::wstring(MaxPayloadCharacters, L'x')));
    CHECK(!Decode(std::wstring(MaxPayloadCharacters + 1, L'x')));
    // Every proper prefix of the canonical index-zero card lacks a required field/value.
    for (std::size_t i = 0; i < encoded.size(); ++i) CHECK(!Decode(std::wstring_view(encoded).substr(0, i)));
    auto injection = reference; injection.referenceDisplay = L"Door\nkind=stage\nquest=Q\nindex=9";
    CHECK(!Encode(injection));
    std::puts("PASS: bounded quest-card codec, Unicode labels, numeric limits, malformed payload rejection and context-bound fragments.");
    std::printf("Checks: %d. Native CK UI integration not exercised.\n", checks);
}
