// Own-window integration: no CK process, executable memory, or game patches.
#include "ckworldtools.cpp"
#include <cassert>
#include <cstdio>
#include <thread>

namespace {
int ForwardedCommands=0;
std::wstring BodyArguments;
LRESULT CALLBACK OwnedHost(HWND h,UINT m,WPARAM w,LPARAM l){if(m==WM_COMMAND)++ForwardedCommands;return DefWindowProcW(h,m,w,l);}
INT_PTR CALLBACK EmptyDialog(HWND,UINT,WPARAM,LPARAM){return FALSE;}
HWND Dialog(const wchar_t* title) {
    struct Template { DLGTEMPLATE dialog; WORD menu,windowClass,title; } form{};
    form.dialog.style=WS_POPUP|WS_CAPTION|DS_MODALFRAME;
    form.dialog.cx=240;form.dialog.cy=180;
    HWND window=CreateDialogIndirectParamW(GetModuleHandleW(nullptr),&form.dialog,nullptr,EmptyDialog,0);
    assert(window);SetWindowTextW(window,title);return window;
}
HWND Control(HWND parent,const wchar_t* cls,int id) {
    HWND control=CreateWindowExW(0,cls,L"",WS_CHILD,0,0,40,20,parent,reinterpret_cast<HMENU>(INT_PTR(id)),GetModuleHandleW(nullptr),nullptr);
    assert(control);return control;
}
HWND ScalePage(int minimum=1,bool realSpinner=true) {
    HWND page=Dialog(L"Reference 3D page");
    Control(page,L"EDIT",1025);Control(page,L"BUTTON",1122);Control(page,L"EDIT",1095);
    HWND spinner=Control(page,realSpinner?UPDOWN_CLASSW:L"EDIT",1000);
    if(realSpinner)SendMessageW(spinner,UDM_SETRANGE32,minimum,1000);
    return page;
}
void Pump(DWORD milliseconds) {
    auto until=GetTickCount64()+milliseconds;
    do{MSG msg{};while(PeekMessageW(&msg,nullptr,0,0,PM_REMOVE)){TranslateMessage(&msg);DispatchMessageW(&msg);}Sleep(1);}while(GetTickCount64()<until);
}
CKWTDiscoveryStats Stats() {CKWTDiscoveryStats result{};assert(CKWT_GetDiscoveryStats(&result,sizeof(result)));return result;}
void CheckRange(HWND page,int expectedMinimum,int expectedMaximum) {
    int low{},high{};SendMessageW(GetDlgItem(page,1000),UDM_GETRANGE32,reinterpret_cast<WPARAM>(&low),reinterpret_cast<LPARAM>(&high));
    assert(low==expectedMinimum&&high==expectedMaximum);
}
}

int main() {
    INITCOMMONCONTROLSEX common{sizeof(common),ICC_UPDOWN_CLASS|ICC_LISTVIEW_CLASSES};assert(InitCommonControlsEx(&common));
    Module=GetModuleHandleW(nullptr);UIThread=GetCurrentThreadId();ScaleActive=true;
    wchar_t testPath[32768]{};GetModuleFileNameW(nullptr,testPath,_countof(testPath));Game=testPath;
    Game.resize(Game.find_last_of(L"\\/")+1);Game+=L"test-output\\";CreateDirectoryW(Game.c_str(),nullptr);
    WNDCLASSW mainClass{};mainClass.lpfnWndProc=OwnedHost;mainClass.hInstance=Module;mainClass.lpszClassName=L"Creation Kit Synthetic Bridge Test";
    assert(RegisterClassW(&mainClass));HMENU menu=CreateMenu();AppendMenuW(menu,MF_STRING,123,L"File");
    HWND mainWindow=CreateWindowExW(0,mainClass.lpszClassName,L"Synthetic CK bridge host",WS_OVERLAPPED,0,0,400,300,nullptr,menu,Module,nullptr);assert(mainWindow);

    assert(StartDispatcher());Pump(30);auto initial=Stats();assert(initial.initial_scans==1);
    {LightingOperation guard;SendMessageW(mainWindow,WM_COMMAND,123,0);assert(ForwardedCommands==0);
        SendMessageW(mainWindow,WM_CLOSE,0,0);assert(IsWindow(mainWindow));}
    SendMessageW(mainWindow,WM_COMMAND,123,0);assert(ForwardedCommands==1);
    assert(WriteLightingSnapshot(55));
    const auto previousPhase=Bootstrap.load();Bootstrap.store(Ready);
    assert(CKWT_RequestLightingSnapshot(nullptr));Pump(30);Bootstrap.store(previousPhase);
    assert(GetFileAttributesW((Game+L"Logs\\CKWorldTools\\lighting_snapshot.json").c_str())!=INVALID_FILE_ATTRIBUTES);
    // Exercise the actual exported remote-safe queue and UI dispatcher using
    // only this process's synthetic native Light dialog. No CK native engine.
    HWND light=Dialog(L"Light: guarded transport");SetWindowLongPtrW(light,GWLP_HWNDPARENT,reinterpret_cast<LONG_PTR>(mainWindow));
    SetWindowTextW(Control(light,L"Edit",5500),L"CKWSyntheticLight");
    for(const auto& field:CKWTLighting::Fields)SetWindowTextW(Control(light,L"Edit",field.id),field.id==5058?L"256":L"1");
    Control(light,L"Button",IDOK);Control(light,L"Button",IDCANCEL);Pump(30);
    Bootstrap.store(Ready);LightingSnapshotSequence.store(100);assert(WriteLightingSnapshot(100));
    CKWTLighting::Command command;command.pid=GetCurrentProcessId();command.snapshot_sequence=100;command.snapshot_token=LightingTokens.Session();
    command.dialog_token=LightingTokens.Issue(light);command.operation=CKWTLighting::Operation::EditText;command.field=1;command.request_id=101;
    wcscpy_s(command.expected,L"256");wcscpy_s(command.value,L"512");
    auto badCommand=command;badCommand.pid++;assert(!CKWT_QueueLightingCommand(&badCommand));assert(!CKWT_QueueLightingCommand(nullptr));
    std::atomic<DWORD> queued{};std::thread transport([&]{queued=CKWT_QueueLightingCommand(&command);});transport.join();assert(queued==1);
    assert(CKWTLighting::Text(GetDlgItem(light,5058))==L"256");Pump(30);assert(CKWTLighting::Text(GetDlgItem(light,5058))==L"512");
    assert(LightingTokens.Session()!=command.snapshot_token);
    assert(CKWT_QueueLightingCommand(&command));Pump(30);assert(CKWTLighting::Text(GetDlgItem(light,5058))==L"512"); // consumed snapshot
    command.snapshot_sequence=LightingSnapshotSequence.load();command.snapshot_token=LightingTokens.Session();command.dialog_token=LightingTokens.Issue(light);
    command.operation=CKWTLighting::Operation::UndoText;command.request_id++;wcscpy_s(command.expected,L"512");memset(command.value,0,sizeof(command.value));
    assert(CKWT_QueueLightingCommand(&command));Pump(30);assert(CKWTLighting::Text(GetDlgItem(light,5058))==L"256");
    std::wstring tokenSnapshot;assert(CKWTLighting::Snapshot({Main,UIThread},tokenSnapshot,false,CKWTLighting::Tokens::Issuer,&LightingTokens)==CKWTLighting::Status::Ok);
    assert(tokenSnapshot.find(L"\"hwnd\"")==std::wstring::npos);
    assert(!LightEngine.Ready()&&!LightingHistory.UndoCount());
    DestroyWindow(light);
    HWND page=ScalePage();Pump(60);CheckRange(page,1,10000);
    auto afterScale=Stats();assert(afterScale.scale_expansions==1);

    HWND customMinimum=ScalePage(5);Pump(30);CheckRange(customMinimum,5,10000);
    HWND wrongClass=ScalePage(1,false);Pump(30);assert(Stats().scale_expansions==2);

    HWND world=Dialog(L"WorldSpace: Synthetic");Control(world,WC_LISTVIEWW,2064);Pump(60);
    DWORD_PTR refData{};assert(GetWindowSubclass(world,WorldProc,WorldSubclass,&refData));assert(Stats().world_hooks==1);

    // The old polling period was 500 ms. Nothing may rediscover controls while
    // the host idles through several of those periods.
    auto beforeIdle=Stats();Pump(1600);auto afterIdle=Stats();
    assert(afterIdle.initial_scans==beforeIdle.initial_scans);
    assert(afterIdle.deferred_events==beforeIdle.deferred_events);
    assert(afterIdle.dialog_scans==beforeIdle.dialog_scans);
    assert(afterIdle.scale_expansions==beforeIdle.scale_expansions);

    // A foreign UI thread deliberately does not pump messages. Discovery must
    // reject its HWND before any synchronous window/control message is sent.
    HANDLE foreignReady=CreateEventW(nullptr,TRUE,FALSE,nullptr),foreignRelease=CreateEventW(nullptr,TRUE,FALSE,nullptr);
    HWND foreignPage{};
    std::thread foreign([&]{foreignPage=ScalePage();SetEvent(foreignReady);WaitForSingleObject(foreignRelease,5000);CheckRange(foreignPage,1,1000);DestroyWindow(foreignPage);});
    assert(WaitForSingleObject(foreignReady,5000)==WAIT_OBJECT_0);
    auto begin=GetTickCount64();DiscoverScaleControls(foreignPage,0);assert(GetTickCount64()-begin<100);
    SetEvent(foreignRelease);foreign.join();CloseHandle(foreignReady);CloseHandle(foreignRelease);
    assert(Stats().scale_expansions==2);

    // Concurrent bootstrap callers cannot both own initialization. This seam
    // tests only the state gate and never calls the actual executable patch.
    Bootstrap.store(Idle);std::atomic<int> owners{};std::thread a([&]{if(OwnBootstrap())++owners;});std::thread b([&]{if(OwnBootstrap())++owners;});a.join();b.join();assert(owners==1);Bootstrap.store(Ready);

    // A failed UI callback may still be about to signal its completion event.
    // A retry cannot reset that event until the old completion has signalled.
    HANDLE pendingCompletion=CreateEventW(nullptr,TRUE,FALSE,nullptr);assert(pendingCompletion);
    ReadyEvent.store(pendingCompletion);Bootstrap.store(Failed);assert(!OwnBootstrap());
    SetEvent(pendingCompletion);assert(OwnBootstrap());assert(Bootstrap.load()==Starting);
    Bootstrap.store(Ready);ReadyEvent.store(nullptr);CloseHandle(pendingCompletion);

    // Actor dialog: one Body... and one Clothing... button beside Cancel (Cancel's size, OK-Cancel gap). A click forwards the
    // Editor ID, CK's active plugin and the Traits page sex. Dialogs without the actor-only controls get none.
    SetWindowTextW(mainWindow,L"Creation Kit - [Body Test.esp]");
    HWND actor=Dialog(L"Actor: CKWTBodyActor");
    SetWindowTextW(Control(actor,L"Edit",5500),L"CKWTBodyActor");Control(actor,WC_TABCONTROLW,1777);Control(actor,L"Button",1224);Control(actor,L"Button",5253);
    MoveWindow(Control(actor,L"Button",IDOK),10,200,60,22,FALSE);MoveWindow(Control(actor,L"Button",IDCANCEL),76,200,60,22,FALSE);
    HWND female=Control(actor,L"Button",1086);SetWindowTextW(female,L"Female");SetWindowLongPtrW(female,GWL_STYLE,WS_CHILD|BS_AUTOCHECKBOX);SendMessageW(female,BM_SETCHECK,BST_CHECKED,0);
    HWND notActor=Dialog(L"Actor: no actor flags");Control(notActor,L"Edit",5500);Control(notActor,WC_TABCONTROLW,1777);Control(notActor,L"Button",IDOK);Control(notActor,L"Button",IDCANCEL);
    Pump(60);
    HWND bodyButton=GetDlgItem(actor,CKWTBody::ButtonId);assert(bodyButton&&!GetDlgItem(notActor,CKWTBody::ButtonId));
    RECT placed{};GetWindowRect(bodyButton,&placed);MapWindowPoints(nullptr,actor,reinterpret_cast<POINT*>(&placed),2);
    assert(placed.left==142&&placed.top==200&&placed.right-placed.left==72&&placed.bottom-placed.top==22);
    HWND clothingButton=GetDlgItem(actor,CKWTBody::ClothingButtonId);assert(clothingButton&&!GetDlgItem(notActor,CKWTBody::ClothingButtonId));
    GetWindowRect(clothingButton,&placed);MapWindowPoints(nullptr,actor,reinterpret_cast<POINT*>(&placed),2);
    assert(placed.left==220&&placed.top==200&&placed.right-placed.left==90&&placed.bottom-placed.top==22);
    InspectDialog(actor,ActivateReason|InitialReason);assert(!CKWTBody::Observe(actor,Module,Main,nullptr));
    int bodyButtons=0;for(HWND child=GetWindow(actor,GW_CHILD);child;child=GetWindow(child,GW_HWNDNEXT))bodyButtons+=GetDlgCtrlID(child)==CKWTBody::ButtonId||GetDlgCtrlID(child)==CKWTBody::ClothingButtonId;assert(bodyButtons==2);
    CKWTBody::Current().launch=[](HWND,const std::wstring& arguments){BodyArguments=arguments;};
    SendMessageW(actor,WM_COMMAND,MAKEWPARAM(CKWTBody::ButtonId,BN_CLICKED),reinterpret_cast<LPARAM>(bodyButton));
    assert(BodyArguments==L"--npc \"CKWTBodyActor\" --plugin \"Body Test.esp\" --gender Female");
    SendMessageW(actor,WM_COMMAND,MAKEWPARAM(CKWTBody::ClothingButtonId,BN_CLICKED),reinterpret_cast<LPARAM>(clothingButton));
    assert(BodyArguments==L"--npc \"CKWTBodyActor\" --plugin \"Body Test.esp\" --gender Female --tab clothing");
    SendMessageW(female,BM_SETCHECK,BST_UNCHECKED,0);SetWindowTextW(GetDlgItem(actor,5500),L"");BodyArguments.clear();
    assert(CKWTBody::Arguments(actor,Main)==L"");SetWindowTextW(GetDlgItem(actor,5500),L"Other");
    assert(CKWTBody::Arguments(actor,Main)==L"--npc \"Other\" --plugin \"Body Test.esp\" --gender Male");
    DestroyWindow(actor);DestroyWindow(notActor);

    UnhookWindowsHookEx(DialogHook);DialogHook=nullptr;
    DestroyWindow(world);DestroyWindow(wrongClass);DestroyWindow(customMinimum);DestroyWindow(page);DestroyWindow(mainWindow);DestroyWindow(Dispatcher);
    printf("PASS: event-driven dialog hooks, spinner maximum, preserved minima, idle scans=0, wrong-class rejection, foreign-thread rejection, bootstrap ownership and retry event lifetime, Actor dialog Body/Clothing buttons\n");
    printf("stats: initial=%llu deferred=%llu dialog_scans=%llu scale_expansions=%llu world_hooks=%llu\n",afterIdle.initial_scans,afterIdle.deferred_events,afterIdle.dialog_scans,afterIdle.scale_expansions,afterIdle.world_hooks);
}
