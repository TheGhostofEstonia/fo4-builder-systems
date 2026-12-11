// CK137 control adapters: native dialogs own commit, compilation and saving.
#pragma once
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include "quest_cards.h"
#include <algorithm>
#include <initializer_list>

namespace CKWTQuest {
using RecordTokenReader=std::uintptr_t(*)(HWND);
using StageQuestCheck=bool(*)(HWND,HWND);
struct Owner {
    HWND questRoot{};
    DWORD uiThread{};
    std::wstring questEditorId;
    std::uintptr_t recordToken{};
    RecordTokenReader readToken{};
    StageQuestCheck checkStageQuest{};
};
enum class StageSlot { Begin, End, Phase };
enum class NativeDialogKind {
    Other, QuestData, Stages, Objectives, ReferenceAlias, ReferencePicker,
    StageEndpoints, PhaseEndpoint, Fragment
};
struct BindResult { bool ok{}; std::wstring message; };

namespace BindingDetail {
inline bool Local(HWND h, DWORD thread = GetCurrentThreadId()) {
    DWORD pid{};
    return h && IsWindow(h) && GetWindowThreadProcessId(h, &pid) == thread && pid == GetCurrentProcessId();
}
inline bool Class(HWND h, const wchar_t* wanted) {
    wchar_t name[64]{};
    return Local(h) && GetClassNameW(h, name, 64) && _wcsicmp(name, wanted) == 0;
}
inline HWND Control(HWND parent, int id, const wchar_t* type) {
    const HWND h = GetDlgItem(parent, id);
    return h && GetParent(h) == parent && Class(h, type) ? h : nullptr;
}
inline std::optional<std::wstring> Text(HWND h, std::size_t limit) {
    if (!Local(h)) return std::nullopt;
    const int length = GetWindowTextLengthW(h);
    if (length < 0 || static_cast<std::size_t>(length) > limit) return std::nullopt;
    std::wstring value(static_cast<std::size_t>(length) + 1, L'\0');
    const int read = GetWindowTextW(h, value.data(), length + 1);
    if (read != length || GetWindowTextLengthW(h) != length) return std::nullopt;
    value.resize(static_cast<std::size_t>(length));
    return value;
}
inline bool Label(HWND parent, int id, const wchar_t* text) {
    const auto actual = Text(Control(parent, id, L"Button"), 128);
    return actual && *actual == text;
}
inline bool ButtonType(HWND parent, int id, LONG_PTR type) {
    const HWND h=Control(parent,id,L"Button");
    return h && (GetWindowLongPtrW(h,GWL_STYLE)&BS_TYPEMASK)==type;
}
inline bool InScope(HWND root, HWND target, DWORD thread) {
    // Both parent and owner links matter for CKPE floating/modeless windows.
    std::array<HWND, 64> queue{};
    if (!Local(root, thread) || !Local(target, thread)) return false;
    std::size_t used = 1; queue[0] = target;
    for (std::size_t i = 0; i < used; ++i) {
        HWND current = queue[i]; if (current == root) return true;
        for (HWND next : {GetParent(current), GetWindow(current, GW_OWNER)}) {
            if (!Local(next, thread) || std::find(queue.begin(), queue.begin() + used, next) != queue.begin() + used)
                continue;
            if (used == queue.size()) return false;
            queue[used++] = next;
        }
    }
    return false;
}
inline bool EffectiveEnabled(HWND h) {
    // A modal popup legitimately has a disabled GW_OWNER. Only WS_CHILD parent
    // links contribute to effective control enablement.
    for(unsigned depth=0; h && depth<64; ++depth) {
        if(!Local(h) || !IsWindowEnabled(h)) return false;
        if(!(GetWindowLongPtrW(h,GWL_STYLE)&WS_CHILD)) return true;
        h=GetParent(h);
    }
    return false;
}
inline bool Endpoints(HWND h, int combo, int none, int stage, int fragment) {
    return Control(h, combo, L"ComboBox") && Label(h, none, L"Do nothing") &&
           Label(h, stage, L"Set parent quest stage:") && Label(h, fragment, L"Run fragment:") &&
           ButtonType(h,none,BS_AUTORADIOBUTTON) && ButtonType(h,stage,BS_AUTORADIOBUTTON) &&
           ButtonType(h,fragment,BS_AUTORADIOBUTTON);
}
inline bool FragmentControls(HWND h) {
    return Control(h,5463,L"Edit") && Label(h,5465,L"Compile") && Label(h,5443,L"Properties");
}
inline bool Selected(HWND combo, int index) {
    return Local(combo) && SendMessageW(combo, CB_GETCURSEL, 0, 0) == index;
}
inline std::optional<std::wstring> ItemText(HWND combo, int index) {
    if (!Class(combo, L"ComboBox") || index < 0) return std::nullopt;
    // Owner-drawn lists without strings expose opaque data through GETLBTEXT.
    const auto style = GetWindowLongPtrW(combo, GWL_STYLE);
    if ((style & (CBS_OWNERDRAWFIXED | CBS_OWNERDRAWVARIABLE)) && !(style & CBS_HASSTRINGS)) return std::nullopt;
    const auto size = SendMessageW(combo, CB_GETLBTEXTLEN, index, 0);
    if (size == CB_ERR || size < 0 || size > static_cast<LRESULT>(MaxLabelCharacters)) return std::nullopt;
    std::wstring text(static_cast<std::size_t>(size) + 1, L'\0');
    if (SendMessageW(combo, CB_GETLBTEXT, index, reinterpret_cast<LPARAM>(text.data())) != size) return std::nullopt;
    text.resize(static_cast<std::size_t>(size));
    return text;
}
inline int UniqueText(HWND combo, std::wstring_view wanted) {
    const auto count = SendMessageW(combo, CB_GETCOUNT, 0, 0);
    if (count < 0 || count > 65536) return -1;
    int result = -1;
    for (int i = 0; i < count; ++i) {
        auto value = ItemText(combo, i);
        if (!value) return -1;
        if (*value == wanted) { if (result != -1) return -1; result = i; }
    }
    return result;
}
inline int UniqueStage(HWND combo, std::uint16_t stage) {
    const auto count = SendMessageW(combo, CB_GETCOUNT, 0, 0);
    if (count < 0 || count > 65536) return -1;
    int result = -1;
    for (int i = 0; i < count; ++i) {
        if (SendMessageW(combo, CB_GETITEMDATA, i, 0) == stage) {
            if (result != -1) return -1;
            result = i;
        }
    }
    return result;
}
inline void Notify(HWND target, HWND control) {
    SendMessageW(target, WM_COMMAND, MAKEWPARAM(GetDlgCtrlID(control), CBN_SELCHANGE), reinterpret_cast<LPARAM>(control));
}
inline bool Checked(HWND h) { return SendMessageW(h, BM_GETCHECK, 0, 0) == BST_CHECKED; }
inline bool ReferenceHandlePresent(HWND combo,int index) {
    if(index<0) return false;
    const auto handle=SendMessageW(combo,CB_GETITEMDATA,index,0);
    return handle!=CB_ERR && handle!=0; // Native zero resolves to null; no FormID interpretation.
}
inline thread_local bool Active = false;
struct Operation {
    bool acquired{!Active};
    Operation() { if (acquired) Active = true; }
    ~Operation() { if (acquired) Active = false; }
};
// Window properties disappear on destruction, including when Windows later
// reuses the same HWND value. These temporary markers never own CK objects.
class Lifetime {
    static constexpr const wchar_t* Name=L"CKWT.QuestBinding.Lifetime.v1";
    std::array<HWND,12> windows{};
    std::size_t count{};
    bool ready{};
public:
    explicit Lifetime(std::initializer_list<HWND> values) {
        for(HWND h:values) {
            if(std::find(windows.begin(),windows.begin()+count,h)!=windows.begin()+count) continue;
            if(!Local(h) || count==windows.size() || GetPropW(h,Name) ||
                !SetPropW(h,Name,reinterpret_cast<HANDLE>(this))) return;
            windows[count++]=h;
        }
        ready=true;
    }
    Lifetime(const Lifetime&)=delete;
    ~Lifetime(){for(std::size_t i=0;i<count;++i)if(GetPropW(windows[i],Name)==reinterpret_cast<HANDLE>(this))RemovePropW(windows[i],Name);}
    bool Good() const {
        if(!ready) return false;
        for(std::size_t i=0;i<count;++i)
            if(!Local(windows[i]) || GetPropW(windows[i],Name)!=reinterpret_cast<HANDLE>(const_cast<Lifetime*>(this))) return false;
        return true;
    }
};
inline BindResult Fail(const wchar_t* text) { return {false, text}; }
}

inline NativeDialogKind DetectNativeDialog(HWND h) {
    using namespace BindingDetail;
    if (!Class(h, L"#32770")) return NativeDialogKind::Other;
    if (Control(h, 5500, L"Edit") && Label(h, 2198, L"Recompile All Papyrus Scripts") &&
        Label(h, 1593, L"Export Quest Dialogue") && Label(h, 2162, L"Start Game Enabled") &&
        ButtonType(h,2162,BS_AUTOCHECKBOX))
        return NativeDialogKind::QuestData;
    if (Control(h, 2172, L"SysListView32") && Control(h, 2173, L"SysListView32") &&
        Control(h, 5467, L"Static") && Label(h, 2163, L"Complete Quest") &&
        ButtonType(h,2163,BS_AUTOCHECKBOX)) return NativeDialogKind::Stages;
    if (Control(h, 2263, L"SysListView32") && Control(h, 2262, L"SysListView32") &&
        Control(h, 2463, L"Edit") && Control(h, 2592, L"Edit") && Label(h, 4005, L"ORed With Previous") &&
        ButtonType(h,4005,BS_AUTOCHECKBOX))
        return NativeDialogKind::Objectives;
    if (Control(h, 1001, L"Button") && Label(h, 1033, L"Specific Reference") &&
        Label(h, 5303, L"Match Conditions") && Label(h, 2331, L"Preview Calculated Result"))
        return NativeDialogKind::ReferenceAlias;
    if (Control(h, 2063, L"ComboBox") && Control(h, 1983, L"ComboBox") && Control(h, 5845, L"Edit") &&
        Label(h, 1982, L"Select Reference in Render Window") && Label(h, 2156, L"View Reference"))
        return NativeDialogKind::ReferencePicker;
    if (Endpoints(h, 5890, 5891, 5892, 5893) && Endpoints(h, 5894, 5895, 5896, 5897))
        return NativeDialogKind::StageEndpoints;
    if (Endpoints(h, 5906, 5903, 5904, 5905)) {
        const bool phase = Label(h, 5413, L"End when all actions are complete") &&
            Label(h, 5414, L"End on conditions") && Label(h, 5416, L"End on action") &&
            Control(h, 5907, L"ComboBox") && Control(h, 1777, L"SysTabControl32");
        const bool timer = Control(h, 5391, L"Edit") && Control(h, 1680, L"ComboBox") &&
            Control(h, 5397, L"ComboBox") && Control(h, 5398, L"ComboBox") &&
            Control(h, 5442, L"Edit") && Control(h, 5443, L"Edit") && Label(h, 5751, L"Ignore for completion");
        if (phase || timer) return NativeDialogKind::PhaseEndpoint;
    }
    if (FragmentControls(h))
        return NativeDialogKind::Fragment;
    return NativeDialogKind::Other;
}

inline std::optional<std::wstring> OwnerQuestId(const Owner& owner) {
    using namespace BindingDetail;
    if (!owner.uiThread || owner.uiThread != GetCurrentThreadId() ||
        !Class(owner.questRoot,L"#32770") || !owner.recordToken || !owner.readToken ||
        !ValidQuestId(owner.questEditorId) || owner.readToken(owner.questRoot)!=owner.recordToken)
        return std::nullopt;
    // CK clones tab controls onto this stable root, then destroys the temporary
    // template. The opaque original-form token outlives those controls. No form
    // pointer is dereferenced here; the host supplies a guarded read-only getter.
    if(DetectNativeDialog(owner.questRoot)==NativeDialogKind::QuestData) {
        auto live=Text(GetDlgItem(owner.questRoot,5500),MaxQuestCharacters);
        if(!live || *live!=owner.questEditorId) return std::nullopt;
    }
    return owner.questEditorId;
}

namespace BindingDetail {
inline bool Current(const Owner& owner, HWND target, std::wstring_view quest, NativeDialogKind kind) {
    const auto id = OwnerQuestId(owner);
    return id && *id == quest && InScope(owner.questRoot, target, owner.uiThread) &&
           EffectiveEnabled(target) && DetectNativeDialog(target) == kind;
}
inline HWND StageContainer(const Owner& owner,HWND fragment) {
    for(unsigned depth=0; fragment && depth<64; ++depth) {
        if(!Local(fragment) || !InScope(owner.questRoot,fragment,owner.uiThread)) break;
        if(DetectNativeDialog(fragment)==NativeDialogKind::Stages) return fragment;
        // GetParent on a popup follows GW_OWNER. That would falsely qualify a
        // Scene/INFO fragment as a Quest fragment when its owner shows Stages.
        if(fragment==owner.questRoot || !(GetWindowLongPtrW(fragment,GWL_STYLE)&WS_CHILD)) break;
        fragment=GetParent(fragment);
    }
    return nullptr;
}
}

inline BindResult ApplyStage(const Owner& owner, HWND target, const Card& card, StageSlot slot) {
    using namespace BindingDetail;
    Operation operation;
    const auto quest = OwnerQuestId(owner);
    if (!operation.acquired || !quest || card.kind != CardKind::Stage || !SameQuest(card, *quest))
        return Fail(L"Choose a stage from the current quest.");
    if (card.index == 65535) return Fail(L"Stage 65535 is CK's None sentinel, not an assignable stage.");
    int comboId{}, noneId{}, stageId{}, fragmentId{};
    switch (slot) {
    case StageSlot::Begin: comboId=5890; noneId=5891; stageId=5892; fragmentId=5893; break;
    case StageSlot::End: comboId=5894; noneId=5895; stageId=5896; fragmentId=5897; break;
    case StageSlot::Phase: comboId=5906; noneId=5903; stageId=5904; fragmentId=5905; break;
    default: return Fail(L"Unsupported stage endpoint.");
    }
    const auto kind = slot == StageSlot::Phase ? NativeDialogKind::PhaseEndpoint : NativeDialogKind::StageEndpoints;
    if (!Current(owner, target, *quest, kind) || !owner.checkStageQuest || !owner.checkStageQuest(owner.questRoot,target))
        return Fail(L"This endpoint's native record does not belong to the current quest.");
    const HWND parentBefore=GetParent(target), ownerBefore=GetWindow(target,GW_OWNER), nativeRoot=GetAncestor(target,GA_ROOT);
    HWND combo=GetDlgItem(target,comboId), none=GetDlgItem(target,noneId),
         stage=GetDlgItem(target,stageId), fragment=GetDlgItem(target,fragmentId);
    Lifetime lifetime{owner.questRoot,target,nativeRoot,combo,none,stage,fragment};
    const auto current = [&] { return lifetime.Good() && Current(owner,target,*quest,kind) && GetParent(target)==parentBefore &&
        GetWindow(target,GW_OWNER)==ownerBefore && GetAncestor(target,GA_ROOT)==nativeRoot && GetDlgItem(target,comboId)==combo &&
        GetDlgItem(target,noneId)==none && GetDlgItem(target,stageId)==stage && GetDlgItem(target,fragmentId)==fragment &&
        owner.checkStageQuest && owner.checkStageQuest(owner.questRoot,target); };
    if(!current()) return Fail(L"The native endpoint lifetime could not be guarded.");
    if (Checked(fragment)) return Fail(L"This endpoint already runs a fragment; use its native editor.");
    if (!EffectiveEnabled(stage) || Checked(none)==Checked(stage)) return Fail(L"The native endpoint is unavailable.");
    const int desired = UniqueStage(combo, card.index);
    if (desired < 0) return Fail(L"The stage must have one existing entry in this native combo.");
    const int oldSelection = static_cast<int>(SendMessageW(combo,CB_GETCURSEL,0,0));
    const auto oldData = oldSelection < 0 ? CB_ERR : SendMessageW(combo,CB_GETITEMDATA,oldSelection,0);
    const bool oldStage = Checked(stage);
    if ((oldSelection >= 0 && (oldData < 0 || oldData > 65535)) || (oldStage && oldSelection < 0))
        return Fail(L"The previous native stage selection is not restorable.");
    const auto activate = [&] {
        if(!current()) return false;
        // BM_CLICK can fail on an inactive dialog. Activate only its visible,
        // same-thread top-level window; hidden test fixtures remain hidden.
        if(!IsWindowVisible(target)) return true;
        if(!Local(nativeRoot,owner.uiThread) || !EffectiveEnabled(nativeRoot)) return false;
        if(GetActiveWindow()!=nativeRoot) SetActiveWindow(nativeRoot);
        return current() && IsWindowVisible(target) && GetActiveWindow()==nativeRoot;
    };
    const auto rollback = [&] {
        if (!current()) return false;
        int oldIndex = oldSelection < 0 ? -1 : UniqueStage(combo, static_cast<std::uint16_t>(oldData));
        if (oldSelection >= 0 && oldIndex < 0) return false;
        SendMessageW(combo,CB_SETCURSEL,static_cast<WPARAM>(oldIndex),0);
        if (!current()) return false;
        Notify(target,combo);
        if (!current()) return false;
        HWND radio=oldStage?stage:none;
        if (!EffectiveEnabled(radio) || !activate()) return false;
        SendMessageW(radio,BM_CLICK,0,0);
        return current() && Selected(combo,oldIndex) && Checked(radio) && !Checked(fragment);
    };
    if(!activate() || Checked(fragment) || Checked(stage)!=oldStage || Checked(none)==oldStage ||
        !EffectiveEnabled(stage) || !Selected(combo,oldSelection) || UniqueStage(combo,card.index)<0 ||
        (oldSelection>=0 && SendMessageW(combo,CB_GETITEMDATA,oldSelection,0)!=oldData))
        return Fail(L"The native endpoint changed while its dialog was activated.");
    SendMessageW(stage,BM_CLICK,0,0);
    if (current() && Checked(stage) && !Checked(fragment) && EffectiveEnabled(combo)) {
        const int index = UniqueStage(combo,card.index);
        if (index >= 0) {
            SendMessageW(combo,CB_SETCURSEL,index,0);
            if (current()) {
                Notify(target,combo);
                if (current() && Selected(combo,index) && Checked(stage) && !Checked(fragment) &&
                    SendMessageW(combo,CB_GETITEMDATA,index,0)==card.index)
                    return {true,L"Native stage field updated. Use the native dialog to apply or cancel."};
            }
        }
    }
    return rollback() ? Fail(L"Native endpoint rejected the change; its previous selection was restored.") :
        Fail(L"Native endpoint changed or closed; restoration could not be verified.");
}

inline BindResult ReadReferenceCard(const Owner& owner, HWND picker, Card& output) {
    using namespace BindingDetail;
    Operation operation;
    const auto quest=OwnerQuestId(owner);
    if (!operation.acquired || !quest || !Current(owner,picker,*quest,NativeDialogKind::ReferencePicker))
        return Fail(L"Open the current quest's native reference picker.");
    HWND cell=GetDlgItem(picker,2063), reference=GetDlgItem(picker,1983);
    const HWND parentBefore=GetParent(picker), ownerBefore=GetWindow(picker,GW_OWNER);
    Lifetime lifetime{owner.questRoot,picker,cell,reference};
    if(!lifetime.Good()) return Fail(L"The native picker lifetime could not be guarded.");
    const int cellIndex=static_cast<int>(SendMessageW(cell,CB_GETCURSEL,0,0));
    auto cellText=ItemText(cell,cellIndex);
    const int referenceIndex=static_cast<int>(SendMessageW(reference,CB_GETCURSEL,0,0));
    auto referenceText=ItemText(reference,referenceIndex);
    if (!cellText || SendMessageW(cell,CB_GETITEMDATA,cellIndex,0)==0 ||
        !referenceText || !ReferenceHandlePresent(reference,referenceIndex) ||
        !EffectiveEnabled(cell) || !EffectiveEnabled(reference))
        return Fail(L"Select a native cell and placed reference first.");
    Card card{CardKind::Reference,{},0,*cellText,*referenceText};
    if (!Valid(card) || !lifetime.Good() || !Current(owner,picker,*quest,NativeDialogKind::ReferencePicker) ||
        GetParent(picker)!=parentBefore || GetWindow(picker,GW_OWNER)!=ownerBefore ||
        GetDlgItem(picker,2063)!=cell || GetDlgItem(picker,1983)!=reference)
        return Fail(L"The current reference selection is invalid or changed.");
    output=std::move(card);
    return {true,L"Copied native cell and reference labels; no opaque reference handle was exported."};
}

inline BindResult ApplyReference(const Owner& owner, HWND picker, const Card& card) {
    using namespace BindingDetail;
    Operation operation;
    const auto quest=OwnerQuestId(owner);
    if (!operation.acquired || !quest || !Valid(card) || card.kind!=CardKind::Reference ||
        !Current(owner,picker,*quest,NativeDialogKind::ReferencePicker))
        return Fail(L"Open the current quest's native reference picker and choose a reference card.");
    HWND cell=GetDlgItem(picker,2063), reference=GetDlgItem(picker,1983);
    const HWND parentBefore=GetParent(picker), ownerBefore=GetWindow(picker,GW_OWNER);
    Lifetime lifetime{owner.questRoot,picker,cell,reference};
    const auto current=[&] { return lifetime.Good() && Current(owner,picker,*quest,NativeDialogKind::ReferencePicker) &&
        GetParent(picker)==parentBefore && GetWindow(picker,GW_OWNER)==ownerBefore &&
        GetDlgItem(picker,2063)==cell && GetDlgItem(picker,1983)==reference; };
    if(!current()) return Fail(L"The native picker lifetime could not be guarded.");
    if (!EffectiveEnabled(cell) || !EffectiveEnabled(reference)) return Fail(L"Native reference selection is disabled.");
    const int oldCell=static_cast<int>(SendMessageW(cell,CB_GETCURSEL,0,0));
    const int oldReference=static_cast<int>(SendMessageW(reference,CB_GETCURSEL,0,0));
    const auto oldCellText=ItemText(cell,oldCell), oldReferenceText=ItemText(reference,oldReference);
    const bool oldHasReference=ReferenceHandlePresent(reference,oldReference);
    // Native14070B500 leaves the old reference population untouched for CELL0.
    // Native All uses nonzero -1 and remains supported; never cast a CELL value
    // to a form pointer here. A None cell cannot provide a restorable population.
    if(oldCell>=0 && SendMessageW(cell,CB_GETITEMDATA,oldCell,0)==0)
        return Fail(L"Choose a native cell or All before binding a reference; None does not populate references.");
    // A selected cell is necessary to restore the native population deterministically.
    if (!oldCellText || (oldReference>=0 && !oldReferenceText) || UniqueText(cell,*oldCellText)<0 ||
        (oldReferenceText && UniqueText(reference,*oldReferenceText)<0))
        return Fail(L"The previous native selection is not uniquely restorable.");
    const int desiredCell=UniqueText(cell,card.nativeCellDisplay);
    if (desiredCell<0) return Fail(L"This cell must have one exact existing entry in the native picker.");
    if(SendMessageW(cell,CB_GETITEMDATA,desiredCell,0)==0)
        return Fail(L"The card points to None rather than a populated native cell selection.");
    const auto rollback=[&] {
        if (!current()) return false;
        const int ci=UniqueText(cell,*oldCellText); if(ci<0) return false;
        SendMessageW(cell,CB_SETCURSEL,ci,0); if(!current()) return false;
        Notify(picker,cell); if(!current() || !Selected(cell,ci)) return false;
        const int ri=oldReferenceText?UniqueText(reference,*oldReferenceText):-1;
        if(oldReferenceText && ri<0) return false;
        SendMessageW(reference,CB_SETCURSEL,static_cast<WPARAM>(ri),0); if(!current()) return false;
        // Native1983 CBN_SELCHANGE(null) resets the CELL as well (140728560 ->
        // 1407287C0). Native OK reads the combo with fallback0, so preserve an
        // original empty/None selection without issuing that destructive reset.
        if(oldHasReference) Notify(picker,reference);
        return current() && Selected(cell,ci) && Selected(reference,ri);
    };
    SendMessageW(cell,CB_SETCURSEL,desiredCell,0);
    if(current()) {
        Notify(picker,cell); // Native code resolves the cell and populates reference handles.
        if(current() && Selected(cell,desiredCell) && EffectiveEnabled(reference)) {
            const int desiredReference=UniqueText(reference,card.referenceDisplay);
            if(desiredReference>=0 && ReferenceHandlePresent(reference,desiredReference)) {
                SendMessageW(reference,CB_SETCURSEL,desiredReference,0);
                if(current()) {
                    Notify(picker,reference);
                    if(current() && Selected(cell,desiredCell) && Selected(reference,desiredReference) &&
                        ReferenceHandlePresent(reference,desiredReference) &&
                        ItemText(cell,desiredCell)==std::optional<std::wstring>(card.nativeCellDisplay) &&
                        ItemText(reference,desiredReference)==std::optional<std::wstring>(card.referenceDisplay))
                        return {true,L"Native reference selection updated. Confirm or cancel in the native picker."};
                }
            }
        }
    }
    return rollback()?Fail(L"Reference was absent, ambiguous or rejected; previous native selections restored."):
        Fail(L"Native picker changed or closed; restoration could not be verified.");
}

// The graph compiler and single-card helpers share this one guarded native
// insertion path. It inserts draft source only; CK owns compilation and save.
inline BindResult InsertQuestText(const Owner& owner, HWND fragmentEditor, std::wstring_view statement) {
    using namespace BindingDetail;
    Operation operation;
    const auto quest=OwnerQuestId(owner);
    const auto kind=DetectNativeDialog(fragmentEditor);
    if(!operation.acquired || !quest || !FragmentControls(fragmentEditor) ||
        (kind!=NativeDialogKind::Fragment && !(fragmentEditor==owner.questRoot && kind==NativeDialogKind::Stages)) ||
        !Current(owner,fragmentEditor,*quest,kind))
        return Fail(L"Open a fragment inside the current quest's Stages page.");
    HWND stages=StageContainer(owner,fragmentEditor);
    if(!stages || statement.empty() || statement.size()>1024*1024 || statement.find(L'\0')!=std::wstring_view::npos)
        return Fail(L"A nonempty source block without embedded NULs is required in this quest's Stages fragment.");
    HWND edit=GetDlgItem(fragmentEditor,5463);
    const HWND parentBefore=GetParent(fragmentEditor), ownerBefore=GetWindow(fragmentEditor,GW_OWNER);
    Lifetime lifetime{owner.questRoot,stages,fragmentEditor,edit};
    const auto current=[&] { return lifetime.Good() && Current(owner,fragmentEditor,*quest,kind) &&
        FragmentControls(fragmentEditor) &&
        GetParent(fragmentEditor)==parentBefore && GetWindow(fragmentEditor,GW_OWNER)==ownerBefore &&
        StageContainer(owner,fragmentEditor)==stages &&
        GetDlgItem(fragmentEditor,5463)==edit && EffectiveEnabled(edit) &&
        !(GetWindowLongPtrW(edit,GWL_STYLE)&ES_READONLY); };
    if(!current()) return Fail(L"The native fragment is read-only or unavailable.");
    constexpr std::size_t maximum=1024*1024;
    auto before=Text(edit,maximum); if(!before) return Fail(L"The native fragment exceeds the safe insertion bound.");
    DWORD start{},end{};
    SendMessageW(edit,EM_GETSEL,reinterpret_cast<WPARAM>(&start),reinterpret_cast<LPARAM>(&end));
    const std::size_t position=std::min<std::size_t>(std::max(start,end),before->size());
    std::wstring insertion;
    if(position && (*before)[position-1]!=L'\n' && (*before)[position-1]!=L'\r') insertion+=L"\r\n";
    insertion+=statement;
    if(position<before->size() && (*before)[position]!=L'\n' && (*before)[position]!=L'\r') insertion+=L"\r\n";
    if(before->size()+insertion.size()>maximum) return Fail(L"The resulting fragment exceeds the safe insertion bound.");
    const auto nativeLimit=SendMessageW(edit,EM_GETLIMITTEXT,0,0);
    if(nativeLimit>0 && before->size()+insertion.size()>static_cast<std::size_t>(nativeLimit))
        return Fail(L"The resulting fragment exceeds the native edit control's text limit.");
    auto expected=*before;expected.insert(position,insertion);
    if(!current()) return Fail(L"The fragment context changed before insertion.");
    // Collapse to the selection END. Existing selected text is never replaced.
    SendMessageW(edit,EM_SETSEL,position,position);
    SendMessageW(edit,EM_REPLACESEL,TRUE,reinterpret_cast<LPARAM>(insertion.c_str()));
    auto after=current()?Text(edit,maximum):std::nullopt;
    if(after==std::optional<std::wstring>(expected))
        return {true,L"Fragment inserted without replacing existing text. Compile in CK, then apply or save."};
    if(after==before) return Fail(L"The native edit control did not accept the insertion; existing text was preserved.");
    // Undo only a full/partial insertion at our position, never an unrelated edit
    // made by a nested native callback or the user's preceding undo entry.
    const bool insertedOnly=after && after->size()>before->size() &&
        after->substr(0,position)==before->substr(0,position) &&
        after->substr(position+after->size()-before->size())==before->substr(position) &&
        insertion.starts_with(after->substr(position,after->size()-before->size()));
    if(insertedOnly && current() && SendMessageW(edit,EM_CANUNDO,0,0)) {
        SendMessageW(edit,EM_UNDO,0,0);
        if(current() && Text(edit,maximum)==before) return Fail(L"Native fragment insertion was rejected and undone.");
    }
    return Fail(L"Fragment context changed; insertion or restoration could not be verified.");
}

inline BindResult InsertQuestFragment(const Owner& owner, HWND fragmentEditor, const Card& card,
                                    std::optional<ObjectiveAction> action=std::nullopt) {
    const auto quest=OwnerQuestId(owner);
    const auto statement=quest?Fragment(card,*quest,action):std::nullopt;
    if(!statement) return BindingDetail::Fail(L"This card must belong to the current quest and have a valid objective action.");
    return InsertQuestText(owner,fragmentEditor,*statement);
}
} // namespace CKWTQuest
