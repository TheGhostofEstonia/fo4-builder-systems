// Pure clipboard/palette data. No CK pointers, record access or script execution.
#pragma once
#include <array>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <utility>

namespace CKWTQuest {
enum class CardKind { Stage, Objective, Reference };
enum class ObjectiveAction { Show, Complete, Fail };

struct Card {
    CardKind kind{CardKind::Stage};
    std::wstring questEditorId;
    std::uint16_t index{};
    std::wstring nativeCellDisplay;
    std::wstring referenceDisplay;
    bool operator==(const Card&) const = default;
};

inline constexpr std::wstring_view Header = L"CKWT Quest Card v1";
inline constexpr std::size_t MaxPayloadCharacters = 8192;
inline constexpr std::size_t MaxQuestCharacters = 99;
inline constexpr std::size_t MaxLabelCharacters = 1024;

inline bool ValidQuestId(std::wstring_view id) {
    if (id.empty() || id.size() > MaxQuestCharacters) return false;
    for (wchar_t c : id)
        if (!((c >= L'a' && c <= L'z') || (c >= L'A' && c <= L'Z') ||
              (c >= L'0' && c <= L'9') || c == L'_')) return false;
    return true;
}

inline bool ValidLabel(std::wstring_view label) {
    if (label.empty() || label.size() > MaxLabelCharacters) return false;
    for (std::size_t i = 0; i < label.size(); ++i) {
        auto c = static_cast<std::uint32_t>(label[i]);
        // Reject C0/C1 controls and the Unicode line/paragraph separators.
        if (c < 0x20 || (c >= 0x7f && c <= 0x9f) || c == 0x2028 || c == 0x2029)
            return false;
        if constexpr (sizeof(wchar_t) == 2) {
            if (c >= 0xd800 && c <= 0xdbff) {
                if (++i == label.size()) return false;
                c = static_cast<std::uint32_t>(label[i]);
                if (c < 0xdc00 || c > 0xdfff) return false;
            } else if (c >= 0xdc00 && c <= 0xdfff) return false;
        } else if (c > 0x10ffff || (c >= 0xd800 && c <= 0xdfff)) return false;
    }
    return true;
}

inline bool Valid(const Card& card) {
    switch (card.kind) {
    case CardKind::Stage:
    case CardKind::Objective:
        return ValidQuestId(card.questEditorId) && card.nativeCellDisplay.empty() &&
               card.referenceDisplay.empty();
    case CardKind::Reference:
        return card.questEditorId.empty() && card.index == 0 &&
               ValidLabel(card.nativeCellDisplay) && ValidLabel(card.referenceDisplay);
    }
    return false;
}

// Excludes the terminating CF_UNICODETEXT NUL. LF is canonical; Decode also
// accepts CRLF separators. There is no escaping and labels cannot contain lines.
inline std::optional<std::wstring> Encode(const Card& card) {
    if (!Valid(card)) return std::nullopt;
    std::wstring text(Header);
    switch (card.kind) {
    case CardKind::Stage: text += L"\nkind=stage\nquest="; break;
    case CardKind::Objective: text += L"\nkind=objective\nquest="; break;
    case CardKind::Reference:
        text += L"\nkind=reference\ncell=" + card.nativeCellDisplay +
                L"\nreference=" + card.referenceDisplay;
        if (text.size() > MaxPayloadCharacters) return std::nullopt;
        return text;
    }
    text += card.questEditorId + L"\nindex=" + std::to_wstring(card.index);
    if (text.size() > MaxPayloadCharacters) return std::nullopt;
    return text;
}

inline std::optional<Card> Decode(std::wstring_view text) {
    if (text.empty() || text.size() > MaxPayloadCharacters) return std::nullopt;
    std::array<std::wstring_view, 4> lines;
    for (std::size_t i = 0; i < lines.size(); ++i) {
        const auto newline = text.find(L'\n');
        if (i + 1 == lines.size()) {
            if (newline != std::wstring_view::npos) return std::nullopt;
            lines[i] = text;
        } else {
            if (newline == std::wstring_view::npos) return std::nullopt;
            lines[i] = text.substr(0, newline);
            if (lines[i].ends_with(L'\r')) lines[i].remove_suffix(1);
            text.remove_prefix(newline + 1);
        }
    }
    if (lines[0] != Header) return std::nullopt;
    Card card;
    if (lines[1] == L"kind=stage") card.kind = CardKind::Stage;
    else if (lines[1] == L"kind=objective") card.kind = CardKind::Objective;
    else if (lines[1] == L"kind=reference") card.kind = CardKind::Reference;
    else return std::nullopt;

    if (card.kind == CardKind::Reference) {
        if (!lines[2].starts_with(L"cell=") || !lines[3].starts_with(L"reference="))
            return std::nullopt;
        card.nativeCellDisplay = lines[2].substr(5);
        card.referenceDisplay = lines[3].substr(10);
    } else {
        if (!lines[2].starts_with(L"quest=") || !lines[3].starts_with(L"index="))
            return std::nullopt;
        card.questEditorId = lines[2].substr(6);
        const auto number = lines[3].substr(6);
        if (number.empty() || number.size() > 5) return std::nullopt;
        std::uint32_t index = 0;
        for (wchar_t c : number) {
            if (c < L'0' || c > L'9') return std::nullopt;
            index = index * 10 + static_cast<std::uint32_t>(c - L'0');
        }
        if (index > 65535) return std::nullopt;
        card.index = static_cast<std::uint16_t>(index);
    }
    return Valid(card) ? std::optional<Card>(std::move(card)) : std::nullopt;
}

inline bool SameQuest(const Card& card, std::wstring_view questEditorId) {
    if (!Valid(card) || card.kind == CardKind::Reference || !ValidQuestId(questEditorId) ||
        card.questEditorId.size() != questEditorId.size()) return false;
    const auto lower = [](wchar_t c) { return c >= L'A' && c <= L'Z' ? c + (L'a' - L'A') : c; };
    for (std::size_t i = 0; i < questEditorId.size(); ++i)
        if (lower(card.questEditorId[i]) != lower(questEditorId[i])) return false;
    return true;
}

inline bool SameQuest(const Card& left, const Card& right) {
    return Valid(right) && right.kind != CardKind::Reference && SameQuest(left, right.questEditorId);
}

// Only for a fragment whose native owner is the supplied Quest. The caller must
// establish that context; this function neither discovers it nor executes code.
inline std::optional<std::wstring> Fragment(
    const Card& card, std::wstring_view ownerQuest,
    std::optional<ObjectiveAction> action = std::nullopt) {
    if (!SameQuest(card, ownerQuest)) return std::nullopt;
    if (card.kind == CardKind::Stage) {
        if (action) return std::nullopt;
        return L"SetStage(" + std::to_wstring(card.index) + L")";
    }
    if (card.kind != CardKind::Objective || !action) return std::nullopt;
    std::wstring_view call;
    switch (*action) {
    case ObjectiveAction::Show: call = L"SetObjectiveDisplayed"; break;
    case ObjectiveAction::Complete: call = L"SetObjectiveCompleted"; break;
    case ObjectiveAction::Fail: call = L"SetObjectiveFailed"; break;
    default: return std::nullopt;
    }
    return std::wstring(call) + L"(" + std::to_wstring(card.index) + L", true)";
}
} // namespace CKWTQuest
