#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "quest_bindings.h"
#include <commctrl.h>
#include <cstdio>
#include <cstdlib>
#include <thread>

using namespace CKWTQuest;
namespace {
int checks=0;
void Check(bool result,int line){++checks;if(!result){std::fprintf(stderr,"FAIL at line %d\n",line);std::exit(1);}}
#define CHECK(...) Check((__VA_ARGS__),__LINE__)
constexpr const wchar_t* QuestProperty=L"CKWT.BindingTest.NativeQuestFormID";
bool CheckStageQuest(HWND root,HWND target){
    const HANDLE quest=GetPropW(root,QuestProperty);return quest && quest==GetPropW(target,QuestProperty);
}
HWND Child(HWND parent,const wchar_t* type,int id,const wchar_t* text=L"",DWORD style=0){
    HWND h=CreateWindowExW(0,type,text,WS_CHILD|style,0,0,200,100,parent,reinterpret_cast<HMENU>(static_cast<INT_PTR>(id)),GetModuleHandleW(nullptr),nullptr);
    CHECK(h!=nullptr);return h;
}
HWND Dialog(HWND owner,bool child=false){
    HWND h=CreateWindowExW(0,L"#32770",L"Owned synthetic quest test",child?WS_CHILD:WS_POPUP,0,0,400,300,owner,nullptr,GetModuleHandleW(nullptr),nullptr);
    CHECK(h!=nullptr);
    if(owner && GetPropW(owner,QuestProperty))CHECK(SetPropW(h,QuestProperty,GetPropW(owner,QuestProperty)));
    return h;
}
HWND Button(HWND parent,int id,const wchar_t* text,DWORD style=BS_PUSHBUTTON){return Child(parent,L"Button",id,text,style);}
HWND Combo(HWND parent,int id){return Child(parent,L"ComboBox",id,L"",CBS_DROPDOWNLIST);}
int Add(HWND combo,const wchar_t* text,LPARAM data){
    const int index=static_cast<int>(SendMessageW(combo,CB_ADDSTRING,0,reinterpret_cast<LPARAM>(text)));
    CHECK(index>=0);CHECK(SendMessageW(combo,CB_SETITEMDATA,index,data)!=CB_ERR);return index;
}
constexpr const wchar_t* TokenProperty=L"CKWT.BindingTest.NativeOriginal";
std::uintptr_t ReadToken(HWND root){return reinterpret_cast<std::uintptr_t>(GetPropW(root,TokenProperty));}
Owner MakeOwner(){
    Owner owner{Dialog(nullptr),GetCurrentThreadId(),L"1Quest_Main",0x12345678,&ReadToken,&CheckStageQuest};
    CHECK(SetPropW(owner.questRoot,TokenProperty,reinterpret_cast<HANDLE>(owner.recordToken)));
    CHECK(SetPropW(owner.questRoot,QuestProperty,reinterpret_cast<HANDLE>(std::uintptr_t{0x01000800})));
    Child(owner.questRoot,L"Edit",5500,L"1Quest_Main");
    Button(owner.questRoot,2198,L"Recompile All Papyrus Scripts");Button(owner.questRoot,1593,L"Export Quest Dialogue");
    Button(owner.questRoot,2162,L"Start Game Enabled",BS_AUTOCHECKBOX);return owner;
}
void RemoveControls(HWND root,std::initializer_list<int> ids){
    for(int id:ids)if(HWND h=GetDlgItem(root,id))CHECK(DestroyWindow(h));
}
struct Events{int radio{},combo{},cell{},reference{},other{};int mode{};HWND ownerId{},rootToDestroy{};bool missing{},duplicate{},nullReference{};LPARAM lastHandle{};};
void Refs(HWND target,bool second,Events& events){
    HWND combo=GetDlgItem(target,1983);SendMessageW(combo,CB_RESETCONTENT,0,0);
    if(second){Add(combo,L"B base",0x7700);if(!events.missing)Add(combo,L"Ref \u65e5\u672c",events.nullReference?0:0x12345678);if(events.duplicate)Add(combo,L"Ref \u65e5\u672c",0x4567);}
    else{Add(combo,L"Original ref",0x332211);Add(combo,L"Other ref",0x8899);}
    SendMessageW(combo,CB_SETCURSEL,0,0);
}
LRESULT CALLBACK NativeCallback(HWND h,UINT message,WPARAM w,LPARAM l,UINT_PTR,DWORD_PTR pointer){
    auto& events=*reinterpret_cast<Events*>(pointer);
    if(message==WM_COMMAND){
        const int id=LOWORD(w),notification=HIWORD(w);
        if(notification==BN_CLICKED && (id==5891||id==5892||id==5895||id==5896||id==5903||id==5904)){
            ++events.radio;
            const int first=id>=5903?5903:(id>=5895?5895:5891);
            CheckRadioButton(h,first,first+2,id);
            EnableWindow(GetDlgItem(h,first==5903?5906:first-1),id==first+1);
            if(events.mode==3 && id==first+1)SetWindowTextW(events.ownerId,L"DifferentQuest");
            if(events.mode==4 && id==first+1)DestroyWindow(events.rootToDestroy);
            if(events.mode==5 && id==first+1)SetPropW(events.rootToDestroy,TokenProperty,reinterpret_cast<HANDLE>(std::uintptr_t{0x87654321}));
            if(events.mode==6 && id==first+1)SetPropW(h,QuestProperty,reinterpret_cast<HANDLE>(std::uintptr_t{0x01000801}));
        } else if(notification==CBN_SELCHANGE && (id==5890||id==5894||id==5906)){
            ++events.combo;
            if(events.mode==7)SetPropW(h,QuestProperty,reinterpret_cast<HANDLE>(std::uintptr_t{0x01000801}));
            if(SendMessageW(reinterpret_cast<HWND>(l),CB_GETCURSEL,0,0)==1){
                if(events.mode==1)SendMessageW(reinterpret_cast<HWND>(l),CB_SETCURSEL,0,0);
                if(events.mode==2)DestroyWindow(h);
            }
        } else if(notification==CBN_SELCHANGE && id==2063){
            ++events.cell;Refs(h,SendMessageW(reinterpret_cast<HWND>(l),CB_GETCURSEL,0,0)==1,events);
        } else if(notification==CBN_SELCHANGE && id==1983){
            ++events.reference;
            const auto index=SendMessageW(reinterpret_cast<HWND>(l),CB_GETCURSEL,0,0);
            events.lastHandle=index<0?0:SendMessageW(reinterpret_cast<HWND>(l),CB_GETITEMDATA,index,0);
            if(events.lastHandle==0){SendDlgItemMessageW(h,2063,CB_SETCURSEL,static_cast<WPARAM>(-1),0);SendMessageW(reinterpret_cast<HWND>(l),CB_SETCURSEL,0,0);}
        } else if(id==5465||id==5443||id==IDOK)++events.other;
    }
    return DefSubclassProc(h,message,w,l);
}
void Attach(HWND h,Events& events){CHECK(SetWindowSubclass(h,NativeCallback,1,reinterpret_cast<DWORD_PTR>(&events)));}
void Endpoint(HWND h,int combo,int first){
    Combo(h,combo);Button(h,first,L"Do nothing",BS_AUTORADIOBUTTON|WS_GROUP);
    Button(h,first+1,L"Set parent quest stage:",BS_AUTORADIOBUTTON);
    Button(h,first+2,L"Run fragment:",BS_AUTORADIOBUTTON);
    CheckRadioButton(h,first,first+2,first);Add(GetDlgItem(h,combo),L"Zero",0);Add(GetDlgItem(h,combo),L"Twenty",20);
    SendMessageW(GetDlgItem(h,combo),CB_SETCURSEL,0,0);EnableWindow(GetDlgItem(h,combo),FALSE);
}
HWND Endpoints(const Owner& owner,Events& events){
    HWND h=Dialog(owner.questRoot);Endpoint(h,5890,5891);Endpoint(h,5894,5895);Attach(h,events);return h;
}
HWND Picker(const Owner& owner,Events& events){
    HWND h=Dialog(owner.questRoot);Combo(h,2063);Combo(h,1983);Child(h,L"Edit",5845);
    Button(h,1982,L"Select Reference in Render Window",BS_AUTOCHECKBOX);Button(h,2156,L"View Reference");
    Add(GetDlgItem(h,2063),L"Cell A",0x777);Add(GetDlgItem(h,2063),L"Cell B \u00f6",0x888);
    SendMessageW(GetDlgItem(h,2063),CB_SETCURSEL,0,0);Refs(h,false,events);Attach(h,events);return h;
}
HWND Stages(const Owner& owner){
    RemoveControls(owner.questRoot,{5500,2198,1593,2162});
    HWND h=owner.questRoot;Child(h,L"SysListView32",2172);Child(h,L"SysListView32",2173);
    Child(h,L"Static",5467,L"Fragment Dialog Placeholder");Button(h,2163,L"Complete Quest",BS_AUTOCHECKBOX);return h;
}
HWND FragmentDialog(HWND parent,Events& events){
    HWND h=Dialog(parent,true);Child(h,L"Edit",5463,L"ExistingCode()\r\nTail()",ES_MULTILINE|ES_AUTOVSCROLL);
    Button(h,5465,L"Compile");Button(h,5443,L"Properties");Attach(h,events);return h;
}
std::wstring Text(HWND h){auto result=BindingDetail::Text(h,1024*1024);CHECK(result.has_value());return *result;}
}

int main(){
    INITCOMMONCONTROLSEX common{sizeof(common),ICC_LISTVIEW_CLASSES|ICC_TAB_CLASSES};CHECK(InitCommonControlsEx(&common));
    const Owner owner=MakeOwner();CHECK(OwnerQuestId(owner)==L"1Quest_Main");
    CHECK(DetectNativeDialog(owner.questRoot)==NativeDialogKind::QuestData);
    const auto checkStyle=GetWindowLongPtrW(GetDlgItem(owner.questRoot,2162),GWL_STYLE);
    SetWindowLongPtrW(GetDlgItem(owner.questRoot,2162),GWL_STYLE,(checkStyle&~BS_TYPEMASK)|BS_PUSHBUTTON);
    CHECK(DetectNativeDialog(owner.questRoot)==NativeDialogKind::Other);
    SetWindowLongPtrW(GetDlgItem(owner.questRoot,2162),GWL_STYLE,checkStyle);
    auto noReader=owner;noReader.readToken=nullptr;CHECK(!OwnerQuestId(noReader));
    auto wrongToken=owner;wrongToken.recordToken++;CHECK(!OwnerQuestId(wrongToken));
    auto wrongId=owner;wrongId.questEditorId=L"OtherQuest";CHECK(!OwnerQuestId(wrongId));
    SetPropW(owner.questRoot,TokenProperty,nullptr);CHECK(!OwnerQuestId(owner));
    SetPropW(owner.questRoot,TokenProperty,reinterpret_cast<HANDLE>(owner.recordToken));
    HWND impostor=Dialog(owner.questRoot,true);Child(impostor,L"Edit",5500,L"1Quest_Main");
    CHECK(!OwnerQuestId({impostor,owner.uiThread,L"1Quest_Main",owner.recordToken,&ReadToken}));
    Events stageEvents;stageEvents.ownerId=GetDlgItem(owner.questRoot,5500);
    HWND endpoint=Endpoints(owner,stageEvents);
    CHECK(DetectNativeDialog(endpoint)==NativeDialogKind::StageEndpoints);
    Card stage{CardKind::Stage,L"1quest_main",20,{},{}};
    auto noScope=owner;noScope.checkStageQuest=nullptr;
    CHECK(!ApplyStage(noScope,endpoint,stage,StageSlot::Begin).ok && stageEvents.radio==0 && stageEvents.combo==0);
    CHECK(SetPropW(endpoint,QuestProperty,reinterpret_cast<HANDLE>(std::uintptr_t{0x01000801})));
    CHECK(!ApplyStage(owner,endpoint,stage,StageSlot::Begin).ok && stageEvents.radio==0 && stageEvents.combo==0);
    CHECK(SendDlgItemMessageW(endpoint,5890,CB_GETCURSEL,0,0)==0 && IsDlgButtonChecked(endpoint,5891)==BST_CHECKED);
    CHECK(SetPropW(endpoint,QuestProperty,GetPropW(owner.questRoot,QuestProperty)));
    CHECK(!IsWindowVisible(endpoint));
    CHECK(ApplyStage(owner,endpoint,stage,StageSlot::Begin).ok);
    CHECK(!IsWindowVisible(endpoint));
    CHECK(stageEvents.radio==1 && stageEvents.combo==1);
    CHECK(IsDlgButtonChecked(endpoint,5892)==BST_CHECKED && SendDlgItemMessageW(endpoint,5890,CB_GETCURSEL,0,0)==1);
    CHECK(SendDlgItemMessageW(endpoint,5890,CB_GETITEMDATA,0,0)==0 && SendDlgItemMessageW(endpoint,5890,CB_GETITEMDATA,1,0)==20);
    stage.index=0;CHECK(ApplyStage(owner,endpoint,stage,StageSlot::End).ok);
    CHECK(IsDlgButtonChecked(endpoint,5896)==BST_CHECKED);
    auto wrong=stage;wrong.questEditorId=L"OtherQuest";const int unchanged=stageEvents.radio;
    CHECK(!ApplyStage(owner,endpoint,wrong,StageSlot::Begin).ok);CHECK(stageEvents.radio==unchanged);
    wrong=stage;wrong.kind=CardKind::Objective;CHECK(!ApplyStage(owner,endpoint,wrong,StageSlot::Begin).ok);
    stage.index=65535;Add(GetDlgItem(endpoint,5890),L"None",65535);CHECK(!ApplyStage(owner,endpoint,stage,StageSlot::Begin).ok);
    stage.index=10;CHECK(!ApplyStage(owner,endpoint,stage,StageSlot::Begin).ok);
    stage.index=20;Add(GetDlgItem(endpoint,5890),L"Duplicate Twenty",20);CHECK(!ApplyStage(owner,endpoint,stage,StageSlot::Begin).ok);
    SendDlgItemMessageW(endpoint,5890,CB_DELETESTRING,3,0);
    CheckRadioButton(endpoint,5891,5893,5893);CHECK(!ApplyStage(owner,endpoint,stage,StageSlot::Begin).ok);
    CHECK(IsDlgButtonChecked(endpoint,5893)==BST_CHECKED);
    CheckRadioButton(endpoint,5891,5893,5891);EnableWindow(GetDlgItem(endpoint,5892),FALSE);
    CHECK(!ApplyStage(owner,endpoint,stage,StageSlot::Begin).ok);EnableWindow(GetDlgItem(endpoint,5892),TRUE);
    Events foreignEvents;HWND unrelated=Endpoints(MakeOwner(),foreignEvents);
    CHECK(!ApplyStage(owner,unrelated,stage,StageSlot::Begin).ok);CHECK(foreignEvents.radio==0);
    bool foreignAccepted=true;std::thread foreign([&]{foreignAccepted=ApplyStage(owner,endpoint,stage,StageSlot::Begin).ok;});foreign.join();CHECK(!foreignAccepted);
    HWND rejected=Endpoints(owner,stageEvents);stageEvents.mode=1;
    CHECK(!ApplyStage(owner,rejected,stage,StageSlot::Begin).ok);
    CHECK(!IsWindowVisible(rejected));
    CHECK(IsDlgButtonChecked(rejected,5891)==BST_CHECKED && SendDlgItemMessageW(rejected,5890,CB_GETCURSEL,0,0)==0);
    stageEvents.mode=2;HWND destroyed=Endpoints(owner,stageEvents);
    CHECK(!ApplyStage(owner,destroyed,stage,StageSlot::Begin).ok);CHECK(!IsWindow(destroyed));
    stageEvents.mode=3;HWND switched=Endpoints(owner,stageEvents);const int beforeSwitch=stageEvents.combo;
    CHECK(!ApplyStage(owner,switched,stage,StageSlot::Begin).ok);CHECK(stageEvents.combo==beforeSwitch);
    SetWindowTextW(stageEvents.ownerId,L"1Quest_Main");stageEvents.mode=0;
    stageEvents.mode=5;stageEvents.rootToDestroy=owner.questRoot;HWND rebound=Endpoints(owner,stageEvents);
    const int beforeRebind=stageEvents.combo;CHECK(!ApplyStage(owner,rebound,stage,StageSlot::Begin).ok);
    CHECK(stageEvents.combo==beforeRebind && !OwnerQuestId(owner));
    SetPropW(owner.questRoot,TokenProperty,reinterpret_cast<HANDLE>(owner.recordToken));stageEvents.mode=0;
    Events scopeEvents;scopeEvents.mode=6;HWND changedScope=Endpoints(owner,scopeEvents);
    CHECK(!ApplyStage(owner,changedScope,stage,StageSlot::Begin).ok);
    CHECK(scopeEvents.radio==1 && scopeEvents.combo==0 && SendDlgItemMessageW(changedScope,5890,CB_GETCURSEL,0,0)==0);
    Events lateScopeEvents;lateScopeEvents.mode=7;HWND lateScope=Endpoints(owner,lateScopeEvents);
    CHECK(!ApplyStage(owner,lateScope,stage,StageSlot::Begin).ok);
    CHECK(lateScopeEvents.radio==1 && lateScopeEvents.combo==1); // No rollback into a different native quest.
    HWND phase=Dialog(owner.questRoot);Endpoint(phase,5906,5903);
    Button(phase,5413,L"End when all actions are complete",BS_AUTORADIOBUTTON);Button(phase,5414,L"End on conditions",BS_AUTORADIOBUTTON);
    Button(phase,5416,L"End on action",BS_AUTORADIOBUTTON);Combo(phase,5907);Child(phase,L"SysTabControl32",1777);Attach(phase,stageEvents);
    CHECK(DetectNativeDialog(phase)==NativeDialogKind::PhaseEndpoint);CHECK(ApplyStage(owner,phase,stage,StageSlot::Phase).ok);
    CHECK(!ApplyStage(owner,phase,stage,StageSlot::Begin).ok);
    HWND timer=Dialog(owner.questRoot);Endpoint(timer,5906,5903);Child(timer,L"Edit",5391);Combo(timer,1680);
    Combo(timer,5397);Combo(timer,5398);Child(timer,L"Edit",5442);Child(timer,L"Edit",5443);Button(timer,5751,L"Ignore for completion",BS_AUTOCHECKBOX);
    Attach(timer,stageEvents);CHECK(DetectNativeDialog(timer)==NativeDialogKind::PhaseEndpoint);CHECK(ApplyStage(owner,timer,stage,StageSlot::Phase).ok);
    CheckRadioButton(timer,5903,5905,5905);CHECK(!ApplyStage(owner,timer,stage,StageSlot::Phase).ok);

    Events refEvents;HWND picker=Picker(owner,refEvents);
    CHECK(DetectNativeDialog(picker)==NativeDialogKind::ReferencePicker);
    Card selected;CHECK(ReadReferenceCard(owner,picker,selected).ok);CHECK(selected.nativeCellDisplay==L"Cell A" && selected.referenceDisplay==L"Original ref");
    Card reference{CardKind::Reference,{},0,L"Cell B \u00f6",L"Ref \u65e5\u672c"};
    SendDlgItemMessageW(picker,2063,CB_SETITEMDATA,0,0); // None can leave stale reference rows visible.
    CHECK(!ReadReferenceCard(owner,picker,selected).ok);
    CHECK(!ApplyReference(owner,picker,reference).ok && refEvents.cell==0 && refEvents.reference==0);
    CHECK(SendDlgItemMessageW(picker,2063,CB_GETCURSEL,0,0)==0 && SendDlgItemMessageW(picker,1983,CB_GETCURSEL,0,0)==0);
    SendDlgItemMessageW(picker,2063,CB_SETITEMDATA,0,static_cast<LPARAM>(-1)); // Native All is a valid nonzero sentinel.
    SendDlgItemMessageW(picker,2063,CB_SETITEMDATA,1,0);
    CHECK(!ApplyReference(owner,picker,reference).ok && refEvents.cell==0 && refEvents.reference==0);
    SendDlgItemMessageW(picker,2063,CB_SETITEMDATA,1,0x888);
    CHECK(ApplyReference(owner,picker,reference).ok);CHECK(refEvents.cell==1 && refEvents.reference==1 && refEvents.lastHandle==0x12345678);
    CHECK(ReadReferenceCard(owner,picker,selected).ok && selected==reference);
    reference.nativeCellDisplay=L"Missing Cell";const int beforeMissing=refEvents.cell;
    CHECK(!ApplyReference(owner,picker,reference).ok);CHECK(refEvents.cell==beforeMissing);
    reference.nativeCellDisplay=L"Cell A";reference.referenceDisplay=L"Missing Ref";
    CHECK(!ApplyReference(owner,picker,reference).ok);
    CHECK(ReadReferenceCard(owner,picker,selected).ok && selected.nativeCellDisplay==L"Cell B \u00f6" && selected.referenceDisplay==L"Ref \u65e5\u672c");
    reference.nativeCellDisplay=L"Cell A";reference.referenceDisplay=L"Original ref";CHECK(ApplyReference(owner,picker,reference).ok);
    reference.nativeCellDisplay=L"Cell B \u00f6";reference.referenceDisplay=L"Ref \u65e5\u672c";
    refEvents.duplicate=true;CHECK(!ApplyReference(owner,picker,reference).ok);refEvents.duplicate=false;
    CHECK(ReadReferenceCard(owner,picker,selected).ok && selected.nativeCellDisplay==L"Cell A" && selected.referenceDisplay==L"Original ref");
    refEvents.missing=true;CHECK(!ApplyReference(owner,picker,reference).ok);refEvents.missing=false;
    CHECK(ReadReferenceCard(owner,picker,selected).ok && selected.nativeCellDisplay==L"Cell A");
    SendDlgItemMessageW(picker,1983,CB_SETCURSEL,static_cast<WPARAM>(-1),0);
    const int emptyReferenceNotifications=refEvents.reference;
    refEvents.missing=true;CHECK(!ApplyReference(owner,picker,reference).ok);refEvents.missing=false;
    CHECK(SendDlgItemMessageW(picker,2063,CB_GETCURSEL,0,0)==0 && SendDlgItemMessageW(picker,1983,CB_GETCURSEL,0,0)==CB_ERR);
    CHECK(refEvents.reference==emptyReferenceNotifications); // Null notification would invoke native RESET.
    CHECK(ApplyReference(owner,picker,reference).ok); // New alias's empty old reference is supported.
    Card originalReference{CardKind::Reference,{},0,L"Cell A",L"Original ref"};CHECK(ApplyReference(owner,picker,originalReference).ok);
    refEvents.nullReference=true;CHECK(!ApplyReference(owner,picker,reference).ok);refEvents.nullReference=false;
    CHECK(ReadReferenceCard(owner,picker,selected).ok && selected.nativeCellDisplay==L"Cell A");
    SendDlgItemMessageW(picker,1983,CB_SETITEMDATA,0,0);CHECK(!ReadReferenceCard(owner,picker,selected).ok);
    SendDlgItemMessageW(picker,1983,CB_SETITEMDATA,0,CB_ERR);CHECK(!ReadReferenceCard(owner,picker,selected).ok);
    SendDlgItemMessageW(picker,1983,CB_SETITEMDATA,0,0x332211);
    Add(GetDlgItem(picker,2063),L"Cell B \u00f6",0x9988);CHECK(!ApplyReference(owner,picker,reference).ok);
    EnableWindow(GetDlgItem(picker,1983),FALSE);Card untouched=stage;CHECK(!ReadReferenceCard(owner,picker,untouched).ok && untouched==stage);
    EnableWindow(GetDlgItem(picker,1983),TRUE);

    HWND stages=Stages(owner);CHECK(DetectNativeDialog(stages)==NativeDialogKind::Stages);
    CHECK(stages==owner.questRoot && !GetDlgItem(owner.questRoot,5500));
    CHECK(OwnerQuestId(owner)==owner.questEditorId); // Token survives destruction of Data-tab controls.
    Events fragmentEvents;HWND fragment=FragmentDialog(stages,fragmentEvents),edit=GetDlgItem(fragment,5463);
    CHECK(DetectNativeDialog(fragment)==NativeDialogKind::Fragment);
    const auto original=Text(edit);SendMessageW(edit,EM_SETSEL,0,14); // Selected code must survive.
    Card objective{CardKind::Objective,L"1QUEST_MAIN",7,{},{}};
    EnableWindow(stages,FALSE);CHECK(!InsertQuestFragment(owner,fragment,objective,ObjectiveAction::Show).ok);CHECK(Text(edit)==original);EnableWindow(stages,TRUE);
    EnableWindow(owner.questRoot,FALSE);CHECK(!InsertQuestFragment(owner,fragment,objective,ObjectiveAction::Show).ok);
    CHECK(ApplyStage(owner,phase,stage,StageSlot::Phase).ok); // Enabled modal popup; disabled GW_OWNER is normal.
    EnableWindow(owner.questRoot,TRUE);
    CHECK(InsertQuestFragment(owner,fragment,objective,ObjectiveAction::Show).ok);
    CHECK(Text(edit)==L"ExistingCode()\r\nSetObjectiveDisplayed(7, true)\r\nTail()");
    CHECK(fragmentEvents.other==0 && SendMessageW(edit,EM_CANUNDO,0,0));
    CHECK(SendMessageW(edit,EM_UNDO,0,0));CHECK(Text(edit)==original);
    SendMessageW(edit,EM_SETSEL,0,14);
    CHECK(InsertQuestText(owner,fragment,L"SetObjectiveDisplayed(7, true)\r\nSetStage(20)").ok);
    CHECK(Text(edit)==L"ExistingCode()\r\nSetObjectiveDisplayed(7, true)\r\nSetStage(20)\r\nTail()");
    CHECK(SendMessageW(edit,EM_UNDO,0,0));CHECK(Text(edit)==original);
    CHECK(!InsertQuestText(owner,fragment,L"").ok);
    const std::wstring nulBlock(L"SetStage(20)\0Ignored()",22);
    CHECK(!InsertQuestText(owner,fragment,nulBlock).ok && Text(edit)==original);
    HWND outside=FragmentDialog(endpoint,fragmentEvents);CHECK(!InsertQuestFragment(owner,outside,objective,ObjectiveAction::Show).ok);
    CHECK(Text(GetDlgItem(outside,5463))==original);
    SendMessageW(edit,EM_SETREADONLY,TRUE,0);CHECK(!InsertQuestFragment(owner,fragment,objective,ObjectiveAction::Show).ok);
    SendMessageW(edit,EM_SETREADONLY,FALSE,0);EnableWindow(edit,FALSE);CHECK(!InsertQuestFragment(owner,fragment,objective,ObjectiveAction::Show).ok);EnableWindow(edit,TRUE);
    auto wrongObjective=objective;wrongObjective.questEditorId=L"NotThisQuest";CHECK(!InsertQuestFragment(owner,fragment,wrongObjective,ObjectiveAction::Show).ok);
    SendMessageW(edit,EM_SETLIMITTEXT,original.size()+1,0);CHECK(!InsertQuestFragment(owner,fragment,objective,ObjectiveAction::Complete).ok);CHECK(Text(edit)==original);
    SendMessageW(edit,EM_SETLIMITTEXT,10000,0);SendMessageW(edit,EM_SETSEL,0,0);
    CHECK(InsertQuestFragment(owner,fragment,objective,ObjectiveAction::Complete).ok);CHECK(Text(edit).find(L"SetObjectiveCompleted(7, true)\r\nExistingCode()") == 0);
    CHECK(fragmentEvents.other==0);
    Child(owner.questRoot,L"Edit",5463,L"RootExisting()",ES_MULTILINE|ES_AUTOVSCROLL);
    Button(owner.questRoot,5465,L"Compile");Button(owner.questRoot,5443,L"Properties");
    CHECK(InsertQuestFragment(owner,owner.questRoot,objective,ObjectiveAction::Fail).ok);
    CHECK(Text(GetDlgItem(owner.questRoot,5463)).find(L"SetObjectiveFailed(7, true)")!=std::wstring::npos);
    CHECK(DestroyWindow(fragment));RemoveControls(owner.questRoot,{2172,2173,5467,2163,5463,5465,5443});
    HWND objectives=owner.questRoot;Child(objectives,L"SysListView32",2263);Child(objectives,L"SysListView32",2262);
    Child(objectives,L"Edit",2463);Child(objectives,L"Edit",2592);Button(objectives,4005,L"ORed With Previous",BS_AUTOCHECKBOX);
    CHECK(DetectNativeDialog(objectives)==NativeDialogKind::Objectives);
    CHECK(OwnerQuestId(owner)==owner.questEditorId);
    CHECK(!InsertQuestFragment(owner,owner.questRoot,objective,ObjectiveAction::Show).ok);
    HWND alias=Dialog(owner.questRoot);Button(alias,1001,L"Select Forced Reference");Button(alias,1033,L"Specific Reference",BS_AUTORADIOBUTTON);
    Button(alias,5303,L"Match Conditions",BS_GROUPBOX);Button(alias,2331,L"Preview Calculated Result");CHECK(DetectNativeDialog(alias)==NativeDialogKind::ReferenceAlias);
    const Owner closingOwner=MakeOwner();Events closingEvents;closingEvents.mode=4;closingEvents.rootToDestroy=closingOwner.questRoot;
    HWND closingTarget=Endpoints(closingOwner,closingEvents);CHECK(!ApplyStage(closingOwner,closingTarget,stage,StageSlot::Begin).ok);
    CHECK(!IsWindow(closingOwner.questRoot) && closingEvents.combo==0);
    // Destruction removes the temporary marker; a new HWND must never inherit it.
    HWND shortLived=Dialog(nullptr);
    {BindingDetail::Lifetime lifetime{shortLived};CHECK(lifetime.Good());DestroyWindow(shortLived);CHECK(!lifetime.Good());}
    CHECK(!GetPropW(owner.questRoot,L"CKWT.QuestBinding.Lifetime.v1"));
    DestroyWindow(owner.questRoot);CHECK(!OwnerQuestId(owner));CHECK(!ApplyStage(owner,endpoint,stage,StageSlot::Begin).ok);
    std::printf("PASS: %d checks; hidden owned Win32 controls, scoped bindings, native notifications, rollback and preserved fragments.\n",checks);
    std::puts("No CK/game process or native record commit was exercised.");
}
