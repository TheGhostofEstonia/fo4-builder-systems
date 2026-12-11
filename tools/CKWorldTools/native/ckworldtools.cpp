// CK World Tools native editor bridge.
// CKPE ABI declarations below follow CKPE.PluginAPI.PluginAPI.h (LGPL-3.0).
// Source: https://github.com/Perchik71/Creation-Kit-Platform-Extended
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <commctrl.h>
#include <shellapi.h>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>
#include <array>
#include <algorithm>
#include <cstring>
#include <atomic>
#include "scale_patch.h"
#include "lighting_bridge.h"
#include "light_runtime.h"
#include "lighting_tokens.h"
#include "archive_hook.h"
#include "quest_workbench.h"
#include "quest_identity.h"
#include "body_button.h"
#define CKWT_LIGHTING_EXPORTS
#include "lighting_api.h"

namespace {
// Editor builds offered to CKPE. The scale patch no longer depends on the exact build:
// it finds the clamp by pattern and refuses when the pattern is missing or ambiguous.
constexpr std::uint64_t Version(std::uint64_t build) { return (1ull << 48) | (11ull << 32) | (build << 16); }
constexpr std::uint64_t Runtime137 = Version(137), Runtime240 = Version(240);
// Any 1.11.x editor: the UI hooks use window classes and menu text, not addresses.
constexpr bool SupportedRuntime(std::uint64_t v) { return (v >> 32) == ((1ull << 16) | 11ull); }
constexpr UINT OpenTerrain=64000, NewWorldspace=64001, About=64002;
constexpr UINT LightingUndo=64003,LightingRedo=64004,OpenCreatures=64006;
constexpr UINT OpenFX=64007,OpenBody=64008,OpenClothing=64009;
static_assert(OpenCreatures!=CKWTQuestUI::OpenCommand);
constexpr UINT_PTR LightSubclass=0x434b5704;
constexpr UINT_PTR MainSubclass=0x434b5701, WorldSubclass=0x434b5702, DispatcherSubclass=0x434b5703;
HMODULE Module{}; HWND Main{},Dispatcher{}; DWORD UIThread{}; bool ScaleActive=false;
// The bootstrap event is kept for this process lifetime: a timed-out caller must
// never close a handle that an already-running UI callback may still signal.
enum BootstrapPhase { Idle, Starting, Initializing, Ready, Failed };
std::atomic<int> Bootstrap{Idle};
std::atomic<HHOOK> StartHook{};
std::atomic<HANDLE> ReadyEvent{};
HHOOK DialogHook{};bool Initialized=false;
constexpr UINT DeferredDiscover=WM_APP+0x3B1;
constexpr UINT LightingSnapshotMessage=WM_APP+0x3B2;
constexpr UINT LightingCommandMessage=WM_APP+0x3B3;
constexpr UINT ArchiveWarningMessage=WM_APP+0x3B4;
std::atomic<DWORD> LightingSnapshotSequence{0};
constexpr ULONG_PTR InitialReason=1, CreateReason=2, ActivateReason=4;
std::atomic<std::uint64_t> InitialScans{},DeferredEvents{},DialogScans{},ScaleExpansions{},WorldHooks{};
std::wstring Game;
CKWTLighting::CurrentCKLightEngine LightEngine;
CKWTLighting::LightHistory LightingHistory(LightEngine);
CKWTLighting::Tokens LightingTokens;
CKWTArchives::Hook ArchiveFallback;
std::atomic<bool> ArchiveWarningQueued{false};
int LightingOperationDepth=0;
struct LightingOperation {LightingOperation(){++LightingOperationDepth;}~LightingOperation(){--LightingOperationDepth;}};

struct PluginVersion {
    std::uint32_t DataVersion,PluginVersion; char Name[256],Author[256];
    std::uint8_t Game; std::uint64_t CommLibVersionRequired,CompatibleVersions[16];
    std::uint32_t Flags; std::uint8_t Reserved[512];
};
static_assert(sizeof(PluginVersion)==1184);
struct PluginInterface {
    std::uint64_t CKPEVersion,CKPECommonVersion,CKPEGameLibraryVersion,RuntimeVersion;
    void* (*QueryInterface)(std::uint32_t); std::uint32_t (*GetPluginHandle)();
};
static_assert(sizeof(PluginInterface)==48);

void Log(const std::wstring& text) {
    CreateDirectoryW((Game+L"Logs").c_str(),nullptr); CreateDirectoryW((Game+L"Logs\\CKWorldTools").c_str(),nullptr);
    FILE* file{}; _wfopen_s(&file,(Game+L"Logs\\CKWorldTools\\native.log").c_str(),L"a, ccs=UTF-8");
    if(file){SYSTEMTIME t{};GetLocalTime(&t);fwprintf(file,L"[%04u-%02u-%02u %02u:%02u:%02u] %ls\n",t.wYear,t.wMonth,t.wDay,t.wHour,t.wMinute,t.wSecond,text.c_str());fclose(file);}
}
void ArchiveWarning(const std::wstring& error){
    Log(error);
    if(!Dispatcher||ArchiveWarningQueued.exchange(true))return;
    auto message=std::make_unique<std::wstring>(error);
    if(PostMessageW(Dispatcher,ArchiveWarningMessage,0,reinterpret_cast<LPARAM>(message.get())))message.release();
}
void UpdateLightingMenu(){
    if(!Main)return;auto menu=GetMenu(Main);const bool ready=LightEngine.Ready();
    EnableMenuItem(menu,LightingUndo,MF_BYCOMMAND|(ready&&LightingHistory.UndoCount()?MF_ENABLED:MF_GRAYED));
    EnableMenuItem(menu,LightingRedo,MF_BYCOMMAND|(ready&&LightingHistory.RedoCount()?MF_ENABLED:MF_GRAYED));
}
void ClearLightingHistory(const wchar_t* reason){
    if(LightingHistory.UndoCount()||LightingHistory.RedoCount())Log(std::wstring(L"Lighting history invalidated before ")+reason);
    LightingTokens.Invalidate();LightingHistory.Clear();UpdateLightingMenu();
}
bool AtomicLightingJson(const std::wstring& filename,const std::wstring& json,DWORD sequence){
    const int bytes=WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,json.data(),static_cast<int>(json.size()),nullptr,0,nullptr,nullptr);
    if(bytes<=0)return false;std::string utf8(static_cast<std::size_t>(bytes),'\0');
    if(!WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,json.data(),static_cast<int>(json.size()),utf8.data(),bytes,nullptr,nullptr))return false;
    const auto folder=Game+L"Logs\\CKWorldTools\\";CreateDirectoryW((Game+L"Logs").c_str(),nullptr);CreateDirectoryW(folder.c_str(),nullptr);
    const auto target=folder+filename,temporary=target+L"."+std::to_wstring(GetCurrentProcessId())+L"."+std::to_wstring(sequence)+L".tmp";
    HANDLE file=CreateFileW(temporary.c_str(),GENERIC_WRITE,FILE_SHARE_READ,nullptr,CREATE_ALWAYS,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(file==INVALID_HANDLE_VALUE)return false;DWORD written{};
    const bool ok=WriteFile(file,utf8.data(),static_cast<DWORD>(utf8.size()),&written,nullptr)&&written==utf8.size();CloseHandle(file);
    if(!ok||!MoveFileExW(temporary.c_str(),target.c_str(),MOVEFILE_REPLACE_EXISTING)){DeleteFileW(temporary.c_str());return false;}
    return true;
}
bool WriteLightingSnapshot(DWORD sequence){
    if(LightingOperationDepth)return false;
    if(!LightingTokens.Begin({Main,UIThread},sequence,LightingHistory.Revision()))return false;
    std::wstring json;if(CKWTLighting::Snapshot({Main,UIThread},json,LightEngine.Ready(),CKWTLighting::Tokens::Issuer,&LightingTokens)!=CKWTLighting::Status::Ok)return false;
    const auto history=L"\"history\":{\"enabled\":"+std::wstring(LightEngine.Ready()?L"true":L"false")+
        L",\"undo_count\":"+std::to_wstring(LightingHistory.UndoCount())+L",\"redo_count\":"+std::to_wstring(LightingHistory.RedoCount())+
        L",\"revision\":"+std::to_wstring(LightingHistory.Revision())+L",\"builtin_record_undo_verified\":false},";
    json.insert(1,L"\"transport_version\":1,\"pid\":"+std::to_wstring(GetCurrentProcessId())+L",\"request_sequence\":"+std::to_wstring(sequence)+
        L",\"snapshot_token\":"+CKWTLighting::Quote(CKWTLighting::HexToken(LightingTokens.Session()))+L","+history);
    const auto archives=ArchiveFallback.Counts();
    json.insert(1,L"\"editor_stock_archives\":{\"enabled\":"+std::wstring(ArchiveFallback.Ready()?L"true":L"false")+
        L",\"failed\":"+std::wstring(ArchiveFallback.Failed()?L"true":L"false")+L",\"validated\":"+std::to_wstring(archives.first)+
        L",\"refused\":"+std::to_wstring(archives.second)+L"},");
    return AtomicLightingJson(L"lighting_snapshot.json",json,sequence);
}
CKWTLighting::Status MoveLightingHistory(bool forward){
    using namespace CKWTLighting;const Context context{Main,UIThread};
    if(const auto state=Check(context);state!=Status::Ok)return state;
    if(!LightEngine.Ready()||!IsWindowEnabled(Main))return Status::InvalidHost;
    if(LightingOperationDepth)return Status::NativeRejected;
    const auto id=LightingHistory.NextId(forward);if(!id)return Status::NoUndo;
    Windows found{&context,{}};EnumThreadWindows(UIThread,FindWindow,reinterpret_cast<LPARAM>(&found));
    const auto roots=found.values;for(HWND root:roots)EnumChildWindows(root,FindWindow,reinterpret_cast<LPARAM>(&found));
    for(HWND window:found.values)if(LightDialog(context,window)&&LightEngine.id(LightEngine.original(window))==id){
        Log(L"Lighting Undo/Redo refused: close this light's native edit dialog first; pending edits are preserved.");return Status::NativeRejected;}
    LightingOperation operation;const auto state=LightingHistory.Move(forward);
    if(state==Status::RollbackFailed){LightingHistory.Clear();LightEngine.Disable();
        Log(L"Native Lighting rollback did not compare equal; history disabled for this process. Preserve diagnostics; do not save the failed trial.");}
    UpdateLightingMenu();
    Log(std::wstring(forward?L"Lighting Redo":L"Lighting Undo")+L" status="+std::to_wstring(DWORD(state))+L" FormID="+std::to_wstring(id));return state;
}
void ExecuteLightingCommand(const CKWTLighting::Command& request){
    using namespace CKWTLighting;Status status=Check({Main,UIThread});
    if(LightingOperationDepth)status=Status::NativeRejected;
    if(status==Status::Ok){
        if(!LightingTokens.Matches(request))status=Status::StaleValue;
        else if(request.operation==Operation::EditText||request.operation==Operation::UndoText){
            HWND dialog=LightingTokens.Resolve(request);
            if(!dialog)status=Status::StaleValue;
            else{const auto id=Fields[request.field-1].id;
                status=request.operation==Operation::EditText?ReplaceField({Main,UIThread},dialog,id,request.expected,request.value):
                    UndoField({Main,UIThread},dialog,id,request.expected);}
        }else if(request.history_revision!=LightingHistory.Revision())status=Status::StaleValue;
        else status=MoveLightingHistory(request.operation==Operation::RedoRecord);
    }
    LightingTokens.Invalidate();const DWORD fresh=LightingSnapshotSequence.fetch_add(1)+1;
    const bool refreshed=WriteLightingSnapshot(fresh);
    const auto id=HexToken(request.request_id);
    const auto json=L"{\"version\":1,\"pid\":"+std::to_wstring(GetCurrentProcessId())+L",\"request_id\":"+Quote(id)+
        L",\"status\":"+std::to_wstring(DWORD(status))+L",\"snapshot_sequence\":"+std::to_wstring(refreshed?fresh:0)+L"}";
    if(!AtomicLightingJson(L"lighting_result_"+std::to_wstring(GetCurrentProcessId())+L"_"+id+L".json",json,fresh))Log(L"Native lighting command result could not be written.");
}
LRESULT CALLBACK LightProc(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR){
    if(LightEngine.Ready()&&m==WM_COMMAND&&HIWORD(w)==BN_CLICKED&&(LOWORD(w)==IDOK||LOWORD(w)==1477)){
        // CK owns validation, checkout, CopyFrom, refresh, and dialog lifetime.
        // Snapshot only around the real native action; no new persistent form IDs.
        if(LightingOperationDepth)return DefSubclassProc(h,m,w,l);
        LightingOperation operation;void* original=LightEngine.original(h);const auto formId=LightEngine.id(original);
        void* before=LightingHistory.Begin(original);
        const auto result=DefSubclassProc(h,m,w,l);
        if(before){const auto current=LightEngine.lookup(formId);
            if(current==original&&LightingHistory.Finish(current,before)){
                Log(L"Lighting transaction captured native Apply/OK FormID="+std::to_wstring(formId));UpdateLightingMenu();
            }else if(current!=original){LightEngine.destroy(before);Log(L"Lighting transaction discarded: form lifetime changed.");}}
        return result;
    }
    if(m==WM_NCDESTROY)RemoveWindowSubclass(h,LightProc,id);
    return DefSubclassProc(h,m,w,l);
}

enum class EditorApp { Terrain, Creatures, Body };
struct EditorAppInfo { const wchar_t* directory; const wchar_t* script; const wchar_t* name; };
EditorAppInfo AppInfo(EditorApp app) {
    switch(app){
        case EditorApp::Creatures:return{L"Tools\\FalloutAnimationPipeline",L"creature_studio.py",L"Creature Studio"};
        case EditorApp::Body:return{L"Tools\\CKWorldTools",L"body_studio.py",L"Body Studio"};
        default:return{L"Tools\\CKWorldTools",L"app.py",L"Terrain editor"};
    }
}
void LaunchFX(HWND owner) {
    wchar_t blender[32768]{};
    GetPrivateProfileStringW(L"Runtime",L"Blender",L"",blender,_countof(blender),(Game+L"CKWorldTools.ini").c_str());
    if (!blender[0] && !SearchPathW(nullptr,L"blender.exe",nullptr,_countof(blender),blender,nullptr))
        ExpandEnvironmentStringsW(L"%ProgramFiles(x86)%\\Steam\\steamapps\\common\\Blender\\blender.exe",blender,_countof(blender));
    const auto directory=Game+L"Tools\\BlenderEffectWorkshop";
    const auto script=directory+L"\\new_variation_project.py";
    const auto args=L"--python \""+script+L"\"";
    if (GetFileAttributesW(script.c_str())==INVALID_FILE_ATTRIBUTES ||
        INT_PTR(ShellExecuteW(owner,L"open",blender,args.c_str(),directory.c_str(),SW_SHOWNORMAL))<=32)
        MessageBoxW(owner,L"Check the Effect Workshop installation and [Runtime] Blender in CKWorldTools.ini.",L"FX Variation Workshop",MB_OK|MB_ICONERROR);
}
void Launch(HWND owner,const wchar_t* flags,EditorApp app=EditorApp::Terrain) {
    wchar_t python[32768]{};GetPrivateProfileStringW(L"Runtime",L"Python",L"C:\\Python314\\pythonw.exe",python,_countof(python),(Game+L"CKWorldTools.ini").c_str());
    const auto info=AppInfo(app);
    const auto directory=Game+info.directory;
    const auto script=directory+L"\\"+info.script;
    if(GetFileAttributesW(script.c_str())==INVALID_FILE_ATTRIBUTES){MessageBoxW(owner,(std::wstring(info.name)+L" ("+info.script+L") is missing from "+info.directory+L".").c_str(),L"CK World Tools",MB_OK|MB_ICONERROR);return;}
    if(GetFileAttributesW(python)==INVALID_FILE_ATTRIBUTES){
        if(!SearchPathW(nullptr,L"pyw.exe",nullptr,_countof(python),python,nullptr)){
            MessageBoxW(owner,L"Set [Runtime] Python in CKWorldTools.ini to your pythonw.exe path.",L"CK World Tools",MB_OK|MB_ICONERROR);return;
        }
    }
    std::wstring params=L"\""+script+L"\" "+flags;
    SHELLEXECUTEINFOW execute{sizeof(execute)};execute.hwnd=owner;execute.lpVerb=L"open";execute.lpFile=python;execute.lpParameters=params.c_str();execute.lpDirectory=directory.c_str();execute.nShow=SW_SHOWNORMAL;
    if(!ShellExecuteExW(&execute))MessageBoxW(owner,(L"Could not start "+std::wstring(info.name)+L". Check CKWorldTools.ini and the native log.").c_str(),L"CK World Tools",MB_OK|MB_ICONERROR);
    else Log(std::wstring(info.name)+L" launched: "+flags);
}
int TerrainChoice(HWND owner) {
    const TASKDIALOG_BUTTON choices[]={{100,L"Native heightmap landscape\nContinue with Creation Kit's built-in worldspace creation."},{101,L"Mesh terrain\nOpen the mesh-terrain worldspace wizard."}};
    TASKDIALOGCONFIG c{sizeof(c)};c.hwndParent=owner;c.dwFlags=TDF_USE_COMMAND_LINKS|TDF_ALLOW_DIALOG_CANCELLATION;c.pszWindowTitle=L"New Worldspace";c.pszMainInstruction=L"Choose the terrain system";c.pszContent=L"Native heightmaps retain LAND editing. Mesh terrain uses ordinary mesh sections, collision and references.";c.cButtons=2;c.pButtons=choices;c.dwCommonButtons=TDCBF_CANCEL_BUTTON;c.nDefaultButton=100;
    int selected=IDCANCEL;HRESULT result=TaskDialogIndirect(&c,&selected,nullptr,nullptr);
    if(FAILED(result)){int fallback=MessageBoxW(owner,L"Create a native heightmap worldspace?\n\nYes: Creation Kit native heightmap\nNo: mesh terrain wizard\nCancel: return without creating anything",L"New Worldspace",MB_YESNOCANCEL|MB_ICONQUESTION);selected=fallback==IDYES?100:fallback==IDNO?101:IDCANCEL;}
    return selected;
}
UINT FindNewCommand(HMENU menu) {
    for(int i=0;i<GetMenuItemCount(menu);++i){wchar_t name[256]{};GetMenuStringW(menu,i,name,_countof(name),MF_BYPOSITION);std::wstring text=name;text.erase(std::remove(text.begin(),text.end(),L'&'),text.end());auto tab=text.find(L'\t');if(tab!=std::wstring::npos)text.resize(tab);while(!text.empty()&&(text.back()==L'.'||text.back()==L' '||text.back()==0x2026))text.pop_back();if(_wcsicmp(text.c_str(),L"New")==0)return GetMenuItemID(menu,i);if(auto child=GetSubMenu(menu,i)){UINT id=FindNewCommand(child);if(id!=UINT(-1))return id;}}
    return UINT(-1);
}
LRESULT CALLBACK WorldProc(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR) {
    if(m==WM_INITMENUPOPUP){LRESULT result=DefSubclassProc(h,m,w,l);UINT command=FindNewCommand(reinterpret_cast<HMENU>(w));if(command!=UINT(-1)){SetPropW(h,L"CKWT.NewWorldspaceCommand",reinterpret_cast<HANDLE>(UINT_PTR(command)+1));Log(L"World Spaces New command observed: "+std::to_wstring(command));}return result;}
    if(m==WM_COMMAND){auto stored=UINT_PTR(GetPropW(h,L"CKWT.NewWorldspaceCommand"));if((stored&&LOWORD(w)==stored-1)||(!stored&&LOWORD(w)==249)){int choice=TerrainChoice(h);Log(L"Native World Spaces New choice: "+std::to_wstring(choice));if(choice==101){Launch(h,L"--new-worldspace --terrain mesh");return 0;}if(choice!=100)return 0;}}
    if(m==WM_NCDESTROY){RemovePropW(h,L"CKWT.NewWorldspaceCommand");RemoveWindowSubclass(h,WorldProc,id);}
    return DefSubclassProc(h,m,w,l);
}
LRESULT CALLBACK MainProc(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR) {
    // Native checkout/refresh may dispatch nested messages. File/data/close must
    // never tear down forms while a temporary snapshot or CopyFrom is in flight.
    if(LightingOperationDepth&&(m==WM_COMMAND||m==WM_CLOSE)){
        Log(L"Main command refused while a native Lighting transaction is active.");return 0;
    }
    if(m==WM_INITMENUPOPUP)UpdateLightingMenu();
    if(m==WM_CLOSE)ClearLightingHistory(L"editor close");
    // Conservative lifecycle rule: native file/data/save and other main commands
    // clear all borrowed-form history BEFORE CK may replace loaded records.
    if(m==WM_COMMAND&&LOWORD(w)!=LightingUndo&&LOWORD(w)!=LightingRedo&&LOWORD(w)!=CKWTQuestUI::OpenCommand)ClearLightingHistory(L"native main command");
    if(m==WM_COMMAND){switch(LOWORD(w)){
        case CKWTQuestUI::OpenCommand:CKWTQuestUI::Open();return 0;
        case LightingUndo:MoveLightingHistory(false);return 0;
        case LightingRedo:MoveLightingHistory(true);return 0;
        case OpenTerrain:Launch(h,L"");return 0;
        case OpenCreatures:Launch(h,L"",EditorApp::Creatures);return 0;
        case OpenBody:Launch(h,(L"--plugin \""+CKWTBody::ActivePlugin(h)+L"\"").c_str(),EditorApp::Body);return 0;
        case OpenClothing:Launch(h,(L"--plugin \""+CKWTBody::ActivePlugin(h)+L"\" --tab clothing").c_str(),EditorApp::Body);return 0;
        case OpenFX:LaunchFX(h);return 0;
        case NewWorldspace:Launch(h,L"--new-worldspace");return 0;
        case About:MessageBoxW(h,ScaleActive?L"CK World Tools\nScale extent: 0.01 to 100\nTerrain editor and worldspace chooser installed.":L"CK World Tools\nTerrain editor and worldspace chooser installed.\nScale patch is inactive; inspect Logs\\CKWorldTools\\native.log.",L"CK World Tools",MB_OK|MB_ICONINFORMATION);return 0;
    }}
    if(m==WM_NCDESTROY){Main=nullptr;RemoveWindowSubclass(h,MainProc,id);}return DefSubclassProc(h,m,w,l);
}
BOOL CALLBACK DiscoverScaleControls(HWND h,LPARAM) {
    DWORD pid{};
    if(GetCurrentThreadId()!=UIThread||GetWindowThreadProcessId(h,&pid)!=UIThread||pid!=GetCurrentProcessId())return TRUE;
    // Identify the shipped reference 3D page by its group of control IDs.
    if(!ScaleActive||!GetDlgItem(h,1025)||!GetDlgItem(h,1122)||!GetDlgItem(h,1095))return TRUE;
    HWND spin=GetDlgItem(h,1000);if(!spin||GetPropW(spin,L"CKWT.ScaleRange"))return TRUE;
    wchar_t cls[64]{};
    if(GetWindowThreadProcessId(spin,&pid)!=UIThread||pid!=GetCurrentProcessId()||
       !GetClassNameW(spin,cls,_countof(cls))||_wcsicmp(cls,UPDOWN_CLASSW)!=0)return TRUE;
    int low{},high{};SendMessageW(spin,UDM_GETRANGE32,reinterpret_cast<WPARAM>(&low),reinterpret_cast<LPARAM>(&high));
    // Keep custom spinner semantics untouched; expand the native hundredths range.
    if(high==1000&&low>=0){SendMessageW(spin,UDM_SETRANGE32,low,10000);++ScaleExpansions;Log(L"Reference scale spinner maximum expanded to 10000 hundredths; minimum retained.");}
    SetPropW(spin,L"CKWT.ScaleRange",reinterpret_cast<HANDLE>(1));return TRUE;
}
bool SameUIThread(HWND h) {
    DWORD pid{};return GetCurrentThreadId()==UIThread&&GetWindowThreadProcessId(h,&pid)==UIThread&&pid==GetCurrentProcessId();
}
void InspectDialog(HWND h,ULONG_PTR reason) {
    if(!SameUIThread(h))return;
    wchar_t cls[64]{};GetClassNameW(h,cls,_countof(cls));if(wcscmp(cls,L"#32770")!=0)return;
    auto observed=reinterpret_cast<ULONG_PTR>(GetPropW(h,L"CKWT.DiscoveryBits"));
    if(observed&reason)return;
    SetPropW(h,L"CKWT.DiscoveryBits",reinterpret_cast<HANDLE>(observed|reason));++DialogScans;
    wchar_t title[256]{};GetWindowTextW(h,title,_countof(title));
    if(LightEngine.Ready()&&CKWTLighting::LightDialog({Main,UIThread},h)){
        DWORD_PTR data{};if(!GetWindowSubclass(h,LightProc,LightSubclass,&data))SetWindowSubclass(h,LightProc,LightSubclass,0);
    }
    if((wcscmp(title,L"World Spaces")==0||wcsncmp(title,L"WorldSpace:",11)==0)&&GetDlgItem(h,2064)){
        DWORD_PTR data{};if(!GetWindowSubclass(h,WorldProc,WorldSubclass,&data)&&SetWindowSubclass(h,WorldProc,WorldSubclass,0)){++WorldHooks;Log(L"World Spaces context observer installed.");}
    }
    CKWTQuestUI::Observe(h,Module,Main,UIThread,Log,CKWTQuestNative::RecordToken,CKWTQuestNative::MatchesStageQuest);
    if(CKWTBody::Observe(h,Module,Main,[](HWND owner,const std::wstring& arguments){Launch(owner,arguments.c_str(),EditorApp::Body);}))Log(L"Body Studio buttons added to Actor dialog.");
    DiscoverScaleControls(h,0);
}
BOOL CALLBACK InspectChildDialog(HWND h,LPARAM reason) {InspectDialog(h,static_cast<ULONG_PTR>(reason));return TRUE;}
BOOL CALLBACK Discover(HWND h,LPARAM reason) {
    if(!SameUIThread(h))return TRUE;
    wchar_t cls[256]{};GetClassNameW(h,cls,_countof(cls));
    if(!Main&&wcsncmp(cls,L"Creation Kit ",13)==0&&GetMenu(h)){
        if(SetWindowSubclass(h,MainProc,MainSubclass,0)){
            Main=h;HMENU menu=CreatePopupMenu();AppendMenuW(menu,MF_STRING,OpenTerrain,L"Mesh Terrain Editor...");AppendMenuW(menu,MF_STRING,NewWorldspace,L"New Worldspace...");AppendMenuW(menu,MF_SEPARATOR,0,nullptr);AppendMenuW(menu,MF_STRING,CKWTQuestUI::OpenCommand,L"Quest Workbench...");AppendMenuW(menu,MF_STRING,OpenCreatures,L"Creature Studio...");AppendMenuW(menu,MF_STRING,OpenFX,L"FX Variation Workshop...");AppendMenuW(menu,MF_STRING,OpenBody,L"Body Studio...");AppendMenuW(menu,MF_STRING,OpenClothing,L"Clothing Studio...");AppendMenuW(menu,MF_SEPARATOR,0,nullptr);AppendMenuW(menu,MF_STRING|MF_GRAYED,LightingUndo,L"Lighting Undo");AppendMenuW(menu,MF_STRING|MF_GRAYED,LightingRedo,L"Lighting Redo");AppendMenuW(menu,MF_SEPARATOR,0,nullptr);AppendMenuW(menu,MF_STRING|MF_GRAYED,0,ScaleActive?L"Scale extent: 0.01 - 100":L"Scale extent patch inactive");AppendMenuW(menu,MF_STRING,About,L"About / Status");AppendMenuW(GetMenu(h),MF_POPUP,reinterpret_cast<UINT_PTR>(menu),L"CK WORLD TOOLS");DrawMenuBar(h);Log(L"Main menu installed.");
        }
    }
    InspectDialog(h,static_cast<ULONG_PTR>(reason));
    EnumChildWindows(h,InspectChildDialog,reason);
    return TRUE;
}
LRESULT CALLBACK DispatcherProc(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR,DWORD_PTR) {
    if(m==ArchiveWarningMessage){std::unique_ptr<std::wstring> message(reinterpret_cast<std::wstring*>(l));
        if(message)MessageBoxW(Main,message->c_str(),L"CK World Tools — stock archive guard",MB_OK|MB_ICONERROR);return 0;}
    if(m==LightingCommandMessage){std::unique_ptr<CKWTLighting::Command> command(reinterpret_cast<CKWTLighting::Command*>(l));
        try{if(command)ExecuteLightingCommand(*command);}catch(...){Log(L"Native lighting command failed before a result was available.");}return 0;}
    if(m==LightingSnapshotMessage){if(!WriteLightingSnapshot(static_cast<DWORD>(w)))Log(L"Native lighting snapshot failed.");return 0;}
    if(m==DeferredDiscover){++DeferredEvents;Discover(reinterpret_cast<HWND>(w),l);return 0;}
    return DefSubclassProc(h,m,w,l);
}
LRESULT CALLBACK DialogCreated(int code,WPARAM w,LPARAM l) {
    if(code==HCBT_CREATEWND||code==HCBT_ACTIVATE){
        // Never walk controls or subclass from inside a creation callback. The
        // queued message runs after the dialog has populated its children.
        wchar_t cls[256]{};GetClassNameW(reinterpret_cast<HWND>(w),cls,_countof(cls));
        if(wcscmp(cls,L"#32770")==0||(!Main&&wcsncmp(cls,L"Creation Kit ",13)==0))
            PostMessageW(Dispatcher,DeferredDiscover,w,code==HCBT_CREATEWND?CreateReason:ActivateReason);
    }
    return CallNextHookEx(nullptr,code,w,l);
}
bool StartDispatcher() {
    if(Initialized)return true;
    if(GetCurrentThreadId()!=UIThread)return false;
    Log(CKWTQuestNative::Initialize()?L"Quest Workbench read-only record identity available for the exact guarded CK build.":
        L"Quest Workbench record identity unavailable: exact editor digest or accessor guard differs; native editing remains available.");
    if(GetPrivateProfileIntW(L"Lighting",L"ExperimentalNativeHistory",0,(Game+L"CKWorldTools.ini").c_str())==1){
        Log(LightEngine.Initialize()?L"Experimental native Lighting history enabled for exact guarded CK build; live pilot acceptance still required.":
            L"Native Lighting history refused: binary digest or in-memory guard mismatch.");
    }
    Dispatcher=CreateWindowExW(0,L"STATIC",L"CK World Tools dispatcher",0,0,0,0,0,HWND_MESSAGE,nullptr,Module,nullptr);
    if(!Dispatcher||!SetWindowSubclass(Dispatcher,DispatcherProc,DispatcherSubclass,0)){if(Dispatcher)DestroyWindow(Dispatcher);Dispatcher=nullptr;Log(L"Could not create UI dispatcher.");return false;}
    DialogHook=SetWindowsHookExW(WH_CBT,DialogCreated,Module,UIThread);
    if(!DialogHook){DestroyWindow(Dispatcher);Dispatcher=nullptr;Log(L"Could not install dialog creation observer.");return false;}
    Initialized=true;++InitialScans;EnumThreadWindows(UIThread,Discover,InitialReason);
    if(GetPrivateProfileIntW(L"Archives",L"StockEditorFallback",0,(Game+L"CKWorldTools.ini").c_str())==1){
        if(!ArchiveFallback.Initialize(Game,Log,ArchiveWarning))
            ArchiveWarning(L"Stock editor archive guard could not activate: exact CK code, directory identity or hook prerequisites did not match. Do not load DLC using CE archives in this session. Close CK and inspect native.log. The startup archive INI aliases are still required.");
    }
    Log(L"Event-driven UI dispatcher installed on thread "+std::to_wstring(GetCurrentThreadId())+L"; no polling timer.");return true;
}
void CompleteBootstrapOnUI() {
    if(!ScaleActive)ScaleActive=InstallScalePatch(Log);
    bool success=StartDispatcher();Bootstrap.store(success?Ready:Failed,std::memory_order_release);
    if(auto hook=StartHook.exchange(nullptr))UnhookWindowsHookEx(hook);
    if(auto event=ReadyEvent.load())SetEvent(event);
}
LRESULT CALLBACK StartOnUIThread(int code,WPARAM w,LPARAM l) {
    int expected=Starting;
    if(code>=0&&Bootstrap.compare_exchange_strong(expected,Initializing))CompleteBootstrapOnUI();
    return CallNextHookEx(nullptr,code,w,l);
}
BOOL CALLBACK FindUIThread(HWND h,LPARAM) {
    DWORD pid{};auto thread=GetWindowThreadProcessId(h,&pid);wchar_t name[256]{};GetClassNameW(h,name,_countof(name));
    if(pid==GetCurrentProcessId()&&wcsncmp(name,L"Creation Kit ",13)==0&&GetMenu(h)){UIThread=thread;return FALSE;}return TRUE;
}
// Exactly one caller may modify startup globals. Other concurrent launchers
// report a pending bootstrap without waiting on or resetting its event.
bool OwnBootstrap() {
    int phase=Bootstrap.load(std::memory_order_acquire);
    while(phase==Idle||phase==Failed){
        // A failure is published just before the completing UI callback signals
        // its event. Do not let a retry reset that event until signalling ended.
        if(phase==Failed){auto event=ReadyEvent.load();if(event&&WaitForSingleObject(event,0)==WAIT_TIMEOUT)return false;}
        if(Bootstrap.compare_exchange_weak(phase,Starting))return true;
    }
    return false;
}
bool VerifyEditor() {
    wchar_t exe[32768]{};GetModuleFileNameW(nullptr,exe,_countof(exe));auto pos=std::wstring(exe).find_last_of(L"\\/");Game=std::wstring(exe).substr(0,pos+1);
    // The scale patch guards itself by instruction pattern, so only the executable name is checked here.
    if(_wcsicmp(exe+pos+1,L"CreationKit.exe")!=0){Log(L"Unsupported editor executable; no patches/hooks installed.");Bootstrap.store(Failed);return false;}
    return true;
}
}

extern "C" {
__declspec(dllexport) PluginVersion CKPEPlugin_Version={1,3,"CK World Tools","Local tools",2,0,{Runtime137,Runtime240,0},0,{}};
__declspec(dllexport) bool CKPEPlugin_HasDependencies() noexcept{return false;}
__declspec(dllexport) std::uint32_t CKPEPlugin_GetDependCount() noexcept{return 0;}
__declspec(dllexport) const char* CKPEPlugin_GetDependAt(std::uint32_t) noexcept{return nullptr;}
__declspec(dllexport) std::uint32_t CKPEPlugin_Load(const PluginInterface* api) noexcept {
    if(!api||!SupportedRuntime(api->RuntimeVersion))return 0;
    if(!OwnBootstrap())return Bootstrap.load()==Ready?1:0;
    if(!VerifyEditor())return 0;
    UIThread=GetCurrentThreadId();Bootstrap.store(Initializing);CompleteBootstrapOnUI();return Bootstrap.load()==Ready?1:0;
}
// Explicit entry point for editors whose installed CKPE predates API plugin loading.
__declspec(dllexport) DWORD WINAPI CKWT_Start(void*) noexcept {
    if(!OwnBootstrap()){auto phase=Bootstrap.load();return phase==Ready?1:(phase==Starting||phase==Initializing?2:0);}
    if(!VerifyEditor())return 0;
    UIThread=0;EnumWindows(FindUIThread,0);
    if(!UIThread){Log(L"Main Creation Kit window is not ready; run the launcher again after startup.");Bootstrap.store(Failed);return 0;}
    // The UI thread must never wait for a callback that it must dispatch itself.
    if(GetCurrentThreadId()==UIThread){Bootstrap.store(Initializing);CompleteBootstrapOnUI();return Bootstrap.load()==Ready?1:0;}
    if(!ReadyEvent.load())ReadyEvent.store(CreateEventW(nullptr,TRUE,FALSE,nullptr));
    if(!ReadyEvent.load()){Bootstrap.store(Failed);return 0;}
    ResetEvent(ReadyEvent.load());
    StartHook.store(SetWindowsHookExW(WH_GETMESSAGE,StartOnUIThread,Module,UIThread));
    if(!StartHook.load()){Log(L"Could not install the UI startup hook.");SetEvent(ReadyEvent.load());Bootstrap.store(Failed);return 0;}
    Log(L"Compatible standalone bridge queued for CK UI thread "+std::to_wstring(UIThread));
    if(!PostThreadMessageW(UIThread,WM_NULL,0,0)){
        if(auto hook=StartHook.exchange(nullptr))UnhookWindowsHookEx(hook);
        SetEvent(ReadyEvent.load());Bootstrap.store(Failed);return 0;
    }
    // Windows removes thread-owned hooks when their installing thread exits.
    WaitForSingleObject(ReadyEvent.load(),45000);
    auto phase=Bootstrap.load(std::memory_order_acquire);
    if(phase==Ready)return 1;
    if(phase==Initializing)return 2; // An in-flight UI callback owns completion.
    if(phase==Failed)return 0;
    int expected=Starting;
    if(Bootstrap.compare_exchange_strong(expected,Failed)){
        if(auto hook=StartHook.exchange(nullptr))UnhookWindowsHookEx(hook);
        SetEvent(ReadyEvent.load());
        return 0;
    }
    phase=Bootstrap.load();return phase==Ready?1:(phase==Starting||phase==Initializing?2:0);
}
struct CKWTDiscoveryStats {
    std::uint64_t size,version,initial_scans,deferred_events,dialog_scans,scale_expansions,world_hooks;
};
__declspec(dllexport) DWORD WINAPI CKWT_GetDiscoveryStats(CKWTDiscoveryStats* result,DWORD bytes) noexcept {
    if(!result||bytes<sizeof(*result))return 0;
    *result={sizeof(*result),1,InitialScans.load(),DeferredEvents.load(),DialogScans.load(),ScaleExpansions.load(),WorldHooks.load()};return 1;
}
// Lighting API v1 distinguishes native Edit-control undo from CK document undo.
// Field edits never click OK/Apply. The explicit experimental transaction API
// below remains separate and is not exposed by the launcher command protocol.
__declspec(dllexport) DWORD WINAPI CKWT_GetLightingCapabilities(CKWTLightingCapabilities* result,DWORD bytes) noexcept {
    if(!result||bytes<sizeof(*result))return 0;
    *result={sizeof(*result),1,1,1,1,1,1,LightEngine.Ready()?1u:0u,0};return 1;
}
// Remote/bootstrap-safe request: actual HWND access remains on the existing UI
// dispatcher. Returns a request sequence, not a claim that the file is written.
__declspec(dllexport) DWORD WINAPI CKWT_RequestLightingSnapshot(void*) noexcept{
    if(Bootstrap.load(std::memory_order_acquire)!=Ready||!Dispatcher)return 0;
    const DWORD sequence=LightingSnapshotSequence.fetch_add(1)+1;
    return PostMessageW(Dispatcher,LightingSnapshotMessage,sequence,0)?sequence:0;
}
__declspec(dllexport) DWORD WINAPI CKWT_QueueLightingCommand(const CKWTLighting::Command* request) noexcept{
    try{
        if(Bootstrap.load(std::memory_order_acquire)!=Ready||!Dispatcher||!request)return 0;
        MEMORY_BASIC_INFORMATION memory{};if(!VirtualQuery(request,&memory,sizeof(memory))||memory.State!=MEM_COMMIT||
            memory.Protect&(PAGE_GUARD|PAGE_NOACCESS))return 0;
        const auto start=reinterpret_cast<std::uintptr_t>(request),end=reinterpret_cast<std::uintptr_t>(memory.BaseAddress)+memory.RegionSize;
        if(start>end||sizeof(*request)>end-start)return 0;
        auto command=std::make_unique<CKWTLighting::Command>(*request);
        if(!CKWTLighting::ValidCommand(*command)||command->pid!=GetCurrentProcessId())return 0;
        if(!PostMessageW(Dispatcher,LightingCommandMessage,0,reinterpret_cast<LPARAM>(command.get())))return 0;
        command.release();return 1;
    }catch(...){return 0;}
}
__declspec(dllexport) DWORD WINAPI CKWT_GetLightingHistoryState(CKWTLightingHistoryState* result,DWORD bytes) noexcept{
    if(!result||bytes<sizeof(*result))return 0;
    if(GetCurrentThreadId()!=UIThread)return DWORD(CKWTLighting::Status::WrongThread);
    *result={sizeof(*result),1,LightEngine.Ready()?1u:0u,static_cast<DWORD>(LightingHistory.UndoCount()),
             static_cast<DWORD>(LightingHistory.RedoCount()),0};return 1;
}
__declspec(dllexport) DWORD WINAPI CKWT_ApplyOpenLightTransaction(HWND dialog) noexcept{
    try{
        using namespace CKWTLighting;const Context context{Main,UIThread};
        if(const auto state=Check(context);state!=Status::Ok)return DWORD(state);
        if(!LightEngine.Ready()||!LightDialog(context,dialog))return DWORD(Status::InvalidHost);
        HWND apply=GetDlgItem(dialog,1477);
        if(!ClassIs(apply,L"Button")||!IsWindowEnabled(apply))return DWORD(Status::NativeRejected);
        DWORD_PTR data{};if(!GetWindowSubclass(dialog,LightProc,LightSubclass,&data))return DWORD(Status::NativeRejected);
        const auto before=LightingHistory.Commits();
        SendMessageW(dialog,WM_COMMAND,MAKEWPARAM(1477,BN_CLICKED),reinterpret_cast<LPARAM>(apply));
        return DWORD(LightingHistory.Commits()>before?Status::Ok:Status::NativeRejected);
    }catch(...){return DWORD(CKWTLighting::Status::NativeRejected);}
}
__declspec(dllexport) DWORD WINAPI CKWT_MoveLightingHistory(DWORD redo) noexcept{
    try{if(redo>1)return DWORD(CKWTLighting::Status::InvalidValue);return DWORD(MoveLightingHistory(redo!=0));}
    catch(...){return DWORD(CKWTLighting::Status::NativeRejected);}
}
__declspec(dllexport) DWORD WINAPI CKWT_CopyLightingSnapshot(wchar_t* output,DWORD characters,DWORD* required) noexcept {
    try {
        if(Bootstrap.load(std::memory_order_acquire)!=Ready)return DWORD(CKWTLighting::Status::InvalidHost);
        std::wstring json;const auto status=CKWTLighting::Snapshot({Main,UIThread},json,LightEngine.Ready());
        if(status!=CKWTLighting::Status::Ok)return DWORD(status);
        const DWORD need=static_cast<DWORD>(json.size()+1);if(required)*required=need;
        if(!output||characters<need)return DWORD(CKWTLighting::Status::BufferTooSmall);
        std::copy(json.begin(),json.end(),output);output[json.size()]=0;return DWORD(status);
    } catch(...){return DWORD(CKWTLighting::Status::NativeRejected);}
}
__declspec(dllexport) DWORD WINAPI CKWT_ReplaceOpenLightField(const CKWTLightingEdit* request,DWORD bytes) noexcept {
    try {
        if(!request||bytes<sizeof(*request)||request->size!=sizeof(*request)||request->version!=1||
           !request->expected_text||!request->replacement_text||Bootstrap.load()!=Ready)return DWORD(CKWTLighting::Status::InvalidHost);
        return DWORD(CKWTLighting::ReplaceField({Main,UIThread},request->dialog,request->control_id,
                                               request->expected_text,request->replacement_text));
    } catch(...){return DWORD(CKWTLighting::Status::NativeRejected);}
}
__declspec(dllexport) DWORD WINAPI CKWT_UndoOpenLightField(const CKWTLightingEdit* request,DWORD bytes) noexcept {
    try {
        if(!request||bytes<sizeof(*request)||request->size!=sizeof(*request)||request->version!=1||
           !request->expected_text||Bootstrap.load()!=Ready)return DWORD(CKWTLighting::Status::InvalidHost);
        return DWORD(CKWTLighting::UndoField({Main,UIThread},request->dialog,request->control_id,request->expected_text));
    } catch(...){return DWORD(CKWTLighting::Status::NativeRejected);}
}
__declspec(dllexport) DWORD WINAPI CKWT_DispatchNativeUndo(DWORD redo) noexcept {
    try {
        if(Bootstrap.load()!=Ready||redo>1)return DWORD(CKWTLighting::Status::InvalidHost);
        return DWORD(CKWTLighting::DispatchNativeUndo({Main,UIThread},redo!=0));
    } catch(...){return DWORD(CKWTLighting::Status::NativeRejected);}
}
__declspec(dllexport) DWORD WINAPI CKWT_WriteDiagnostics(void*) noexcept {
    if(Bootstrap.load(std::memory_order_acquire)!=Ready)return 0;
    FILE* file{};_wfopen_s(&file,(Game+L"Logs\\CKWorldTools\\discovery.json").c_str(),L"w");if(!file)return 0;
    CKWTDiscoveryStats value{};CKWT_GetDiscoveryStats(&value,sizeof(value));
    fprintf(file,"{\n  \"version\": 2,\n  \"pid\": %lu,\n  \"polling_timer\": false,\n  \"initial_scans\": %llu,\n  \"deferred_events\": %llu,\n  \"dialog_scans\": %llu,\n  \"scale_expansions\": %llu,\n  \"world_hooks\": %llu\n}\n",GetCurrentProcessId(),value.initial_scans,value.deferred_events,value.dialog_scans,value.scale_expansions,value.world_hooks);
    fclose(file);return 1;
}
}
// /MT requires CRT thread attach/detach notifications; do not disable them.
BOOL WINAPI DllMain(HINSTANCE h,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH)Module=h;return TRUE;}
