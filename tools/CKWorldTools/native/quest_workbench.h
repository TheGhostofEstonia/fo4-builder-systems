// Native quest-authoring convenience UI. CK retains record and script ownership.
#pragma once
#include <windows.h>
#include <windowsx.h>
#include <commctrl.h>
#include <algorithm>
#include <cstring>
#include <map>
#include <iterator>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <vector>
#include "quest_cards.h"
#include "quest_bindings.h"
#include "quest_graph_reconcile.h"
#include "quest_graph_ui.h"

namespace CKWTQuestUI {
using CKWTQuest::Card;
using CKWTQuest::CardKind;
using CKWTQuest::ObjectiveAction;
using CKWTQuest::Owner;
using CKWTQuest::NativeDialogKind;
using CKWTQuest::RecordTokenReader;
using CKWTQuest::StageQuestCheck;
using LogFn = void(*)(const std::wstring&);
constexpr UINT OpenCommand = 64005;
constexpr UINT OpenButton = 64800;
constexpr UINT_PTR PageSubclass = 0x434b5710, RootSubclass = 0x434b5711;
constexpr UINT_PTR FieldSubclass = 0x434b5712, CardListSubclass = 0x434b5713;
constexpr UINT_PTR KeySubclass = 0x434b5714;
constexpr wchar_t WindowClass[] = L"CKWT.QuestWorkbench.1";
enum Control : UINT {
    Pages = 64810, Navigate, PinStage, PinObjective, PinReference, Copy, Paste,
    Remove, Cards, Action, Insert, Help, Status, Heading, Instructions, Graph, ImportPage
};

struct Workbench {
    Owner owner{};
    HWND tab{}, window{}, graph{};
    std::uint64_t generation{};
    std::vector<Card> cards;
    std::wstring questId;
};
struct Page { NativeDialogKind kind{}; };
struct Field {
    enum class Kind { Begin, End, Phase, Reference, Fragment } kind{};
    HWND dialog{};
    bool suppressPasteCharacter{};
};
inline HMODULE Module{};
inline HWND Main{}, LastQuest{}, LastField{};
inline DWORD Thread{};
inline LogFn Log{};
inline std::map<HWND, std::unique_ptr<Workbench>> Workbenches;
inline std::map<HWND, Page> NativePages;
inline std::map<HWND, Field> Fields;
inline std::optional<Card> Dragging;
inline HWND DragSource{}, DragWorkbench{};
inline std::uint64_t NextGeneration{};
inline RecordTokenReader ReadRecordToken{};
inline StageQuestCheck CheckStageQuest{};

inline LRESULT CALLBACK WindowProc(HWND, UINT, WPARAM, LPARAM);
inline LRESULT CALLBACK PageProc(HWND, UINT, WPARAM, LPARAM, UINT_PTR, DWORD_PTR);
inline LRESULT CALLBACK RootProc(HWND, UINT, WPARAM, LPARAM, UINT_PTR, DWORD_PTR);
inline LRESULT CALLBACK FieldProc(HWND, UINT, WPARAM, LPARAM, UINT_PTR, DWORD_PTR);
inline void OpenFor(Workbench&);
inline void OpenGraph(Workbench&);
inline void Observe(HWND, HMODULE, HWND, DWORD, LogFn, RecordTokenReader, StageQuestCheck);

inline bool Local(HWND h) {
    DWORD pid{};
    return h && IsWindow(h) && GetCurrentThreadId() == Thread &&
        GetWindowThreadProcessId(h, &pid) == Thread && pid == GetCurrentProcessId();
}
inline std::wstring Text(HWND h, int maximum = 1024) {
    if (!Local(h)) return {};
    const int n = GetWindowTextLengthW(h);
    if (n < 0 || n > maximum) return {};
    std::wstring text(static_cast<size_t>(n) + 1, L'\0');
    const int got = GetWindowTextW(h, text.data(), n + 1);
    text.resize(static_cast<size_t>((std::max)(0, got)));
    return text;
}
inline std::wstring QuestId(const Workbench& b) {
    auto id = CKWTQuest::OwnerQuestId(b.owner);
    return id ? *id : std::wstring{};
}
inline Workbench* OwnerOf(HWND from) {
    // Explicit parent/owner links support CKPE floating windows too. Never infer
    // ownership from a scene's or INFO's own Editor ID field.
    std::vector<HWND> pending{from};
    std::set<HWND> seen;
    for (size_t i = 0; i < pending.size() && seen.size() < 64; ++i) {
        HWND h = pending[i];
        if (!Local(h) || !seen.insert(h).second || h == Main) continue;
        auto found = Workbenches.find(h);
        if (found != Workbenches.end()) return found->second.get();
        if (HWND logical=CKWTQuestGraphUI::LogicalOwner(h); logical && logical!=h)
            pending.push_back(logical);
        HWND parent = GetParent(h), owner = GetWindow(h, GW_OWNER);
        if (parent) pending.push_back(parent);
        if (owner && owner != parent) pending.push_back(owner);
    }
    return nullptr;
}
inline void Say(HWND window, const std::wstring& message) {
    if (Local(window)) SetDlgItemTextW(window, Status, message.c_str());
}
inline void SayNative(HWND native, const std::wstring& message) {
    if (auto* b = OwnerOf(native)) Say(b->window, message);
}
inline std::optional<std::wstring> TabText(HWND tab, int index) {
    wchar_t text[160]{};
    TCITEMW item{}; item.mask = TCIF_TEXT; item.pszText = text; item.cchTextMax = 160;
    if (!Local(tab) || !TabCtrl_GetItem(tab, index, &item)) return std::nullopt;
    return std::wstring(text);
}
inline bool QuestTabs(HWND tab) {
    if (!Local(tab)) return false;
    const int count = TabCtrl_GetItemCount(tab);
    if (count < 3 || count > 64) return false;
    bool data = false, stages = false, aliases = false;
    for (int i = 0; i < count; ++i) if (auto text = TabText(tab, i)) {
        data |= *text == L"Quest Data";
        stages |= *text == L"Quest Stages";
        aliases |= *text == L"Quest Aliases";
    }
    return data && stages && aliases;
}
inline std::pair<HWND, HWND> QuestShell(HWND page) {
    // CK clones the active template's controls directly into the stable root.
    for (HWND parent = page; Local(parent) && parent != Main; parent = GetParent(parent)) {
        HWND tab = GetDlgItem(parent, 1777);
        if (QuestTabs(tab)) return {parent, tab};
        // The container ID is shared by most stock forms; retain class/label
        // discovery for layouts which give the native tab a different ID.
        for (HWND child = GetWindow(parent, GW_CHILD); child; child = GetWindow(child, GW_HWNDNEXT)) {
            wchar_t cls[64]{}; GetClassNameW(child, cls, 64);
            if (!_wcsicmp(cls, WC_TABCONTROLW) && QuestTabs(child)) return {parent, child};
        }
    }
    return {};
}
inline int Scale(HWND h, int n) {
    using GetDpi = UINT(WINAPI*)(HWND);
    static auto getDpi = reinterpret_cast<GetDpi>(GetProcAddress(GetModuleHandleW(L"user32.dll"), "GetDpiForWindow"));
    return MulDiv(n, getDpi && h ? static_cast<int>(getDpi(h)) : 96, 96);
}
inline void DataButton(HWND root) {
    HWND anchor = GetDlgItem(root, 5631), count = GetDlgItem(root, 2161);
    HWND button = GetDlgItem(root, OpenButton);
    if (button && !GetPropW(button, L"CKWT.Quest.WorkbenchButton")) return;
    if (!Local(anchor) || !Local(count)) { if (button) ShowWindow(button, SW_HIDE); return; }
    RECT r{}, countRect{}, client{};
    GetWindowRect(anchor, &r); MapWindowPoints(nullptr, root, reinterpret_cast<POINT*>(&r), 2);
    GetWindowRect(count, &countRect); MapWindowPoints(nullptr, root, reinterpret_cast<POINT*>(&countRect), 2);
    const int height = r.bottom - r.top;
    r.top = countRect.bottom + Scale(root, 6); r.bottom = r.top + height;
    GetClientRect(root, &client);
    bool clear = height > 0 && r.left >= 0 && r.right <= client.right && r.bottom <= client.bottom;
    // Anchor to live cloned controls, not template coordinates. The blank row
    // can change with a native layout extension; never cover another control.
    for (HWND child = GetWindow(root, GW_CHILD); clear && child; child = GetWindow(child, GW_HWNDNEXT)) {
        if (child == button || !(GetWindowLongPtrW(child, GWL_STYLE) & WS_VISIBLE)) continue;
        wchar_t cls[64]{}; GetClassNameW(child, cls, 64);
        if (!_wcsicmp(cls, WC_TABCONTROLW) ||
            (!_wcsicmp(cls, L"Button") && (GetWindowLongPtrW(child, GWL_STYLE) & BS_TYPEMASK) == BS_GROUPBOX)) continue;
        RECT other{}, overlap{}; GetWindowRect(child, &other);
        MapWindowPoints(nullptr, root, reinterpret_cast<POINT*>(&other), 2);
        if (IntersectRect(&overlap, &r, &other)) clear = false;
    }
    if (!clear) { if (button) ShowWindow(button, SW_HIDE); return; }
    if (!button) {
        button = CreateWindowExW(0, L"BUTTON", L"Quest Workbench...", WS_CHILD | WS_TABSTOP | BS_PUSHBUTTON,
            r.left, r.top, r.right-r.left, height, root,
            reinterpret_cast<HMENU>(static_cast<UINT_PTR>(OpenButton)), Module, nullptr);
        if (!button) return;
        SetPropW(button, L"CKWT.Quest.WorkbenchButton", reinterpret_cast<HANDLE>(1));
        SendMessageW(button, WM_SETFONT, SendMessageW(anchor, WM_GETFONT, 0, 0), TRUE);
    }
    SetWindowPos(button, nullptr, r.left, r.top, r.right-r.left, height,
                 SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW);
}
inline std::optional<Card> Clipboard(HWND owner) {
    if (!OpenClipboard(owner)) return std::nullopt;
    std::optional<Card> result;
    HANDLE data = GetClipboardData(CF_UNICODETEXT);
    const SIZE_T bytes = data ? GlobalSize(data) : 0;
    if (bytes >= sizeof(wchar_t) && bytes <= 1024 * 1024 && bytes % sizeof(wchar_t) == 0) {
        if (auto* text = static_cast<const wchar_t*>(GlobalLock(data))) {
            const size_t cap = (std::min)(static_cast<size_t>(bytes / sizeof(wchar_t)),
                                         CKWTQuest::MaxPayloadCharacters + 1);
            size_t n = 0; while (n < cap && text[n]) ++n;
            if (n < cap) result = CKWTQuest::Decode(std::wstring_view(text, n));
            GlobalUnlock(data);
        }
    }
    CloseClipboard();
    return result;
}
inline bool CopyCard(HWND owner, const Card& card) {
    auto text = CKWTQuest::Encode(card);
    if (!text) return false;
    const size_t bytes = (text->size() + 1) * sizeof(wchar_t);
    HGLOBAL memory = GlobalAlloc(GMEM_MOVEABLE, bytes);
    if (!memory) return false;
    auto* destination = GlobalLock(memory);
    if (!destination) { GlobalFree(memory); return false; }
    std::memcpy(destination, text->c_str(), bytes); GlobalUnlock(memory);
    if (!OpenClipboard(owner)) { GlobalFree(memory); return false; }
    const bool ok = EmptyClipboard() && SetClipboardData(CF_UNICODETEXT, memory);
    CloseClipboard();
    if (!ok) GlobalFree(memory);
    return ok;
}
inline void FillCards(Workbench& b) {
    HWND list = GetDlgItem(b.window, Cards);
    if (!Local(list)) return;
    ListView_DeleteAllItems(list);
    for (size_t i = 0; i < b.cards.size(); ++i) {
        const auto& card = b.cards[i];
        const wchar_t* kind = card.kind == CardKind::Stage ? L"Stage" :
                              card.kind == CardKind::Objective ? L"Objective" : L"Reference";
        LVITEMW row{}; row.mask = LVIF_TEXT; row.iItem = static_cast<int>(i);
        row.pszText = const_cast<wchar_t*>(kind);
        ListView_InsertItem(list, &row);
        std::wstring value = card.kind == CardKind::Reference ? card.referenceDisplay : std::to_wstring(card.index);
        std::wstring scope = card.kind == CardKind::Reference ? card.nativeCellDisplay : card.questEditorId;
        ListView_SetItemText(list, row.iItem, 1, value.data());
        ListView_SetItemText(list, row.iItem, 2, scope.data());
    }
}
inline void RefreshScope(Workbench& b) {
    const auto token = b.owner.readToken && Local(b.owner.questRoot) ? b.owner.readToken(b.owner.questRoot) : 0;
    if (token != b.owner.recordToken) {
        b.owner.recordToken = token;
        b.owner.questEditorId.clear();
        b.generation = ++NextGeneration;
    }
    // This field only exists on Quest Data. Cache its value before the native
    // tab switch deletes it; the opaque original-form token guards other tabs.
    if (CKWTQuest::DetectNativeDialog(b.owner.questRoot) == NativeDialogKind::QuestData) {
        auto id = Text(GetDlgItem(b.owner.questRoot, 5500), 99);
        b.owner.questEditorId = CKWTQuest::ValidQuestId(id) ? id : std::wstring{};
    }
    auto current = QuestId(b);
    if (current != b.questId) {
        // A graph contains editable draft data, not native pointers. Its owner
        // must preserve recovery data before a reused quest shell invalidates it.
        if (Local(b.window)) CKWTQuestGraphUI::Close(b.window);
        b.graph = nullptr;
        b.questId = current;
        // A native dialog may be reused for another record. Reference cards are
        // independent of quests; quest-local data must be repinned.
        std::erase_if(b.cards, [](const Card& c) { return c.kind != CardKind::Reference; });
        FillCards(b);
    }
    if (Local(b.window)) {
        std::wstring heading = b.questId.empty() ? L"Quest Workbench - no named quest" : L"Quest Workbench - " + b.questId;
        SetWindowTextW(b.window, heading.c_str());
        SetDlgItemTextW(b.window, Heading, heading.c_str());
    }
}
inline void AddCard(Workbench& b, Card card) {
    RefreshScope(b);
    if (!CKWTQuest::Valid(card)) { Say(b.window, L"This selection cannot be represented as a valid card."); return; }
    if (card.kind != CardKind::Reference && !CKWTQuest::SameQuest(card, b.questId)) {
        Say(b.window, L"This card belongs to another quest. Open that quest to use its stages or objectives."); return;
    }
    auto found = std::find(b.cards.begin(), b.cards.end(), card);
    if (found == b.cards.end()) {
        if (b.cards.size() >= 256) { Say(b.window, L"The tray has 256 cards. Remove unused cards before pinning more."); return; }
        b.cards.push_back(std::move(card)); FillCards(b);
        found = std::prev(b.cards.end());
    }
    if (Local(b.graph)) CKWTQuestGraphUI::AddCard(b.graph, *found);
    const int index = static_cast<int>(std::distance(b.cards.begin(), found));
    HWND list = GetDlgItem(b.window, Cards);
    ListView_SetItemState(list, index, LVIS_SELECTED | LVIS_FOCUSED, LVIS_SELECTED | LVIS_FOCUSED);
    ListView_EnsureVisible(list, index, FALSE);
    Say(b.window, L"Card ready. Drag it to a matching native field, or copy it and paste at that field.");
}
inline std::optional<Card> Selected(Workbench& b) {
    const int index = ListView_GetNextItem(GetDlgItem(b.window, Cards), -1, LVNI_SELECTED);
    return index >= 0 && static_cast<size_t>(index) < b.cards.size() ?
        std::optional<Card>(b.cards[static_cast<size_t>(index)]) : std::nullopt;
}
inline bool NavigateTo(Workbench& b, std::wstring_view name) {
    const HWND tab = b.tab, root = b.owner.questRoot, window = b.window;
    const auto generation = b.generation;
    const auto quest = QuestId(b);
    const auto record = b.owner.recordToken;
    const auto readToken = b.owner.readToken;
    const auto current = [&]() -> bool {
        const auto found = Workbenches.find(root);
        return found != Workbenches.end() && found->second->generation == generation &&
            found->second->tab == tab && Local(tab) && readToken && record && readToken(root) == record &&
            QuestId(*found->second) == quest;
    };
    if (!current() || !IsWindowEnabled(root)) {
        Say(window, L"Finish the open native dialog before changing quest pages."); return false;
    }
    const int count = TabCtrl_GetItemCount(tab);
    int chosen = -1;
    for (int i = 0; i < count && i < 64; ++i) if (auto text = TabText(tab, i); text && *text == name) { chosen = i; break; }
    if (chosen < 0) { Say(window, L"This quest page is not available in the current native editor."); return false; }
    if (chosen == TabCtrl_GetCurSel(tab)) return true;
    NMHDR notice{tab, static_cast<UINT_PTR>(GetDlgCtrlID(tab)), TCN_SELCHANGING};
    HWND receiver = GetParent(tab);
    if (SendMessageW(receiver, WM_NOTIFY, notice.idFrom, reinterpret_cast<LPARAM>(&notice))) return false;
    if (!current() || GetParent(tab) != receiver || TabText(tab, chosen) != std::optional<std::wstring>(name)) return false;
    TabCtrl_SetCurSel(tab, chosen); notice.code = TCN_SELCHANGE;
    SendMessageW(receiver, WM_NOTIFY, notice.idFrom, reinterpret_cast<LPARAM>(&notice));
    return current() && TabCtrl_GetCurSel(tab) == chosen;
}
inline HWND PageFor(Workbench& b, NativeDialogKind kind) {
    HWND found{};
    for (const auto& [h, page] : NativePages) if (page.kind == kind && Local(h) && OwnerOf(h) == &b) {
        if (found) return nullptr;
        found = h;
    }
    return found;
}
inline std::optional<std::uint16_t> IndexText(std::wstring text) {
    const auto first = text.find_first_not_of(L" \t");
    if (first == std::wstring::npos) return std::nullopt;
    text = text.substr(first, text.find_last_not_of(L" \t") - first + 1);
    if (text.size() > 5) return std::nullopt;
    unsigned value = 0;
    for (wchar_t c : text) { if (c < L'0' || c > L'9') return std::nullopt; value = value * 10 + c - L'0'; }
    return value <= 65535 ? std::optional<std::uint16_t>(static_cast<std::uint16_t>(value)) : std::nullopt;
}
inline void Pin(Workbench& b, CardKind kind) {
    RefreshScope(b);
    if (b.questId.empty()) { Say(b.window, L"Give the quest an Editor ID in Quest Data first."); return; }
    if (kind == CardKind::Reference) {
        HWND picker{};
        for (const auto& [h, page] : NativePages) if (page.kind == NativeDialogKind::ReferencePicker &&
            Local(h) && IsWindowVisible(h) && IsWindowEnabled(h) && OwnerOf(h) == &b) {
            if (picker) { Say(b.window, L"Close the extra reference picker before pinning a reference."); return; }
            picker = h;
        }
        if (!picker) {
            Say(b.window, L"In a quest alias, open Select Forced Reference and choose a cell/reference. Then click Pin reference here."); return;
        }
        Card card;
        auto result = CKWTQuest::ReadReferenceCard(b.owner, picker, card);
        if (result.ok) AddCard(b, std::move(card)); else Say(b.window, result.message);
        return;
    }
    const auto pageKind = kind == CardKind::Stage ? NativeDialogKind::Stages : NativeDialogKind::Objectives;
    HWND page = PageFor(b, pageKind);
    if (!page) {
        if (!NavigateTo(b, kind == CardKind::Stage ? L"Quest Stages" : L"Quest Objectives")) return;
        page = PageFor(b, pageKind);
    }
    const int control = kind == CardKind::Stage ? 2172 : 2263;
    HWND list = page ? GetDlgItem(page, control) : nullptr;
    const int selected = Local(list) ? ListView_GetNextItem(list, -1, LVNI_SELECTED) : -1;
    wchar_t text[64]{};
    if (selected < 0) { Say(b.window, L"Select the stage or objective in CK's native list, then pin it here."); return; }
    ListView_GetItemText(list, selected, 0, text, 64);
    auto index = IndexText(text);
    if (!index) { Say(b.window, L"The selected row has no unambiguous numeric index. Use the native editor for this item."); return; }
    AddCard(b, Card{kind, b.questId, *index, {}, {}});
}
inline std::optional<ObjectiveAction> ObjectiveMode(const Workbench& b) {
    const auto index = SendDlgItemMessageW(b.window, Action, CB_GETCURSEL, 0, 0);
    if (index == 0) return ObjectiveAction::Show;
    if (index == 1) return ObjectiveAction::Complete;
    if (index == 2) return ObjectiveAction::Fail;
    return std::nullopt;
}
inline bool Apply(HWND field, const Card& card, HWND report) {
    const auto found = Fields.find(field);
    if (found == Fields.end() || !Local(field) || !IsWindowVisible(field)) {
        Say(report, L"Choose a supported native stage field, reference picker, or quest stage fragment first."); return false;
    }
    const Field target = found->second;
    Workbench* b = OwnerOf(target.dialog);
    if (!b) { Say(report, L"Open this scene, response, or alias from its owning Quest window before binding cards."); return false; }
    const Owner owner = b->owner;
    const auto action = card.kind == CardKind::Objective ? ObjectiveMode(*b) : std::nullopt;
    CKWTQuest::BindResult result{};
    switch (target.kind) {
    case Field::Kind::Begin: result = CKWTQuest::ApplyStage(owner, target.dialog, card, CKWTQuest::StageSlot::Begin); break;
    case Field::Kind::End: result = CKWTQuest::ApplyStage(owner, target.dialog, card, CKWTQuest::StageSlot::End); break;
    case Field::Kind::Phase: result = CKWTQuest::ApplyStage(owner, target.dialog, card, CKWTQuest::StageSlot::Phase); break;
    case Field::Kind::Reference: result = CKWTQuest::ApplyReference(owner, target.dialog, card); break;
    case Field::Kind::Fragment: result = CKWTQuest::InsertQuestFragment(owner, target.dialog, card, action); break;
    }
    Say(report, result.message);
    if (Log) Log(L"Quest Workbench binding: " + result.message);
    return result.ok;
}

inline Workbench* GraphOwner(HWND root, std::uint64_t generation, std::wstring_view quest) {
    const auto found = Workbenches.find(root);
    if (found == Workbenches.end() || !Local(root)) return nullptr;
    auto& b = *found->second;
    const auto current = CKWTQuest::OwnerQuestId(b.owner);
    return b.generation == generation && current && *current == quest ? &b : nullptr;
}

// Read only the verified native stage/objective table. This does not infer any
// record pointers, create stages, change selection, or copy native objects.
inline std::optional<std::vector<Card>> ReadPageCards(Workbench& b, std::wstring& error) {
    const HWND root = b.owner.questRoot;
    const auto generation = b.generation;
    const auto quest = QuestId(b);
    if (quest.empty()) { error=L"Name the current quest before importing native data."; return std::nullopt; }
    const auto kind = CKWTQuest::DetectNativeDialog(root);
    if (kind != NativeDialogKind::Stages && kind != NativeDialogKind::Objectives) {
        error=L"Open Quest Stages or Quest Objectives, then import its existing rows. Aliases, scenes and dialogue retain their native editors.";
        return std::nullopt;
    }
    const HWND list = CKWTQuest::BindingDetail::Control(root, kind==NativeDialogKind::Stages ? 2172 : 2263, WC_LISTVIEWW);
    if (!Local(list)) { error=L"The native list is unavailable."; return std::nullopt; }
    CKWTQuest::BindingDetail::Lifetime lifetime{root,list};
    const int count = ListView_GetItemCount(list);
    const auto current = [&]() {
        if (!lifetime.Good() || !GraphOwner(root,generation,quest) ||
            CKWTQuest::DetectNativeDialog(root)!=kind ||
            CKWTQuest::BindingDetail::Control(root,kind==NativeDialogKind::Stages ? 2172 : 2263,WC_LISTVIEWW)!=list)
            return false;
        const int actual = ListView_GetItemCount(list);
        return lifetime.Good() && GraphOwner(root,generation,quest) && actual==count;
    };
    if (count<0 || count>4096 || !current()) {
        error=L"The native list changed or exceeds the 4096-node workspace bound."; return std::nullopt;
    }
    std::vector<Card> result;
    std::set<std::uint16_t> indices;
    for (int row=0;row<count;++row) {
        wchar_t text[64]{};
        LVITEMW item{};item.iSubItem=0;item.pszText=text;item.cchTextMax=64;
        const auto length = SendMessageW(list,LVM_GETITEMTEXTW,static_cast<WPARAM>(row),reinterpret_cast<LPARAM>(&item));
        if (!current()) {
            error=L"The native quest changed during import; no rows were imported."; return std::nullopt;
        }
        const auto number = IndexText(text);
        if (length<0 || length>=63 || !number || (kind==NativeDialogKind::Stages && *number==65535) || !indices.insert(*number).second) {
            error=L"A native row has an invalid or duplicate index; inspect it in CK before importing."; return std::nullopt;
        }
        result.push_back({kind==NativeDialogKind::Stages?CardKind::Stage:CardKind::Objective,quest,*number,{},{}});
    }
    // A callback can edit an earlier row without changing the count. Re-read the
    // captured indices before declaring this a complete page snapshot.
    for (int row=0;row<count;++row) {
        wchar_t text[64]{};
        LVITEMW item{};item.iSubItem=0;item.pszText=text;item.cchTextMax=64;
        const auto length = SendMessageW(list,LVM_GETITEMTEXTW,static_cast<WPARAM>(row),reinterpret_cast<LPARAM>(&item));
        const auto number = IndexText(text);
        if (!current() || length<0 || length>=63 || !number || *number!=result[static_cast<std::size_t>(row)].index) {
            error=L"The native page changed while it was being read; no rows were imported.";
            return std::nullopt;
        }
    }
    if (!current()) { error=L"The native page closed or changed while it was being read."; return std::nullopt; }
    return result;
}

inline std::optional<CKWTQuestReconcile::Snapshot> ReadNativeSnapshot(Workbench& b, std::wstring& error) {
    error.clear();
    // Copy scope before synchronous control messages: the native window may
    // close, destroying Workbench, during the read. Do not use b afterwards.
    const HWND root = b.owner.questRoot;
    const auto generation = b.generation;
    const auto quest = QuestId(b);
    const auto kind = CKWTQuest::DetectNativeDialog(root);
    if (kind!=NativeDialogKind::Stages && kind!=NativeDialogKind::Objectives) {
        error=L"Open the native Quest Stages or Quest Objectives page before comparing it.";
        return std::nullopt;
    }
    auto* live = GraphOwner(root,generation,quest);
    if (!live) { error=L"The owning native quest closed or changed; reopen its graph."; return std::nullopt; }
    auto cards = ReadPageCards(*live,error);
    if (!cards) return std::nullopt;
    if (!GraphOwner(root,generation,quest) || CKWTQuest::DetectNativeDialog(root)!=kind) {
        error=L"The owning quest or native page changed during comparison; refresh it.";
        return std::nullopt;
    }
    return CKWTQuestReconcile::Snapshot{quest,
        kind==NativeDialogKind::Stages ? CardKind::Stage : CardKind::Objective,
        std::move(*cards),true};
}

inline bool SelectNativeIndex(Workbench& b, CardKind kind, std::uint16_t index) {
    const HWND root=b.owner.questRoot, report=b.window;
    const auto generation=b.generation; const auto quest=QuestId(b);
    const int id=kind==CardKind::Stage?2172:2263;
    const HWND list=CKWTQuest::BindingDetail::Control(root,id,WC_LISTVIEWW);
    if (!Local(list)) return false;
    CKWTQuest::BindingDetail::Lifetime lifetime{root,list};
    const int count=ListView_GetItemCount(list);
    if (count<0 || count>65536) return false;
    int found=-1;
    for (int row=0;row<count;++row) {
        wchar_t text[64]{}; ListView_GetItemText(list,row,0,text,64);
        if (!lifetime.Good() || !GraphOwner(root,generation,quest)) return false;
        if (IndexText(text)==std::optional<std::uint16_t>(index)) {
            if(found!=-1) { Say(report,L"Duplicate native indices prevent selecting a unique record."); return false; }
            found=row;
        }
    }
    if(found<0) {
        Say(report,L"This is a workspace draft. Create its stage/objective in CK's native list, then pin/import it before binding.");
        return false;
    }
    ListView_SetItemState(list,-1,0,LVIS_SELECTED|LVIS_FOCUSED);
    if (!lifetime.Good() || !GraphOwner(root,generation,quest)) return false;
    ListView_SetItemState(list,found,LVIS_SELECTED|LVIS_FOCUSED,LVIS_SELECTED|LVIS_FOCUSED);
    if (!lifetime.Good() || !GraphOwner(root,generation,quest)) return false;
    ListView_EnsureVisible(list,found,FALSE); SetFocus(list);
    Say(report,L"Selected the existing native record. Its native fields and advanced settings remain editable.");
    return true;
}

inline void OpenGraph(Workbench& b) {
    RefreshScope(b);
    const auto quest=QuestId(b);
    if (quest.empty()) { Say(b.window,L"Give the native quest an Editor ID before opening its graph workspace."); return; }
    const HWND root=b.owner.questRoot, report=b.window;
    const auto generation=b.generation;
    const auto current=[root,generation,quest]() { return GraphOwner(root,generation,quest); };
    CKWTQuestGraphUI::Callbacks callbacks;
    callbacks.hostWindow=Main;
    callbacks.readNativePage=[current](std::wstring& error) -> std::optional<CKWTQuestReconcile::Snapshot> {
        auto* live=current();
        if(!live) { error=L"The owning native quest closed or changed. Reopen its graph before comparing."; return std::nullopt; }
        return ReadNativeSnapshot(*live,error);
    };
    callbacks.bindCard=[current,report](const Card& card) {
        const auto* live=current();
        if(!live) { Say(report,L"The owning quest changed. Reopen its graph before binding."); return false; }
        const auto target=Fields.find(LastField);
        if(target==Fields.end() || OwnerOf(target->second.dialog)!=live) {
            Say(report,L"Focus a supported native field in this graph's owning quest before binding."); return false;
        }
        return Apply(LastField,card,report);
    };
    callbacks.insertFragment=[current,report,quest](const std::wstring& ownerQuest,const std::wstring& source) {
        auto* live=current();
        if(!live || ownerQuest!=quest) { Say(report,L"The generated source belongs to a different or closed quest."); return false; }
        const auto found=Fields.find(LastField);
        if(found==Fields.end() || found->second.kind!=Field::Kind::Fragment || OwnerOf(found->second.dialog)!=live) {
            Say(report,L"Focus this quest's native Stages fragment before inserting generated source. Existing source will be preserved."); return false;
        }
        const Owner owner=live->owner;
        const auto result=CKWTQuest::InsertQuestText(owner,found->second.dialog,source);
        Say(report,result.message); return result.ok;
    };
    callbacks.openNative=[current,report](const CKWTQuestGraph::Node& node) {
        auto* live=current();
        if(!live) { Say(report,L"The owning quest changed. Reopen its graph before navigating."); return; }
        if(!IsWindowEnabled(live->owner.questRoot)) {
            Say(report,L"Finish or cancel the current native dialog before changing the quest page. Its pending edits are preserved."); return;
        }
        using Kind=CKWTQuestGraph::NodeKind;
        std::vector<std::wstring_view> names;
        switch(node.kind) {
        case Kind::Stage: case Kind::Action: names={L"Quest Stages"}; break;
        case Kind::Objective: names={L"Quest Objectives"}; break;
        case Kind::Alias: names={L"Quest Aliases"}; break;
        case Kind::Scene: names={L"Scenes"}; break;
        case Kind::Dialogue: names={L"Dialogue Views",L"Player Dialogue",L"Dialogue"}; break;
        default: names={L"Quest Data"}; break;
        }
        bool opened=false;
        for(auto name:names) { if(NavigateTo(*live,name)) { opened=true; break; } live=current(); if(!live)return; }
        live=current(); if(!live)return;
        if(!opened) { Say(report,L"This native page is unavailable in the current layout. Use CK's existing quest tabs."); return; }
        if(node.kind==Kind::Stage || node.kind==Kind::Objective) {
            SelectNativeIndex(*live,node.kind==Kind::Stage?CardKind::Stage:CardKind::Objective,node.index);
        } else Say(report,L"Opened the native page. Create/select the corresponding native item there; graph drafts do not silently create CK records.");
    };
    const auto cards=b.cards;
    const HWND graph=CKWTQuestGraphUI::Open(report,Module,quest,std::move(callbacks));
    if(auto* live=current()) {
        live->graph=graph;
        if(Local(graph))CKWTQuestGraphUI::AddCards(graph,cards);
    }else CKWTQuestGraphUI::Close(report);
}

inline void ImportNativePage(Workbench& b) {
    std::wstring error;
    auto cards=ReadPageCards(b,error);
    if(!cards) { Say(b.window,error); return; }
    const HWND root=b.owner.questRoot,report=b.window;
    const auto generation=b.generation;
    const auto quest=QuestId(b);
    OpenGraph(b);
    auto* live=GraphOwner(root,generation,quest);
    if(!live || !Local(live->graph))return;
    const auto imported=CKWTQuestGraphUI::AddCards(live->graph,*cards);
    if(imported!=cards->size())
        Say(report,L"Imported "+std::to_wstring(imported)+L" of "+std::to_wstring(cards->size())+L" native rows. Fix pending graph fields or its node limit, then retry.");
    else Say(report,L"Imported "+std::to_wstring(imported)+L" existing native rows. Graph layout remains a separate authoring workspace.");
}
inline HWND DropField(POINT screen) {
    HWND under = WindowFromPoint(screen);
    HWND top = under ? GetAncestor(under, GA_ROOT) : nullptr;
    // A Do-nothing endpoint disables its combo. Include disabled children in
    // the hit test so a stage drop can invoke the native Set-stage radio.
    // Stay inside the topmost hit window: owned popups must not drop through
    // onto a covered quest window behind the workbench.
    for (HWND root = under; Local(root); root = GetParent(root)) {
        HWND child = root;
        for (int depth = 0; depth < 16 && Local(child); ++depth) {
            if (Fields.contains(child)) return child;
            POINT client = screen; ScreenToClient(child, &client);
            HWND next = ChildWindowFromPointEx(child, client, CWP_SKIPINVISIBLE | CWP_SKIPTRANSPARENT);
            if (!next || next == child) break;
            child = next;
        }
        if (root == top) break;
    }
    return nullptr;
}
inline void CancelDrag() {
    Dragging.reset(); DragSource = nullptr; DragWorkbench = nullptr;
    SetCursor(LoadCursorW(nullptr, IDC_ARROW));
}
inline LRESULT CALLBACK KeyProc(HWND h, UINT m, WPARAM w, LPARAM l, UINT_PTR id, DWORD_PTR) {
    if (m == WM_KEYDOWN && w == VK_TAB) {
        HWND next = GetNextDlgTabItem(GetParent(h), h, GetKeyState(VK_SHIFT) < 0);
        if (next) SetFocus(next);
        return 0;
    }
    if (m == WM_NCDESTROY) RemoveWindowSubclass(h, KeyProc, id);
    return DefSubclassProc(h, m, w, l);
}
inline LRESULT CALLBACK ListProc(HWND h, UINT m, WPARAM w, LPARAM l, UINT_PTR id, DWORD_PTR) {
    HWND window = GetParent(h);
    auto* b = reinterpret_cast<Workbench*>(GetWindowLongPtrW(window, GWLP_USERDATA));
    if (Dragging && DragSource == h) {
        if (m == WM_MOUSEMOVE || m == WM_SETCURSOR) {
            POINT point{}; GetCursorPos(&point);
            const HWND under=WindowFromPoint(point);
            const bool graph=b && Local(b->graph) && (under==b->graph || IsChild(b->graph,under));
            SetCursor(LoadCursorW(nullptr, (graph || DropField(point)) ? IDC_HAND : IDC_NO)); return m == WM_SETCURSOR ? TRUE : 0;
        }
        if (m == WM_LBUTTONUP) {
            POINT point{}; GetCursorPos(&point); HWND target = DropField(point);
            const Card card = *Dragging; const HWND report = DragWorkbench;
            const HWND graph=b?b->graph:nullptr;
            CancelDrag(); ReleaseCapture();
            if(Local(graph) && CKWTQuestGraphUI::AcceptCardDrop(graph,point,card))
                Say(report,L"Card added to the graph workspace. Bind to a native field or compile its actions explicitly.");
            else if (target) Apply(target, card, report); else Say(report, L"No supported graph or native field at the drop location. The card is unchanged.");
            return 0;
        }
        if (m == WM_CANCELMODE || m == WM_CAPTURECHANGED || (m == WM_KEYDOWN && w == VK_ESCAPE)) {
            CancelDrag(); if (GetCapture() == h) ReleaseCapture();
        }
    }
    if (m == WM_KEYDOWN && b) {
        if (GetKeyState(VK_CONTROL) < 0 && (w == L'C' || w == L'V')) {
            SendMessageW(window, WM_COMMAND, w == L'C' ? Copy : Paste, 0); return 0;
        }
        if (w == VK_DELETE) { SendMessageW(window, WM_COMMAND, Remove, 0); return 0; }
    }
    if (m == WM_NCDESTROY) { if (DragSource == h) CancelDrag(); RemoveWindowSubclass(h, ListProc, id); }
    return DefSubclassProc(h, m, w, l);
}
inline HWND Child(HWND window, const wchar_t* cls, const wchar_t* text, DWORD style, UINT id) {
    HWND child = CreateWindowExW(0, cls, text, WS_CHILD | WS_VISIBLE | style,
        0, 0, 0, 0, window, reinterpret_cast<HMENU>(static_cast<UINT_PTR>(id)), Module, nullptr);
    SendMessageW(child, WM_SETFONT, reinterpret_cast<WPARAM>(GetStockObject(DEFAULT_GUI_FONT)), TRUE);
    if (style & WS_TABSTOP) SetWindowSubclass(child, KeyProc, KeySubclass, 0);
    return child;
}
inline void Layout(HWND window) {
    RECT area{}; GetClientRect(window, &area);
    const int gap = Scale(window, 10), row = Scale(window, 26), width = area.right - 2 * gap;
    auto place = [&](UINT id, int x, int y, int w, int h) { MoveWindow(GetDlgItem(window, id), x, y, (std::max)(1, w), (std::max)(1, h), TRUE); };
    place(Heading, gap, gap, width, row);
    place(Instructions, gap, gap + row, width, Scale(window, 36));
    int y = gap + row + Scale(window, 42);
    place(Pages, gap, y, width - Scale(window, 86), Scale(window, 260));
    place(Navigate, area.right - gap - Scale(window, 78), y, Scale(window, 78), row);
    y += row + gap;
    const int pinWidth = (width - 2 * gap) / 3;
    place(PinStage, gap, y, pinWidth, row); place(PinObjective, gap * 2 + pinWidth, y, pinWidth, row);
    place(PinReference, gap * 3 + pinWidth * 2, y, pinWidth, row);
    y += row + gap;
    place(Graph,gap,y,Scale(window,200),row);
    place(ImportPage,gap*2+Scale(window,200),y,width-gap-Scale(window,200),row);
    y += row+gap;
    const int footer = Scale(window, 118), listHeight = area.bottom - y - footer;
    place(Cards, gap, y, width, listHeight);
    ListView_SetColumnWidth(GetDlgItem(window, Cards), 0, Scale(window, 88));
    ListView_SetColumnWidth(GetDlgItem(window, Cards), 1, Scale(window, 224));
    ListView_SetColumnWidth(GetDlgItem(window, Cards), 2, (std::max)(80, width - Scale(window, 318)));
    y += (std::max)(1, listHeight) + gap;
    const int small = Scale(window, 100);
    place(Copy, gap, y, small, row); place(Paste, gap * 2 + small, y, small, row);
    place(Remove, gap * 3 + 2 * small, y, small, row);
    place(Help, area.right - gap - Scale(window, 150), y, Scale(window, 150), row);
    y += row + gap;
    place(Action, gap, y, Scale(window, 210), Scale(window, 180));
    place(Insert, gap * 2 + Scale(window, 210), y, width - gap - Scale(window, 210), row);
    y += row + Scale(window, 6);
    place(Status, gap, y, width, area.bottom - y - gap);
}
inline LRESULT CALLBACK WindowProc(HWND h, UINT m, WPARAM w, LPARAM l) {
    auto* b = reinterpret_cast<Workbench*>(GetWindowLongPtrW(h, GWLP_USERDATA));
    if (m == WM_NCCREATE) {
        b = static_cast<Workbench*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);
        SetWindowLongPtrW(h, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(b)); b->window = h;
    }
    if (m == WM_CREATE && b) {
        Child(h, L"STATIC", L"Quest Workbench", SS_LEFT, Heading);
        Child(h, L"STATIC", L"Pin data from CK, then drag or paste it into a matching native field. Native editors retain all advanced settings.", SS_LEFT, Instructions);
        Child(h, WC_COMBOBOXW, L"", CBS_DROPDOWNLIST | WS_VSCROLL | WS_TABSTOP, Pages);
        Child(h, L"BUTTON", L"&Go to page", BS_PUSHBUTTON | WS_TABSTOP, Navigate);
        Child(h, L"BUTTON", L"Pin selected &stage", BS_PUSHBUTTON | WS_TABSTOP, PinStage);
        Child(h, L"BUTTON", L"Pin selected &objective", BS_PUSHBUTTON | WS_TABSTOP, PinObjective);
        Child(h, L"BUTTON", L"Pin &reference from picker", BS_PUSHBUTTON | WS_TABSTOP, PinReference);
        Child(h,L"BUTTON",L"Open visual &graph",BS_PUSHBUTTON|WS_TABSTOP,Graph);
        Child(h,L"BUTTON",L"Import native stage/objective page",BS_PUSHBUTTON|WS_TABSTOP,ImportPage);
        HWND list = Child(h, WC_LISTVIEWW, L"", LVS_REPORT | LVS_SINGLESEL | LVS_SHOWSELALWAYS | WS_BORDER | WS_TABSTOP, Cards);
        ListView_SetExtendedListViewStyle(list, LVS_EX_FULLROWSELECT | LVS_EX_DOUBLEBUFFER | LVS_EX_LABELTIP);
        const wchar_t* columns[] = {L"Kind", L"Data", L"Quest / Cell"};
        for (int i = 0; i < 3; ++i) { LVCOLUMNW col{}; col.mask = LVCF_TEXT | LVCF_WIDTH; col.pszText = const_cast<wchar_t*>(columns[i]); col.cx = 100; ListView_InsertColumn(list, i, &col); }
        SetWindowSubclass(list, ListProc, CardListSubclass, 0);
        Child(h, L"BUTTON", L"&Copy card", BS_PUSHBUTTON | WS_TABSTOP, Copy);
        Child(h, L"BUTTON", L"&Paste card", BS_PUSHBUTTON | WS_TABSTOP, Paste);
        Child(h, L"BUTTON", L"&Remove card", BS_PUSHBUTTON | WS_TABSTOP, Remove);
        Child(h, L"BUTTON", L"Native clipboard help", BS_PUSHBUTTON | WS_TABSTOP, Help);
        Child(h, WC_COMBOBOXW, L"", CBS_DROPDOWNLIST | WS_TABSTOP | WS_VSCROLL, Action);
        for (auto text : {L"Show objective", L"Complete objective", L"Fail objective"}) SendDlgItemMessageW(h, Action, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(text));
        SendDlgItemMessageW(h, Action, CB_SETCURSEL, 0, 0);
        Child(h, L"BUTTON", L"Bind / insert at last native field", BS_PUSHBUTTON | WS_TABSTOP, Insert);
        Child(h, L"STATIC", L"Stage IDs and objective IDs are independent. Native Apply/OK saves edits; fragment changes require native Compile.", SS_LEFT, Status);
        for (int i = 0; i < TabCtrl_GetItemCount(b->tab) && i < 64; ++i) if (auto text = TabText(b->tab, i))
            SendDlgItemMessageW(h, Pages, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(text->c_str()));
        SendDlgItemMessageW(h, Pages, CB_SETCURSEL, TabCtrl_GetCurSel(b->tab), 0);
        RefreshScope(*b); FillCards(*b); Layout(h); return 0;
    }
    if (m == WM_SIZE) { Layout(h); return 0; }
    if (m == WM_GETMINMAXINFO) { auto* info = reinterpret_cast<MINMAXINFO*>(l); info->ptMinTrackSize = {Scale(h, 690), Scale(h, 520)}; return 0; }
    if (m == WM_DPICHANGED) { auto* r = reinterpret_cast<RECT*>(l); SetWindowPos(h, nullptr, r->left, r->top, r->right-r->left, r->bottom-r->top, SWP_NOZORDER | SWP_NOACTIVATE); return 0; }
    if (m == WM_ACTIVATE && b && LOWORD(w) != WA_INACTIVE) RefreshScope(*b);
    if (m == WM_NOTIFY && b) {
        auto* notice = reinterpret_cast<NMHDR*>(l);
        if (notice && notice->idFrom == Cards && notice->code == LVN_BEGINDRAG) {
            const int index = reinterpret_cast<NMLISTVIEW*>(l)->iItem;
            if (index >= 0 && static_cast<size_t>(index) < b->cards.size()) {
                Dragging = b->cards[static_cast<size_t>(index)];
                DragSource = notice->hwndFrom; DragWorkbench = h; SetCapture(DragSource);
                Say(h, L"Drop on a native stage selector, the reference selector in Choose Reference, or a quest-stage fragment.");
            }
            return 0;
        }
    }
    if (m == WM_COMMAND && b) {
        switch (LOWORD(w)) {
        case Navigate: {
            const int index = static_cast<int>(SendDlgItemMessageW(h, Pages, CB_GETCURSEL, 0, 0));
            if (auto text = TabText(b->tab, index)) NavigateTo(*b, *text);
            break;
        }
        case PinStage: Pin(*b, CardKind::Stage); break;
        case PinObjective: Pin(*b, CardKind::Objective); break;
        case PinReference: Pin(*b, CardKind::Reference); break;
        case Graph: OpenGraph(*b); break;
        case ImportPage: ImportNativePage(*b); break;
        case Copy: if (auto card = Selected(*b)) Say(h, CopyCard(h, *card) ? L"Card copied. Paste at a matching native field or into this tray." : L"The clipboard is unavailable. Try Copy again."); break;
        case Paste: if (auto card = Clipboard(h)) AddCard(*b, std::move(*card)); else Say(h, L"The clipboard has no Quest Workbench card. CK's native action clipboard remains separate."); break;
        case Remove: {
            const int index = ListView_GetNextItem(GetDlgItem(h, Cards), -1, LVNI_SELECTED);
            if (index >= 0 && static_cast<size_t>(index) < b->cards.size()) { b->cards.erase(b->cards.begin() + index); FillCards(*b); }
            break;
        }
        case Insert: if (auto card = Selected(*b)) Apply(LastField, *card, h); break;
        case Help: Say(h, L"Scenes: right-click the selected native action/track for CK Copy/Paste. Conditions: use native Copy, Copy All and Paste. CK preserves their full native data."); break;
        }
        return 0;
    }
    if (m == WM_CLOSE) {
        if (DragWorkbench == h) { HWND source = DragSource; CancelDrag(); if (GetCapture() == source) ReleaseCapture(); }
        ShowWindow(h, SW_HIDE); return 0;
    }
    if (m == WM_DESTROY) {
        CKWTQuestGraphUI::Close(h);
        if(b)b->graph=nullptr;
    }
    if (m == WM_NCDESTROY) {
        if (DragWorkbench == h) { CancelDrag(); if (GetCapture()) ReleaseCapture(); }
        if (b) { b->window = nullptr; b->graph = nullptr; }
        SetWindowLongPtrW(h, GWLP_USERDATA, 0);
    }
    return DefWindowProcW(h, m, w, l);
}
inline void OpenFor(Workbench& b) {
    LastQuest = b.owner.questRoot;
    if (!Local(b.window)) {
        WNDCLASSEXW cls{sizeof(cls)}; cls.hInstance = Module; cls.lpfnWndProc = WindowProc;
        cls.lpszClassName = WindowClass; cls.hCursor = LoadCursorW(nullptr, IDC_ARROW);
        cls.hbrBackground = reinterpret_cast<HBRUSH>(COLOR_BTNFACE + 1);
        if (!RegisterClassExW(&cls) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS) return;
        CreateWindowExW(WS_EX_CONTROLPARENT, WindowClass, L"Quest Workbench",
            WS_OVERLAPPEDWINDOW, CW_USEDEFAULT, CW_USEDEFAULT, Scale(b.owner.questRoot, 790),
            Scale(b.owner.questRoot, 590), b.owner.questRoot, nullptr, Module, &b);
    }
    if (Local(b.window)) {
        RefreshScope(b);
        const HWND window = b.window;
        if (!b.owner.recordToken) Say(window, L"Native quest identity is unavailable for this editor build. Continue with CK's native pages.");
        ShowWindow(window, SW_SHOWNORMAL);
        if (Local(window)) SetForegroundWindow(window);
    }
}
inline void Open() {
    Workbench* b = OwnerOf(GetFocus());
    if (!b) { auto found = Workbenches.find(LastQuest); if (found != Workbenches.end()) b = found->second.get(); }
    if (!b && Workbenches.size() == 1) b = Workbenches.begin()->second.get();
    if (b) OpenFor(*b);
    else MessageBoxW(Main, L"Open a quest in CK, then use Quest Data > Quest Workbench. All native quest pages remain available.", L"Quest Workbench", MB_OK | MB_ICONINFORMATION);
}
inline LRESULT CALLBACK FieldProc(HWND h, UINT m, WPARAM w, LPARAM l, UINT_PTR id, DWORD_PTR) {
    if (m == WM_SETFOCUS) { LastField = h; if (auto* b = OwnerOf(h)) LastQuest = b->owner.questRoot; }
    const auto field = Fields.find(h);
    // Standard Edit translates Ctrl+V into WM_PASTE itself. Handling both the
    // key and that message would insert a fragment twice.
    const bool comboKey = field != Fields.end() && field->second.kind != Field::Kind::Fragment &&
        m == WM_KEYDOWN && w == L'V' && GetKeyState(VK_CONTROL) < 0;
    if (m == WM_PASTE || comboKey) {
        if (auto card = Clipboard(h)) {
            if (comboKey) {
                const auto fresh = Fields.find(h);
                if (fresh == Fields.end()) return 0;
                fresh->second.suppressPasteCharacter = true;
            }
            auto* b = OwnerOf(h); Apply(h, *card, b ? b->window : nullptr); return 0;
        }
    }
    if (field != Fields.end() && m == WM_CHAR && w == 0x16 && field->second.suppressPasteCharacter) {
        field->second.suppressPasteCharacter = false; return 0;
    }
    if (field != Fields.end() && m == WM_KEYUP && w == L'V') field->second.suppressPasteCharacter = false;
    if (m == WM_NCDESTROY) { Fields.erase(h); if (LastField == h) LastField = nullptr; RemoveWindowSubclass(h, FieldProc, id); }
    return DefSubclassProc(h, m, w, l);
}
inline void TrackField(HWND dialog, int control, Field::Kind kind) {
    HWND field = GetDlgItem(dialog, control);
    if (!Local(field) || Fields.contains(field)) return;
    if (SetWindowSubclass(field, FieldProc, FieldSubclass, 0)) Fields.emplace(field, Field{kind, dialog});
}
inline LRESULT CALLBACK RootProc(HWND h, UINT m, WPARAM w, LPARAM l, UINT_PTR id, DWORD_PTR) {
    auto found = Workbenches.find(h);
    const bool nativeEvent = m == WM_COMMAND || m == WM_NOTIFY || m == WM_SIZE || m == WM_DPICHANGED;
    std::uint64_t generation{};
    if (nativeEvent && found != Workbenches.end()) {
        // Capturing the ID here precedes CK's destruction of old tab controls.
        RefreshScope(*found->second);
        generation = found->second->generation;
    }
    if (m == WM_NCDESTROY) {
        found = Workbenches.find(h);
        if (found != Workbenches.end()) {
            if (Local(found->second->window)) DestroyWindow(found->second->window);
            Workbenches.erase(found);
        }
        if (LastQuest == h) LastQuest = nullptr;
        RemoveWindowSubclass(h, RootProc, id);
    }
    const auto result = DefSubclassProc(h, m, w, l);
    found = Workbenches.find(h);
    if (nativeEvent && found != Workbenches.end() && found->second->generation == generation)
        Observe(h, Module, Main, Thread, Log, ReadRecordToken, CheckStageQuest);
    return result;
}
inline LRESULT CALLBACK PageProc(HWND h, UINT m, WPARAM w, LPARAM l, UINT_PTR id, DWORD_PTR) {
    if (m == WM_COMMAND && LOWORD(w) == OpenButton && l &&
        GetPropW(reinterpret_cast<HWND>(l), L"CKWT.Quest.WorkbenchButton")) {
        if (auto* b = OwnerOf(h)) OpenFor(*b); return 0;
    }
    if (m == WM_NCDESTROY) {
        NativePages.erase(h); RemoveWindowSubclass(h, PageProc, id);
    }
    return DefSubclassProc(h, m, w, l);
}
inline void Observe(HWND h, HMODULE module, HWND main, DWORD thread, LogFn log, RecordTokenReader reader, StageQuestCheck checker) {
    if (!main || GetCurrentThreadId() != thread) return;
    Module = module; Main = main; Thread = thread; Log = log; ReadRecordToken = reader; CheckStageQuest = checker;
    if (!Local(h)) return;
    const auto kind = CKWTQuest::DetectNativeDialog(h);
    if (auto found = Workbenches.find(h); found != Workbenches.end()) {
        RefreshScope(*found->second);
        if (kind != NativeDialogKind::QuestData) {
            HWND button = GetDlgItem(h, OpenButton);
            if (button && GetPropW(button, L"CKWT.Quest.WorkbenchButton")) DestroyWindow(button);
        }
        NativePages[h].kind = kind;
    }
    if (kind == NativeDialogKind::Other) return;
    if (!NativePages.contains(h)) {
        if (!SetWindowSubclass(h, PageProc, PageSubclass, 0)) return;
        NativePages.emplace(h, Page{kind});
    }
    else NativePages[h].kind = kind;
    if (kind == NativeDialogKind::QuestData) {
        auto [root, tab] = QuestShell(h);
        if (!root) return;
        if (!Workbenches.contains(root)) {
            auto b = std::make_unique<Workbench>();
            b->owner = {root, thread, {}, 0, reader, checker}; b->tab = tab; b->generation = ++NextGeneration;
            if (!SetWindowSubclass(root, RootProc, RootSubclass, 0)) return;
            Workbenches.emplace(root, std::move(b));
            if (Log) Log(L"Quest Workbench attached to native quest pages; native save/compile ownership retained.");
        }
        auto& b = *Workbenches.at(root); b.tab = tab; RefreshScope(b);
        LastQuest = root;
        DataButton(h);
    }
    if (kind == NativeDialogKind::StageEndpoints) {
        TrackField(h, 5890, Field::Kind::Begin); TrackField(h, 5894, Field::Kind::End);
    } else if (kind == NativeDialogKind::PhaseEndpoint) TrackField(h, 5906, Field::Kind::Phase);
    else if (kind == NativeDialogKind::ReferencePicker) TrackField(h, 1983, Field::Kind::Reference);
    else if (kind == NativeDialogKind::Fragment) TrackField(h, 5463, Field::Kind::Fragment);
    else if (kind == NativeDialogKind::Stages && GetDlgItem(h, 5465) && GetDlgItem(h, 5443))
        TrackField(h, 5463, Field::Kind::Fragment);
}
} // namespace CKWTQuestUI
