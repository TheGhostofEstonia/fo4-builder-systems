#pragma once
#include <windows.h>
#include "lighting_protocol.h"

// ABI v1: all window operations must execute on CK's UI thread. Strings are
// NUL-terminated caller-owned memory valid for the synchronous call lifetime.
struct CKWTLightingEdit {
    DWORD size,version; HWND dialog; UINT control_id;
    const wchar_t* expected_text; const wchar_t* replacement_text;
};
struct CKWTLightingCapabilities {
    DWORD size,version,inspect_cell_view,inspect_unsaved_dialogs,edit_open_light_field;
    DWORD native_field_undo,native_ck_undo_dispatch,record_commit,record_undo_verified;
};
struct CKWTLightingHistoryState {
    DWORD size,version,experimental_enabled,undo_count,redo_count,live_ck_verified;
};
#ifdef CKWT_LIGHTING_EXPORTS
#define CKWT_LIGHTING_API __declspec(dllexport)
#else
#define CKWT_LIGHTING_API __declspec(dllimport)
#endif
extern "C" {
CKWT_LIGHTING_API DWORD WINAPI CKWT_GetLightingCapabilities(CKWTLightingCapabilities*,DWORD) noexcept;
CKWT_LIGHTING_API DWORD WINAPI CKWT_RequestLightingSnapshot(void*) noexcept;
// Copies this fixed-size request before returning, then executes on CK's UI thread.
CKWT_LIGHTING_API DWORD WINAPI CKWT_QueueLightingCommand(const CKWTLighting::Command*) noexcept;
CKWT_LIGHTING_API DWORD WINAPI CKWT_CopyLightingSnapshot(wchar_t*,DWORD,DWORD*) noexcept;
CKWT_LIGHTING_API DWORD WINAPI CKWT_ReplaceOpenLightField(const CKWTLightingEdit*,DWORD) noexcept;
CKWT_LIGHTING_API DWORD WINAPI CKWT_UndoOpenLightField(const CKWTLightingEdit*,DWORD) noexcept;
CKWT_LIGHTING_API DWORD WINAPI CKWT_DispatchNativeUndo(DWORD redo) noexcept;
CKWT_LIGHTING_API DWORD WINAPI CKWT_GetLightingHistoryState(CKWTLightingHistoryState*,DWORD) noexcept;
CKWT_LIGHTING_API DWORD WINAPI CKWT_ApplyOpenLightTransaction(HWND) noexcept;
CKWT_LIGHTING_API DWORD WINAPI CKWT_MoveLightingHistory(DWORD redo) noexcept;
}
#undef CKWT_LIGHTING_API
