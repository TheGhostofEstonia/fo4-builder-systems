// Hidden own-process integration: no CK, clipboard, input injection or OpenFor.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "quest_workbench.h"
#include <cstdio>
#include <cstdlib>

namespace UI=CKWTQuestUI;
using CKWTQuest::Card;
using CKWTQuest::CardKind;
using CKWTQuest::NativeDialogKind;
namespace {
int checks{};
void Check(bool ok,int line){++checks;if(!ok){std::fprintf(stderr,"FAIL at line %d\n",line);std::exit(1);}}
#define CHECK(...) Check((__VA_ARGS__),__LINE__)
constexpr const wchar_t* TokenProperty=L"CKWT.WorkbenchTest.NativeOriginal";
std::uintptr_t ReadToken(HWND root){return reinterpret_cast<std::uintptr_t>(GetPropW(root,TokenProperty));}
constexpr const wchar_t* QuestProperty=L"CKWT.WorkbenchTest.NativeQuestFormID";
bool CheckStageQuest(HWND root,HWND target){
    const HANDLE quest=GetPropW(root,QuestProperty);return quest && quest==GetPropW(target,QuestProperty);
}

HWND Child(HWND parent,const wchar_t* type,int id,const wchar_t* text=L"",DWORD extra=0){
    HWND h=CreateWindowExW(0,type,text,WS_CHILD|WS_VISIBLE|extra,0,0,200,120,parent,
        reinterpret_cast<HMENU>(static_cast<INT_PTR>(id)),GetModuleHandleW(nullptr),nullptr);
    CHECK(h!=nullptr);return h;
}
HWND Dialog(HWND parent){
    HWND h=CreateWindowExW(0,L"#32770",L"Owned hidden workbench fixture",WS_POPUP,
        0,0,1800,1100,parent,nullptr,GetModuleHandleW(nullptr),nullptr);
    CHECK(h!=nullptr);
    if(parent && GetPropW(parent,QuestProperty))CHECK(SetPropW(h,QuestProperty,GetPropW(parent,QuestProperty)));
    return h;
}
void Button(HWND parent,int id,const wchar_t* text,DWORD kind=BS_PUSHBUTTON){Child(parent,L"Button",id,text,kind);}
void Observe(HWND h,HWND main){UI::Observe(h,GetModuleHandleW(nullptr),main,GetCurrentThreadId(),nullptr,&ReadToken,&CheckStageQuest);}
void Tab(HWND tab,int index,const wchar_t* text){
    TCITEMW item{};item.mask=TCIF_TEXT;item.pszText=const_cast<wchar_t*>(text);
    CHECK(TabCtrl_InsertItem(tab,index,&item)==index);
}
void Row(HWND list,const wchar_t* text){
    LVCOLUMNW column{};column.mask=LVCF_TEXT|LVCF_WIDTH;column.cx=100;column.pszText=const_cast<wchar_t*>(L"Index");
    CHECK(ListView_InsertColumn(list,0,&column)==0);
    LVITEMW item{};item.mask=LVIF_TEXT;item.pszText=const_cast<wchar_t*>(text);
    CHECK(ListView_InsertItem(list,&item)==0);
    ListView_SetItemState(list,0,LVIS_SELECTED|LVIS_FOCUSED,LVIS_SELECTED|LVIS_FOCUSED);
}
void ClearTabControls(HWND root){
    std::vector<HWND> old;
    for(HWND h=GetWindow(root,GW_CHILD);h;h=GetWindow(h,GW_HWNDNEXT))
        if(GetDlgCtrlID(h)!=1777 && GetDlgCtrlID(h)!=UI::OpenButton)old.push_back(h);
    for(HWND h:old)if(IsWindow(h))CHECK(DestroyWindow(h));
}
void PlaceNative(HWND root,int id,int x,int y,int width,int height){
    // These #32770 fixtures have no DIALOGTEMPLATE, so use system dialog units.
    const LONG base=GetDialogBaseUnits();CHECK(LOWORD(base)>0 && HIWORD(base)>0);
    RECT rect{MulDiv(x,LOWORD(base),4),MulDiv(y,HIWORD(base),8),
              MulDiv(x+width,LOWORD(base),4),MulDiv(y+height,HIWORD(base),8)};
    // Actual CK clones have a root-relative offset, not the template origin.
    CHECK(MoveWindow(GetDlgItem(root,id),rect.left+13,rect.top+27,
                     rect.right-rect.left,rect.bottom-rect.top,FALSE));
}
RECT WindowRect(HWND h){RECT rect{};CHECK(GetWindowRect(h,&rect));return rect;}
void CheckOpenPlacement(HWND root){
    const HWND button=GetDlgItem(root,UI::OpenButton);CHECK(button!=nullptr);
    CHECK((GetWindowLongPtrW(button,GWL_STYLE)&WS_VISIBLE)!=0);
    const RECT placed=WindowRect(button),anchor=WindowRect(GetDlgItem(root,5631)),count=WindowRect(GetDlgItem(root,2161));
    CHECK(placed.left==anchor.left && placed.right-placed.left==anchor.right-anchor.left);
    CHECK(placed.bottom-placed.top==anchor.bottom-anchor.top && placed.top>count.bottom);
    for(int id:{5500,2198,1593,2162,5631,2161,2159}){
        RECT overlap{},native=WindowRect(GetDlgItem(root,id));CHECK(!IntersectRect(&overlap,&placed,&native));
    }
    CHECK(!IsWindowVisible(root));
}
void CloneTab(HWND root,int index,const std::wstring& quest){
    ClearTabControls(root);
    if(index==0){
        Child(root,L"Edit",5500,quest.c_str());Button(root,2198,L"Recompile All Papyrus Scripts");
        Button(root,1593,L"Export Quest Dialogue");Button(root,2162,L"Start Game Enabled",BS_AUTOCHECKBOX);
        Button(root,5631,L"Export Dialogue for Specific Voices");Child(root,L"Edit",2161,L"0",ES_READONLY);
        Child(root,L"Static",2159,L"Quest Dialogue Conditions");
        PlaceNative(root,5500,56,5,163,12);PlaceNative(root,2198,440,28,112,13);
        PlaceNative(root,1593,440,67,90,13);PlaceNative(root,2162,56,81,79,10);
        PlaceNative(root,5631,440,47,131,13);PlaceNative(root,2161,537,103,26,12);
        PlaceNative(root,2159,8,132,88,10);
    } else if(index==1){
        HWND list=Child(root,WC_LISTVIEWW,2172,L"",LVS_REPORT);Child(root,WC_LISTVIEWW,2173,L"",LVS_REPORT);
        Child(root,L"Static",5467,L"Fragment Dialog Placeholder");Button(root,2163,L"Complete Quest",BS_AUTOCHECKBOX);
        Child(root,L"Edit",5463,L"ExistingCode()",ES_MULTILINE);Button(root,5465,L"Compile");Button(root,5443,L"Properties");
        Row(list,L"20");
    } else if(index==2){
        HWND list=Child(root,WC_LISTVIEWW,2263,L"",LVS_REPORT);Child(root,WC_LISTVIEWW,2262,L"",LVS_REPORT);
        Child(root,L"Edit",2463,L"7");Child(root,L"Edit",2592,L"Objective text");Button(root,4005,L"ORed With Previous",BS_AUTOCHECKBOX);
        Row(list,L"7");
    }
}
struct NativeEvents{UINT destroyOn{};bool veto{};int changing{},changed{};std::wstring quest=L"1Quest_Test";};
LRESULT CALLBACK NativeCallback(HWND h,UINT message,WPARAM w,LPARAM l,UINT_PTR,DWORD_PTR value){
    auto& event=*reinterpret_cast<NativeEvents*>(value);
    if(message==WM_NOTIFY && l){
        auto* notice=reinterpret_cast<NMHDR*>(l);
        if(notice->idFrom==1777){
            if(notice->code==TCN_SELCHANGING)++event.changing;
            if(notice->code==TCN_SELCHANGE)++event.changed;
            if(notice->code==event.destroyOn){DestroyWindow(h);return 0;}
            if(event.veto && notice->code==TCN_SELCHANGING)return TRUE;
            if(notice->code==TCN_SELCHANGE)CloneTab(h,TabCtrl_GetCurSel(notice->hwndFrom),event.quest);
        }
    }
    return DefSubclassProc(h,message,w,l);
}
struct Fixture {
    HWND main{},root{},tab{},tray{};
    NativeEvents events;
    Fixture(){
        CHECK(UI::Workbenches.empty());CHECK(UI::NativePages.empty());CHECK(UI::Fields.empty());
        main=CreateWindowExW(0,L"STATIC",L"Owned hidden test main",WS_OVERLAPPED,0,0,600,450,
                             nullptr,nullptr,GetModuleHandleW(nullptr),nullptr);CHECK(main!=nullptr);
        root=Dialog(main);tab=Child(root,WC_TABCONTROLW,1777);
        CHECK(SetPropW(root,TokenProperty,reinterpret_cast<HANDLE>(std::uintptr_t{0x12345678})));
        CHECK(SetPropW(root,QuestProperty,reinterpret_cast<HANDLE>(std::uintptr_t{0x01000800})));
        Tab(tab,0,L"Quest Data");Tab(tab,1,L"Quest Stages");Tab(tab,2,L"Quest Objectives");Tab(tab,3,L"Quest Aliases");
        TabCtrl_SetCurSel(tab,0);CloneTab(root,0,events.quest);
        // This simulates the underlying native handler; the production root
        // subclass installed next must observe both sides of its callbacks.
        CHECK(SetWindowSubclass(root,NativeCallback,0x71756573,reinterpret_cast<DWORD_PTR>(&events)));
        Observe(root,main);
        CHECK(UI::Workbenches.size()==1 && UI::NativePages.size()==1);
        CHECK(UI::Workbenches.contains(root) && GetDlgItem(root,UI::OpenButton));
        CheckOpenPlacement(root);
        CHECK(UI::QuestShell(root)==std::pair<HWND,HWND>{root,tab});
        auto& b=*UI::Workbenches.at(root);
        CHECK(b.owner.questRoot==root && b.tab==tab && b.owner.recordToken==ReadToken(root) && b.owner.checkStageQuest==&CheckStageQuest);
        const auto generation=b.generation;Observe(root,main);CHECK(UI::Workbenches.size()==1 && b.generation==generation);
        WNDCLASSEXW cls{sizeof(cls)};cls.hInstance=GetModuleHandleW(nullptr);cls.lpfnWndProc=UI::WindowProc;cls.lpszClassName=UI::WindowClass;
        CHECK(RegisterClassExW(&cls) || GetLastError()==ERROR_CLASS_ALREADY_EXISTS);
        tray=CreateWindowExW(WS_EX_CONTROLPARENT,UI::WindowClass,L"Hidden integration tray",WS_OVERLAPPEDWINDOW,
            0,0,790,590,root,nullptr,cls.hInstance,&b);
        CHECK(tray && b.window==tray);
        CHECK(!IsWindowVisible(main) && !IsWindowVisible(root) && !IsWindowVisible(tray));
        CHECK(GetDlgItem(tray,UI::Cards) && GetDlgItem(tray,UI::PinStage) && GetDlgItem(tray,UI::PinObjective));
        CHECK(GetDlgItem(tray,UI::Insert) && GetDlgItem(tray,UI::Action) && GetDlgItem(tray,UI::Pages));
        CHECK(SendDlgItemMessageW(tray,UI::Pages,CB_GETCOUNT,0,0)==4);
        CHECK(SendDlgItemMessageW(tray,UI::Action,CB_GETCOUNT,0,0)==3);
        CHECK(b.questId==events.quest);
    }
    ~Fixture(){
        if(IsWindow(root))DestroyWindow(root);
        CHECK(!IsWindow(tray));CHECK(UI::Workbenches.empty());CHECK(UI::NativePages.empty());CHECK(UI::Fields.empty());
        if(IsWindow(main))DestroyWindow(main);
    }
    UI::Workbench& Bench(){return *UI::Workbenches.at(root);}
};
void Endpoint(HWND target,int combo,int first){
    HWND field=Child(target,WC_COMBOBOXW,combo,L"",CBS_DROPDOWNLIST);
    Button(target,first,L"Do nothing",BS_AUTORADIOBUTTON|WS_GROUP);
    Button(target,first+1,L"Set parent quest stage:",BS_AUTORADIOBUTTON);Button(target,first+2,L"Run fragment:",BS_AUTORADIOBUTTON);
    CheckRadioButton(target,first,first+2,first);EnableWindow(field,FALSE);
}
void DiscoveryAndClonedTabs(){
    Fixture fixture;auto& b=fixture.Bench();const auto generation=b.generation;
    UI::Pin(b,CardKind::Stage); // No persistent Stages page: navigate and let the native handler clone it.
    CHECK(!GetDlgItem(fixture.root,5500) && !GetDlgItem(fixture.root,UI::OpenButton));
    CHECK(UI::NativePages.at(fixture.root).kind==NativeDialogKind::Stages);
    CHECK(b.owner.recordToken==ReadToken(fixture.root) && b.generation==generation);
    CHECK(CKWTQuest::OwnerQuestId(b.owner)==L"1Quest_Test");
    CHECK(b.cards.size()==1 && b.cards[0]==Card{CardKind::Stage,L"1Quest_Test",20,{},{}});
    std::wstring importError;
    const auto imported=UI::ReadPageCards(b,importError);
    CHECK(imported && imported->size()==1 && imported->front()==b.cards.front());
    CHECK(ListView_GetNextItem(GetDlgItem(fixture.root,2172),-1,LVNI_SELECTED)==0);
    CHECK(UI::GraphOwner(fixture.root,generation,L"1Quest_Test")==&b);
    CHECK(!UI::GraphOwner(fixture.root,generation+1,L"1Quest_Test"));
    CHECK(!UI::GraphOwner(fixture.root,generation,L"DifferentQuest"));
    wchar_t malformed[]=L"not a stage";
    ListView_SetItemText(GetDlgItem(fixture.root,2172),0,0,malformed);
    CHECK(!UI::ReadPageCards(b,importError));
    wchar_t restored[]=L"20";
    ListView_SetItemText(GetDlgItem(fixture.root,2172),0,0,restored);
    CHECK(ListView_GetItemCount(GetDlgItem(fixture.tray,UI::Cards))==1 && UI::Selected(b)==std::optional<Card>(b.cards[0]));
    UI::Pin(b,CardKind::Stage);CHECK(b.cards.size()==1);
    const Card reference{CardKind::Reference,{},0,L"Native cell",L"Native placed reference"};
    UI::AddCard(b,reference);CHECK(b.cards.size()==2);
    HWND code=GetDlgItem(fixture.root,5463);CHECK(UI::Fields.at(code).kind==UI::Field::Kind::Fragment && UI::Fields.at(code).dialog==fixture.root);
    DWORD_PTR subclass{};CHECK(GetWindowSubclass(code,UI::FieldProc,UI::FieldSubclass,&subclass));
    UI::LastField=code;
    CHECK(UI::NavigateTo(b,L"Quest Objectives"));
    CHECK(!UI::Fields.contains(code) && !UI::LastField && !GetDlgItem(fixture.root,2172));
    CHECK(UI::NativePages.at(fixture.root).kind==NativeDialogKind::Objectives);
    UI::Pin(b,CardKind::Objective);CHECK(b.cards.size()==3 && b.cards.back()==Card{CardKind::Objective,L"1Quest_Test",7,{},{}});
    CHECK(UI::NavigateTo(b,L"Quest Data"));CHECK(GetDlgItem(fixture.root,5500) && GetDlgItem(fixture.root,UI::OpenButton));
    CHECK(!UI::ReadPageCards(b,importError));
    CheckOpenPlacement(fixture.root);
    CHECK(b.cards.size()==3 && b.generation==generation);
    CHECK(UI::NavigateTo(b,L"Quest Stages"));

    HWND endpoint=Dialog(fixture.root);Endpoint(endpoint,5890,5891);Endpoint(endpoint,5894,5895);Observe(endpoint,fixture.main);
    CHECK(UI::Fields.at(GetDlgItem(endpoint,5890)).kind==UI::Field::Kind::Begin);
    CHECK(UI::Fields.at(GetDlgItem(endpoint,5894)).kind==UI::Field::Kind::End);
    CHECK(!IsWindowEnabled(GetDlgItem(endpoint,5890)) && UI::OwnerOf(GetDlgItem(endpoint,5890))==&b);
    HWND picker=Dialog(fixture.root);Child(picker,WC_COMBOBOXW,2063,L"",CBS_DROPDOWNLIST);
    Child(picker,WC_COMBOBOXW,1983,L"",CBS_DROPDOWNLIST);Child(picker,L"Edit",5845);
    Button(picker,1982,L"Select Reference in Render Window",BS_AUTOCHECKBOX);Button(picker,2156,L"View Reference");Observe(picker,fixture.main);
    CHECK(UI::Fields.at(GetDlgItem(picker,1983)).kind==UI::Field::Kind::Reference);
    const HWND oldField=GetDlgItem(endpoint,5890);UI::LastField=oldField;DestroyWindow(endpoint);
    CHECK(!UI::Fields.contains(oldField) && !UI::LastField);

    CHECK(SetPropW(fixture.root,TokenProperty,reinterpret_cast<HANDLE>(std::uintptr_t{0x22334455})));
    Observe(fixture.root,fixture.main);
    CHECK(b.generation!=generation && b.questId.empty() && b.owner.questEditorId.empty());
    CHECK(b.cards.size()==1 && b.cards.front()==reference && !CKWTQuest::OwnerQuestId(b.owner));
    UI::Pin(b,CardKind::Stage);CHECK(b.cards.size()==1);
    fixture.events.quest=L"2Quest_Replacement";
    // Native operator navigation remains possible when card identity is unknown.
    NMHDR notice{fixture.tab,1777,TCN_SELCHANGING};SendMessageW(fixture.root,WM_NOTIFY,1777,reinterpret_cast<LPARAM>(&notice));
    TabCtrl_SetCurSel(fixture.tab,0);notice.code=TCN_SELCHANGE;SendMessageW(fixture.root,WM_NOTIFY,1777,reinterpret_cast<LPARAM>(&notice));
    CHECK(b.questId==fixture.events.quest && b.owner.questEditorId==fixture.events.quest && b.cards.size()==1);
    UI::Pin(b,CardKind::Stage);CHECK(b.cards.size()==2 && b.cards.back().questEditorId==fixture.events.quest);
    CHECK(!IsWindowVisible(fixture.tray));
}
void NavigationDestruction(bool pin,UINT destroyOn,bool veto=false){
    Fixture fixture;fixture.events.destroyOn=destroyOn;fixture.events.veto=veto;
    if(pin)UI::Pin(fixture.Bench(),CardKind::Stage);
    else CHECK(!UI::NavigateTo(fixture.Bench(),L"Quest Stages"));
    CHECK(fixture.events.changing==1);
    if(veto){
        CHECK(IsWindow(fixture.root) && UI::Workbenches.size()==1 && fixture.Bench().cards.empty());
        CHECK(TabCtrl_GetCurSel(fixture.tab)==0 && fixture.events.changed==0);
    }else{
        CHECK(!IsWindow(fixture.root) && !IsWindow(fixture.tray));
        CHECK(UI::Workbenches.empty() && UI::NativePages.empty() && UI::Fields.empty());
        CHECK(fixture.events.changed==(destroyOn==TCN_SELCHANGE?1:0));
    }
}
void SnapshotScopeAndLifetime(){
    Fixture fixture;auto& b=fixture.Bench();std::wstring error;
    CHECK(!UI::ReadNativeSnapshot(b,error) && !error.empty()); // Quest Data is not a captured table.
    CHECK(UI::NavigateTo(b,L"Quest Stages"));
    const HWND list=GetDlgItem(fixture.root,2172);
    const auto selected=ListView_GetNextItem(list,-1,LVNI_SELECTED);
    auto snapshot=UI::ReadNativeSnapshot(b,error);
    CHECK(snapshot && snapshot->complete && snapshot->kind==CardKind::Stage);
    CHECK(snapshot->questEditorId==b.questId && snapshot->cards==std::vector<Card>{Card{CardKind::Stage,b.questId,20,{},{}}});
    CHECK(ListView_GetNextItem(list,-1,LVNI_SELECTED)==selected);
    std::wstring overlong=L"20"+std::wstring(70,L' ')+L"invalid";
    ListView_SetItemText(list,0,0,overlong.data());
    CHECK(!UI::ReadNativeSnapshot(b,error)); // Refuse a truncated native row label.
    wchar_t restored[]=L"20";ListView_SetItemText(list,0,0,restored);
    CHECK(ListView_DeleteAllItems(list));
    snapshot=UI::ReadNativeSnapshot(b,error);
    CHECK(snapshot && snapshot->complete && snapshot->kind==CardKind::Stage && snapshot->cards.empty());
    CHECK(UI::NavigateTo(b,L"Quest Objectives"));
    snapshot=UI::ReadNativeSnapshot(b,error);
    CHECK(snapshot && snapshot->kind==CardKind::Objective && snapshot->cards.size()==1 && snapshot->cards[0].index==7);
    CHECK(UI::NavigateTo(b,L"Quest Data"));
    const auto originalQuest=b.questId;const auto originalGeneration=b.generation;
    SetDlgItemTextW(fixture.root,5500,L"ChangedQuest");
    CHECK(!UI::GraphOwner(fixture.root,originalGeneration,originalQuest));
    CHECK(!UI::ReadNativeSnapshot(b,error));
    SetDlgItemTextW(fixture.root,5500,originalQuest.c_str());
    CHECK(UI::NavigateTo(b,L"Quest Stages"));
    const auto root=fixture.root;const auto generation=b.generation;const auto quest=b.questId;
    auto guarded=[root,generation,quest](std::wstring& message) -> std::optional<CKWTQuestReconcile::Snapshot> {
        auto* current=UI::GraphOwner(root,generation,quest);
        if(!current){message=L"Closed or changed quest";return std::nullopt;}
        return UI::ReadNativeSnapshot(*current,message);
    };
    CHECK(guarded(error).has_value());
    const auto originalToken=ReadToken(root);
    CHECK(SetPropW(root,TokenProperty,reinterpret_cast<HANDLE>(std::uintptr_t{0x76543210})));
    CHECK(!guarded(error));
    CHECK(!UI::ReadNativeSnapshot(b,error));
    CHECK(SetPropW(root,TokenProperty,reinterpret_cast<HANDLE>(originalToken)));
    CHECK(guarded(error).has_value());
    CHECK(DestroyWindow(root));
    CHECK(!guarded(error) && !error.empty()); // A retained callback owns no Workbench pointer.
}
enum class SnapshotMutation { Close, Page, Token, Grow, EarlierRow };
struct MutatingSnapshot { HWND root{};SnapshotMutation kind{};unsigned reads{};bool done{}; };
LRESULT CALLBACK SnapshotCallback(HWND h,UINT message,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR value){
    auto* event=reinterpret_cast<MutatingSnapshot*>(value);
    const auto result=DefSubclassProc(h,message,w,l);
    if(message==WM_NCDESTROY){RemoveWindowSubclass(h,SnapshotCallback,id);return result;}
    if(message!=LVM_GETITEMTEXTW || event->done)return result;
    ++event->reads;
    if(event->kind==SnapshotMutation::EarlierRow && event->reads<2)return result;
    event->done=true;
    switch(event->kind){
    case SnapshotMutation::Close:DestroyWindow(event->root);break;
    case SnapshotMutation::Page:{auto found=UI::Workbenches.find(event->root);CHECK(found!=UI::Workbenches.end());CHECK(UI::NavigateTo(*found->second,L"Quest Objectives"));break;}
    case SnapshotMutation::Token:CHECK(SetPropW(event->root,TokenProperty,reinterpret_cast<HANDLE>(std::uintptr_t{0x87654321})));break;
    case SnapshotMutation::Grow:{LVITEMW item{};item.mask=LVIF_TEXT;item.iItem=ListView_GetItemCount(h);wchar_t text[]=L"30";item.pszText=text;CHECK(ListView_InsertItem(h,&item)>=0);break;}
    case SnapshotMutation::EarlierRow:{wchar_t changed[]=L"99";ListView_SetItemText(h,0,0,changed);break;}
    }
    return result;
}
void SnapshotReentrantMutation(SnapshotMutation kind){
    Fixture fixture;CHECK(UI::NavigateTo(fixture.Bench(),L"Quest Stages"));
    HWND list=GetDlgItem(fixture.root,2172);
    if(kind==SnapshotMutation::EarlierRow){LVITEMW item{};item.mask=LVIF_TEXT;item.iItem=1;wchar_t text[]=L"25";item.pszText=text;CHECK(ListView_InsertItem(list,&item)==1);}
    MutatingSnapshot event{fixture.root,kind};
    CHECK(SetWindowSubclass(list,SnapshotCallback,0x5245434f,reinterpret_cast<DWORD_PTR>(&event)));
    std::wstring error;
    CHECK(!UI::ReadNativeSnapshot(fixture.Bench(),error) && !error.empty());
    CHECK(event.done);
    if(IsWindow(list))CHECK(RemoveWindowSubclass(list,SnapshotCallback,0x5245434f));
    if(kind==SnapshotMutation::Close)CHECK(UI::Workbenches.empty() && !IsWindow(fixture.root));
    if(kind==SnapshotMutation::Page)CHECK(CKWTQuest::DetectNativeDialog(fixture.root)==NativeDialogKind::Objectives);
}
}
int main(){
    INITCOMMONCONTROLSEX common{sizeof(common),ICC_LISTVIEW_CLASSES|ICC_TAB_CLASSES};CHECK(InitCommonControlsEx(&common));
    DiscoveryAndClonedTabs();
    NavigationDestruction(false,TCN_SELCHANGING);NavigationDestruction(true,TCN_SELCHANGING);
    NavigationDestruction(false,TCN_SELCHANGE);NavigationDestruction(true,TCN_SELCHANGE);
    NavigationDestruction(false,0,true);NavigationDestruction(true,0,true);
    SnapshotScopeAndLifetime();
    for(auto kind:{SnapshotMutation::Close,SnapshotMutation::Page,SnapshotMutation::Token,SnapshotMutation::Grow,SnapshotMutation::EarlierRow})SnapshotReentrantMutation(kind);
    std::printf("PASS: %d checks; hidden native quest workbench, scope/lifetime guards, complete page snapshots and reentrant mutation rejection.\n",checks);
    std::puts("No CK/game launch, visible top-level window, clipboard access, input injection, or native record commit.");
}
