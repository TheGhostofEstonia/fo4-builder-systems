// Body Studio entries in Creation Kit's Actor (NPC_) dialog: "Body..." and "Clothing..." buttons beside Cancel
// that open Tools\CKWorldTools\body_studio.py (bodies tab or clothing tab) for the actor's Editor ID. No form
// data is read from CK memory; Body Studio finds the actor in the saved plugins and writes its own files.
#pragma once
#include <windows.h>
#include <commctrl.h>
#include <string>

namespace CKWTBody {
constexpr int ButtonId = 0x4B57;
constexpr int ClothingButtonId = 0x4B58;
constexpr UINT_PTR SubclassId = 0x434b5706;
using Launcher = void (*)(HWND owner, const std::wstring& arguments);

inline bool ClassIs(HWND h, const wchar_t* name) {
    wchar_t cls[64]{};
    return h && GetClassNameW(h, cls, _countof(cls)) && _wcsicmp(cls, name) == 0;
}
inline std::wstring Text(HWND h) {
    std::wstring text(static_cast<size_t>(GetWindowTextLengthW(h)) + 1, L'\0');
    text.resize(static_cast<size_t>(GetWindowTextW(h, text.data(), static_cast<int>(text.size()))));
    return text;
}
// CK's Actor dialog (CreationKit.exe dialog resource 3202): Editor ID edit, the record tab control and
// two actor-only flag checkboxes (Is CharGen Face Preset, Simple Actor), plus OK/Cancel.
inline bool ActorDialog(HWND h) {
    return ClassIs(h, L"#32770") && ClassIs(GetDlgItem(h, 5500), L"Edit") && ClassIs(GetDlgItem(h, 1777), WC_TABCONTROLW) &&
           ClassIs(GetDlgItem(h, 1224), L"Button") && ClassIs(GetDlgItem(h, 5253), L"Button") &&
           ClassIs(GetDlgItem(h, IDOK), L"Button") && ClassIs(GetDlgItem(h, IDCANCEL), L"Button");
}
// Traits page (resource 3320) "Female" checkbox, present once CK has created that page.
inline BOOL CALLBACK FindFemale(HWND h, LPARAM found) {
    if (GetDlgCtrlID(h) == 1086 && ClassIs(h, L"Button") && Text(h) == L"Female") { *reinterpret_cast<HWND*>(found) = h; return FALSE; }
    return TRUE;
}
inline std::wstring Gender(HWND dialog) {
    HWND box{};
    EnumChildWindows(dialog, FindFemale, reinterpret_cast<LPARAM>(&box));
    if (!box) return L"";
    return SendMessageW(box, BM_GETCHECK, 0, 0) == BST_CHECKED ? L"Female" : L"Male";
}
// "Creation Kit ... - [Active.esp]" -> "Active.esp" (same rule as quest_ck.py).
inline std::wstring ActivePlugin(HWND main) {
    const auto title = main ? Text(main) : std::wstring();
    const auto open = title.find(L" - [");
    if (open == std::wstring::npos) return L"";
    const auto close = title.find(L']', open + 4);
    return close == std::wstring::npos ? L"" : title.substr(open + 4, close - open - 4);
}
inline bool Quotable(const std::wstring& value) {
    return value.find(L'"') == std::wstring::npos && (value.empty() || value.back() != L'\\');
}
// Command-line arguments for body_studio.py; empty when the actor has no usable Editor ID yet.
inline std::wstring Arguments(HWND dialog, HWND main) {
    const auto editorId = Text(GetDlgItem(dialog, 5500)), plugin = ActivePlugin(main), gender = Gender(dialog);
    if (editorId.empty() || !Quotable(editorId) || !Quotable(plugin)) return L"";
    std::wstring result = L"--npc \"" + editorId + L"\"";
    if (!plugin.empty()) result += L" --plugin \"" + plugin + L"\"";
    if (!gender.empty()) result += L" --gender " + gender;
    return result;
}

struct State { HWND main{}; Launcher launch{}; };
inline State& Current() { static State state; return state; }

// Keep the buttons beside Cancel with Cancel's height, 1.2x (Body) and 1.5x (Clothing) its width and the OK-Cancel
// gap, also after CK resizes the dialog.
inline void Place(HWND dialog) {
    HWND ok = GetDlgItem(dialog, IDOK), cancel = GetDlgItem(dialog, IDCANCEL), body = GetDlgItem(dialog, ButtonId),
         clothing = GetDlgItem(dialog, ClothingButtonId);
    if (!ok || !cancel || !body) return;
    RECT a{}, b{};
    GetWindowRect(ok, &a); GetWindowRect(cancel, &b);
    MapWindowPoints(nullptr, dialog, reinterpret_cast<POINT*>(&a), 2); MapWindowPoints(nullptr, dialog, reinterpret_cast<POINT*>(&b), 2);
    const int gap = b.left > a.right ? b.left - a.right : 6, width = b.right - b.left, height = b.bottom - b.top;
    SetWindowPos(body, cancel, b.right + gap, b.top, width * 6 / 5, height, SWP_NOACTIVATE);
    if (clothing) SetWindowPos(clothing, body, b.right + gap + width * 6 / 5 + gap, b.top, width * 3 / 2, height, SWP_NOACTIVATE);
}
inline LRESULT CALLBACK DialogProc(HWND h, UINT m, WPARAM w, LPARAM l, UINT_PTR id, DWORD_PTR) {
    if (m == WM_COMMAND && (LOWORD(w) == ButtonId || LOWORD(w) == ClothingButtonId) && HIWORD(w) == BN_CLICKED) {
        auto arguments = Arguments(h, Current().main);
        if (arguments.empty())
            MessageBoxW(h, L"Give this actor an Editor ID and save the plugin first. Body Studio finds actors by Editor ID in the saved plugins.",
                        L"Body Studio", MB_OK | MB_ICONINFORMATION);
        else if (Current().launch) {
            if (LOWORD(w) == ClothingButtonId) arguments += L" --tab clothing";
            Current().launch(h, arguments);
        }
        return 0;
    }
    if (m == WM_NCDESTROY) RemoveWindowSubclass(h, DialogProc, id);
    const LRESULT result = DefSubclassProc(h, m, w, l);
    if (m == WM_SIZE) Place(h);
    return result;
}
// Adds the buttons once per Actor dialog. Returns true when they were added.
inline bool Observe(HWND dialog, HMODULE module, HWND main, Launcher launch) {
    if (!ActorDialog(dialog) || GetDlgItem(dialog, ButtonId)) return false;
    Current() = {main, launch};
    const auto font = SendMessageW(dialog, WM_GETFONT, 0, 0);
    HWND buttons[2]{};
    const wchar_t* labels[2] = {L"Body...", L"Clothing..."};
    const int ids[2] = {ButtonId, ClothingButtonId};
    for (int i = 0; i < 2; ++i) {
        buttons[i] = CreateWindowExW(0, L"BUTTON", labels[i], WS_CHILD | WS_VISIBLE | WS_TABSTOP | BS_PUSHBUTTON, 0, 0, 10, 10, dialog,
                                     reinterpret_cast<HMENU>(static_cast<INT_PTR>(ids[i])), module, nullptr);
        if (buttons[i]) SendMessageW(buttons[i], WM_SETFONT, font, TRUE);
    }
    if (!buttons[0] || !buttons[1] || !SetWindowSubclass(dialog, DialogProc, SubclassId, 0)) {
        for (HWND b : buttons) if (b) DestroyWindow(b);
        return false;
    }
    Place(dialog);
    return true;
}
}
