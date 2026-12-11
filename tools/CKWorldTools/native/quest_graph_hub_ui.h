// Searchable task-oriented entry point. Uses existing graph-owned commands.
#pragma once
namespace CKWTQuestGraphUI {
struct HubAction {const wchar_t* name;const wchar_t* description;};
inline constexpr HubAction HubActions[]={
    {L"Build a quest from task titles",L"Enter one task per line. Preview numbered stages, objectives and optional endings, then apply one undo step."},
    {L"Build branching logic from an outline",L"Write stage, objective, alias, scene and if/elseif/else instructions. Check reports line errors before applying."},
    {L"Starter: rescue and escort",L"Start a task sequence for finding a captive, opening an escape route and escorting them to safety. Add native alias and event bindings in CK."},
    {L"Starter: investigation",L"Start a sequence for interviewing witnesses, collecting clues and confronting a suspect. Add branch conditions to the resulting graph."},
    {L"Starter: journey and defense",L"Start a travel sequence with preparation, defense, departure and arrival objectives. Native events control stage progression."},
    {L"Reuse the selected quest section",L"Select all cards in a section, including action targets. Preview numbering and binding prefixes for an independent copy."},
    {L"Open an assistant-created workspace",L"Use QuestAuthor to generate a revision folder, then open its workspace.ckquest here in the matching named quest. Save your current draft first."},
    {L"Native build checklist and export",L"Get every native stage, objective, alias, property and generated fragment in working order. Copy or save the checklist as text."},
    {L"Preview fragment and check Papyrus",L"Select a stage or executable node first. Inspect generated source, dependencies and compiler diagnostics before native insertion."},
    {L"Walk through the selected quest flow",L"Select a stage first. Step through its actions and manually choose branch outcomes without running gameplay."},
    {L"Analyze branch coverage",L"Review bounded branch paths and potential objective conflicts. Select a starting stage for focused analysis."},
    {L"Arrange graph or selected section",L"Preview a dependency layout while preserving connections, execution order, indices and bindings."},
    {L"Rename or renumber a binding",L"Select a stage, objective, alias, scene or force-alias action. Preview typed updates and source references requiring review."},
    {L"Compare stages or objectives with CK",L"Open the native Stages or Objectives page first. Compare current indices and import missing native rows."},
    {L"Review changes since the last save",L"See which graph changes affect generated fragments and which only change layout."},
    {L"Merge another workspace",L"Choose a shared ancestor and incoming workspace. Review conflicts before applying one undo step."},
    {L"Assistant authoring workflow",L"Tell the assistant your quest premise, objectives, choices, success/failure rules and known native records. It can build or revise a workspace with QuestAuthor, inspect JSON diagnostics and export numbered fragments. Open the returned workspace.ckquest in the matching named quest; finish native records, bindings and compilation in CK. The executable is Tools\\CKWorldTools\\QuestAuthor.exe; run help for commands."}
};
struct Hub {HWND window{},graph{};std::uint64_t generation{};bool managed{};};
inline constexpr wchar_t HubClass[]=L"CKWT.QuestGraph.Hub.1";
enum HubControl:int {HubSearch=1,HubList,HubDescription,HubOpen,HubStatus,HubClose};
inline void DescribeHub(Hub& h){
    const auto list=GetDlgItem(h.window,HubList);auto row=SendMessageW(list,LB_GETCURSEL,0,0);
    auto action=row==LB_ERR?LB_ERR:SendMessageW(list,LB_GETITEMDATA,row,0);
    const bool valid=action>=0&&static_cast<std::size_t>(action)<std::size(HubActions);
    SetDlgItemTextW(h.window,HubDescription,valid?HubActions[action].description:L"No matching tool. Try stage, branch, export, reuse, alias or assistant.");
    EnableWindow(GetDlgItem(h.window,HubOpen),valid&&action!=16);
}
inline void FilterHub(Hub& h){
    const auto query=TextOf(GetDlgItem(h.window,HubSearch),256);const auto list=GetDlgItem(h.window,HubList);SendMessageW(list,LB_RESETCONTENT,0,0);
    for(std::size_t i=0;i<std::size(HubActions);++i)if(Contains(HubActions[i].name,query)||Contains(HubActions[i].description,query)){
        auto row=SendMessageW(list,LB_ADDSTRING,0,reinterpret_cast<LPARAM>(HubActions[i].name));SendMessageW(list,LB_SETITEMDATA,row,i);}
    SendMessageW(list,LB_SETCURSEL,0,0);DescribeHub(h);
}
inline HWND RunHub(Hub& h,unsigned action,bool show=true){
    auto* s=ReviewGraph(h.graph,h.generation);if(!s){SetDlgItemTextW(h.window,HubStatus,L"The graph closed. Reopen this launcher from the current graph.");return nullptr;}
    if(!ApplyProperties(*s))return nullptr;
    switch(action){
    case 0:return OpenSequence(*s,show);
    case 1:return OpenOutline(*s,show);
    case 2:case 3:case 4:{
        auto window=OpenSequence(*s,show);if(!window)return nullptr;
        const wchar_t* tasks=action==2?L"Find the missing scout\r\nFree the captive\r\nOpen the escape route\r\nEscort the scout to safety\r\nReport to the commander":
            action==3?L"Interview the witness\r\nSearch the abandoned workshop\r\nRecover the evidence\r\nConfront the suspect\r\nReport your findings":
            L"Meet the convoy leader\r\nCollect supplies\r\nDefend the departure point\r\nDepart with the convoy\r\nReach the destination";
        SetDlgItemTextW(window,BuilderSource,tasks);return window;}
    case 5:if(s->selected.empty()){SetDlgItemTextW(h.window,HubStatus,L"Select the section's cards in the graph first, including its action targets.");return nullptr;}return OpenBlock(*s,G::CopySelection(s->history.current,Selection(*s)),L"Selected quest section",show);
    case 6:LoadDocument(*s);return nullptr;
    case 7:return OpenChecklist(*s,show);
    case 8:return FragmentPreview(*s,show);
    case 9:if(!s->primary){SetDlgItemTextW(h.window,HubStatus,L"Select a stage in the graph, then open the walkthrough.");return nullptr;}return CKWTQuestWalkthroughUI::Open(s->window,s->module,s->history.current,s->primary,show);
    case 10:return OpenAdvancedTool(*s,AdvancedFeature::Coverage,show);
    case 11:return OpenAdvancedTool(*s,AdvancedFeature::Layout,show);
    case 12:return OpenAdvancedTool(*s,AdvancedFeature::Refactor,show);
    case 13:return OpenNativeReview(*s,show);
    case 14:return OpenAdvancedTool(*s,AdvancedFeature::Impact,show);
    case 15:return OpenAdvancedTool(*s,AdvancedFeature::Merge,show);
    default:return nullptr;
    }
}
inline LRESULT CALLBACK HubKeys(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR){
    if(m==WM_KEYDOWN&&w==VK_RETURN){SendMessageW(GetParent(h),WM_COMMAND,HubOpen,0);return 0;}
    if(m==WM_NCDESTROY)RemoveWindowSubclass(h,HubKeys,id);return DefSubclassProc(h,m,w,l);
}
inline LRESULT HubBody(HWND window,UINT m,WPARAM w,LPARAM l){
    auto* h=reinterpret_cast<Hub*>(GetWindowLongPtrW(window,GWLP_USERDATA));
    if(m==WM_NCCREATE){h=static_cast<Hub*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);h->window=window;SetWindowLongPtrW(window,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(h));}
    if(!h)return DefWindowProcW(window,m,w,l);
    if(m==WM_CREATE){
        auto search=ReviewChild(window,L"EDIT",L"",WS_BORDER|WS_TABSTOP|ES_AUTOHSCROLL,HubSearch);SendMessageW(search,EM_LIMITTEXT,256,0);SendMessageW(search,EM_SETCUEBANNER,TRUE,reinterpret_cast<LPARAM>(L"Find a tool: branch, stage, reuse, export, assistant..."));
        auto list=ReviewChild(window,L"LISTBOX",L"",WS_BORDER|WS_TABSTOP|WS_VSCROLL|LBS_NOTIFY|LBS_NOINTEGRALHEIGHT,HubList);
        SetWindowSubclass(search,HubKeys,1,0);SetWindowSubclass(list,HubKeys,1,0);
        ReviewChild(window,L"EDIT",L"",WS_BORDER|WS_TABSTOP|ES_MULTILINE|ES_READONLY|ES_AUTOVSCROLL|WS_VSCROLL,HubDescription);
        ReviewChild(window,L"BUTTON",L"Open tool",BS_PUSHBUTTON|WS_TABSTOP,HubOpen);ReviewChild(window,L"BUTTON",L"Close",BS_PUSHBUTTON|WS_TABSTOP,HubClose);
        ReviewChild(window,L"STATIC",L"Search, select a task, then press Enter. Esc closes this window. Graph shortcuts: Ctrl+K tools, Ctrl+F nodes, Ctrl+S save.",SS_LEFT,HubStatus);
        FilterHub(*h);InitialReviewLayout(window);return 0;
    }
    if(m==WM_SIZE){int width=LOWORD(l),height=HIWORD(l);MoveWindow(GetDlgItem(window,HubSearch),12,12,width-24,28,TRUE);MoveWindow(GetDlgItem(window,HubList),12,50,width-24,height-270,TRUE);MoveWindow(GetDlgItem(window,HubDescription),12,height-210,width-24,110,TRUE);MoveWindow(GetDlgItem(window,HubOpen),12,height-88,130,28,TRUE);MoveWindow(GetDlgItem(window,HubClose),width-112,height-88,100,28,TRUE);MoveWindow(GetDlgItem(window,HubStatus),12,height-48,width-24,42,TRUE);return 0;}
    if(m==WM_GETMINMAXINFO){reinterpret_cast<MINMAXINFO*>(l)->ptMinTrackSize={760,610};return 0;}
    if(m==WM_COMMAND){auto id=LOWORD(w);if(id==HubSearch&&HIWORD(w)==EN_CHANGE){FilterHub(*h);return 0;}if(id==HubList&&HIWORD(w)==LBN_SELCHANGE){DescribeHub(*h);return 0;}
        if(id==HubOpen||(id==HubList&&HIWORD(w)==LBN_DBLCLK)){auto row=SendDlgItemMessageW(window,HubList,LB_GETCURSEL,0,0);if(row!=LB_ERR){auto action=SendDlgItemMessageW(window,HubList,LB_GETITEMDATA,row,0);if(action>=0&&static_cast<std::size_t>(action)<std::size(HubActions))RunHub(*h,static_cast<unsigned>(action));}return 0;}
        if(id==HubClose){DestroyWindow(window);return 0;}}
    if(m==WM_CLOSE){DestroyWindow(window);return 0;}if(m==WM_NCDESTROY){SetWindowLongPtrW(window,GWLP_USERDATA,0);if(h->managed)delete h;}
    return DefWindowProcW(window,m,w,l);
}
inline LRESULT CALLBACK HubProc(HWND h,UINT m,WPARAM w,LPARAM l){try{return HubBody(h,m,w,l);}catch(...){SetDlgItemTextW(h,HubStatus,L"Unable to open this tool. Review the current graph and try again.");return m==WM_NCCREATE?FALSE:m==WM_CREATE?-1:0;}}
inline HWND OpenHub(State& s,bool show){
    WNDCLASSEXW cls{sizeof(cls)};cls.hInstance=s.module;cls.lpfnWndProc=HubProc;cls.lpszClassName=HubClass;cls.hCursor=LoadCursorW(nullptr,IDC_ARROW);cls.hbrBackground=reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1);
    if(!RegisterClassExW(&cls)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return nullptr;
    auto h=std::make_unique<Hub>();h->graph=s.window;h->generation=s.generation;
    auto window=CreateWindowExW(WS_EX_CONTROLPARENT,HubClass,L"Quest Workshop - Find a tool",WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,880,730,s.window,nullptr,s.module,h.get());
    if(!window)return nullptr;h->managed=true;h.release();if(show){ShowWindow(window,SW_SHOWNORMAL);SetFocus(GetDlgItem(window,HubSearch));}return window;
}
} // namespace CKWTQuestGraphUI
