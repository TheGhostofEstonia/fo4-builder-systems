// Included after quest_graph_ui.h's core definitions. Both builders use an
// immutable graph snapshot and require a reviewed preview before one undo step.
#pragma once
#include "quest_graph_sequence.h"
#include "quest_graph_blocks.h"

namespace CKWTQuestGraphUI {
enum BuilderControl:int {
    BuilderHeading=1,BuilderSource,BuilderStage,BuilderObjective,BuilderSpacing,
    BuilderPrefix,BuilderSuccess,BuilderFailure,BuilderPreview,BuilderApply,
    BuilderReport,BuilderClose,BuilderStageLabel,BuilderObjectiveLabel,
    BuilderSpacingLabel,BuilderPrefixLabel
};
inline constexpr wchar_t BuilderClass[]=L"CKWT.QuestGraph.Builders.1";
struct GraphBuilder {
    HWND window{},graph{};std::uint64_t generation{};bool managed{},sequence{},ready{},applied{};
    G::Document source;std::string block;std::wstring label,checkedFields;
    std::optional<G::Document> proposed;std::vector<std::uint32_t> created;
};
inline std::wstring BuilderFields(const GraphBuilder& p){
    std::wstring key;
    for(int id:{BuilderSource,BuilderStage,BuilderObjective,BuilderSpacing,BuilderPrefix}){
        auto value=TextOf(GetDlgItem(p.window,id),256*1024);
        key+=std::to_wstring(value.size())+L":"+value;
    }
    key+=IsDlgButtonChecked(p.window,BuilderSuccess)==BST_CHECKED?L"1":L"0";
    key+=IsDlgButtonChecked(p.window,BuilderFailure)==BST_CHECKED?L"1":L"0";
    return key;
}
inline void BuilderReportText(GraphBuilder& p,const std::wstring& text){SetDlgItemTextW(p.window,BuilderReport,text.c_str());}
inline void InvalidateBuilder(GraphBuilder& p){
    p.proposed.reset();p.created.clear();p.checkedFields.clear();EnableWindow(GetDlgItem(p.window,BuilderApply),FALSE);
}
inline State* BuilderGraph(GraphBuilder& p){
    auto* live=ReviewGraph(p.graph,p.generation);
    if(!live||live->propertiesDirty||live->history.current!=p.source){
        InvalidateBuilder(p);BuilderReportText(p,L"The source graph changed or closed. Reopen this builder from the current graph.");return nullptr;
    }
    return live;
}
inline bool PreviewBuilder(GraphBuilder& p){
    InvalidateBuilder(p);
    if(p.applied||!BuilderGraph(p))return false;
    std::uint32_t stage{},objective{},spacing{};
    if(!Number(TextOf(GetDlgItem(p.window,BuilderStage)),65534,stage)||
       !Number(TextOf(GetDlgItem(p.window,BuilderObjective)),65535,objective)||
       !Number(TextOf(GetDlgItem(p.window,BuilderSpacing)),65535,spacing)||!spacing){
        BuilderReportText(p,L"Use a stage index from 0 to 65534, an objective index from 0 to 65535, and spacing from 1 to 65535.");return false;
    }
    std::wstring report;
    if(p.sequence){
        CKWTQuestSequence::Options options;options.stageStart=stage;options.objectiveStart=objective;options.spacing=spacing;
        options.success=IsDlgButtonChecked(p.window,BuilderSuccess)==BST_CHECKED;
        options.failure=IsDlgButtonChecked(p.window,BuilderFailure)==BST_CHECKED;
        auto result=CKWTQuestSequence::Build(p.source,TextOf(GetDlgItem(p.window,BuilderSource),256*1024),options);
        report=CKWTQuestBuildout::Describe(result);
        if(result.ok){
            // The checklist exposes the generated fragment order as well as indices.
            report+=L"\r\n\r\n"+CKWTQuestBuildout::Checklist(result.document);
            p.proposed=std::move(result.document);p.created=std::move(result.created);
        }
    }else{
        CKWTQuestBlocks::Options options;options.firstStage=stage;options.firstObjective=objective;options.spacing=spacing;
        options.prefix=TextOf(GetDlgItem(p.window,BuilderPrefix),99);
        // Position relative to the selected block's origin, rather than adding
        // the source workspace's original absolute offset a second time.
        double right=0,top=40;bool first=true;
        for(const auto& n:p.source.nodes){right=first?n.x:(std::max)(right,n.x);top=first?n.y:(std::min)(top,n.y);first=false;}
        auto block=G::Decode(p.block);double left=0,blockTop=0;first=true;
        if(block)for(const auto& n:block->nodes){left=first?n.x:(std::min)(left,n.x);blockTop=first?n.y:(std::min)(blockTop,n.y);first=false;}
        options.dx=(p.source.nodes.empty()?40.0:right+300.0)-left;options.dy=top-blockTop;
        auto result=CKWTQuestBlocks::Instantiate(p.source,p.block,options);
        report=CKWTQuestBlocks::Describe(result);
        if(result.ok){p.proposed=std::move(result.document);p.created=std::move(result.created);}
    }
    if(p.proposed)p.checkedFields=BuilderFields(p);
    EnableWindow(GetDlgItem(p.window,BuilderApply),p.proposed.has_value());
    BuilderReportText(p,report);return p.proposed.has_value();
}
inline bool ApplyBuilder(GraphBuilder& p){
    if(p.applied)return false;
    if(!p.proposed||p.checkedFields!=BuilderFields(p)){
        InvalidateBuilder(p);BuilderReportText(p,L"Preview the current settings before applying.");return false;
    }
    auto* live=BuilderGraph(p);if(!live)return false;
    // Both models return serializable plans, but preserve this UI trust boundary.
    if(p.proposed->questEditorId!=live->history.current.questEditorId||!G::Detail::Structural(*p.proposed))return false;
    (void)G::Encode(*p.proposed);
    auto next=*p.proposed;
    Changed(*live,std::move(next));
    live->selected={p.created.begin(),p.created.end()};live->primary=p.created.empty()?0:p.created.front();
    if(live->primary)FocusNode(*live,live->primary);
    // FocusNode selects one node; retain the complete inserted scope for block editing.
    live->selected={p.created.begin(),p.created.end()};Refresh(*live);
    Say(*live,p.sequence?L"Task sequence added as one undo step. Review its native build checklist.":L"Block instance added as one undo step. Review bindings in the native build checklist.");
    p.applied=true;InvalidateBuilder(p);EnableWindow(GetDlgItem(p.window,BuilderPreview),FALSE);
    BuilderReportText(p,L"Applied as one graph undo step. Use Ctrl+Z in the graph to undo. Reopen the builder to add another section.\r\n\r\n"+TextOf(GetDlgItem(p.window,BuilderReport),4*1024*1024));return true;
}
inline unsigned BuilderStart(const G::Document& d,G::NodeKind kind){
    unsigned highest=0;for(const auto& n:d.nodes)if(n.kind==kind)highest=(std::max)(highest,static_cast<unsigned>(n.index));
    return highest<65520?(highest/10+1)*10:10;
}
inline LRESULT GraphBuilderBody(HWND h,UINT m,WPARAM w,LPARAM l){
    auto* p=reinterpret_cast<GraphBuilder*>(GetWindowLongPtrW(h,GWLP_USERDATA));
    if(m==WM_NCCREATE){p=static_cast<GraphBuilder*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);p->window=h;SetWindowLongPtrW(h,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(p));}
    if(!p)return DefWindowProcW(h,m,w,l);
    if(m==WM_CREATE){
        ReviewChild(h,L"STATIC",p->sequence?
            L"Write one task per line. Each stage completes the previous objective and shows the next. Planning links wait for native quest events; they never advance stages automatically.":
            L"Create an independent block instance. Review new indices and binding names. Include every action target in the source selection; custom code may need manual review.",SS_LEFT,BuilderHeading);
        auto source=ReviewChild(h,L"EDIT",L"",WS_BORDER|WS_TABSTOP|ES_MULTILINE|ES_WANTRETURN|ES_AUTOVSCROLL|WS_VSCROLL|(p->sequence?0:ES_READONLY),BuilderSource);
        SendMessageW(source,EM_LIMITTEXT,256*1024,0);SendMessageW(source,WM_SETFONT,reinterpret_cast<WPARAM>(TextFont()),TRUE);
        SetWindowTextW(source,p->sequence?L"Meet the informant\r\nRecover the holotape\r\nReturn to the informant":p->label.c_str());
        for(auto pair:{std::pair{BuilderStageLabel,L"First stage"},{BuilderObjectiveLabel,L"First objective"},{BuilderSpacingLabel,L"Spacing"},{BuilderPrefixLabel,L"Binding prefix"}})ReviewChild(h,L"STATIC",pair.second,SS_LEFT,pair.first);
        for(int id:{BuilderStage,BuilderObjective,BuilderSpacing,BuilderPrefix}){
            auto edit=ReviewChild(h,L"EDIT",L"",WS_BORDER|WS_TABSTOP|ES_AUTOHSCROLL,id);SendMessageW(edit,EM_LIMITTEXT,id==BuilderPrefix?99:5,0);
        }
        SetDlgItemInt(h,BuilderStage,BuilderStart(p->source,G::NodeKind::Stage),FALSE);
        SetDlgItemInt(h,BuilderObjective,BuilderStart(p->source,G::NodeKind::Objective),FALSE);SetDlgItemInt(h,BuilderSpacing,10,FALSE);
        SetDlgItemTextW(h,BuilderPrefix,(L"Part"+std::to_wstring(p->source.nextId)+L"_").c_str());
        ReviewChild(h,L"BUTTON",L"Complete quest on success",BS_AUTOCHECKBOX|WS_TABSTOP,BuilderSuccess);CheckDlgButton(h,BuilderSuccess,BST_CHECKED);
        ReviewChild(h,L"BUTTON",L"Failure ending: fail all + stop quest",BS_AUTOCHECKBOX|WS_TABSTOP,BuilderFailure);
        for(auto pair:{std::pair{BuilderPreview,L"Preview"},{BuilderApply,L"Apply to graph"},{BuilderClose,L"Close"}})ReviewChild(h,L"BUTTON",pair.second,BS_PUSHBUTTON|WS_TABSTOP,pair.first);
        auto report=ReviewChild(h,L"EDIT",L"Choose numbering and options, then Preview to review the complete proposal.",WS_BORDER|WS_TABSTOP|ES_MULTILINE|ES_READONLY|ES_AUTOVSCROLL|ES_AUTOHSCROLL|WS_VSCROLL|WS_HSCROLL,BuilderReport);
        SendMessageW(report,EM_LIMITTEXT,4*1024*1024,0);SendMessageW(report,WM_SETFONT,reinterpret_cast<WPARAM>(TextFont()),TRUE);
        for(int id:{BuilderPrefix,BuilderPrefixLabel})ShowWindow(GetDlgItem(h,id),p->sequence?SW_HIDE:SW_SHOW);
        for(int id:{BuilderSuccess,BuilderFailure})ShowWindow(GetDlgItem(h,id),p->sequence?SW_SHOW:SW_HIDE);
        EnableWindow(GetDlgItem(h,BuilderApply),FALSE);p->ready=true;InitialReviewLayout(h);return 0;
    }
    if(m==WM_SIZE){
        int width=LOWORD(l),height=HIWORD(l);const int sourceHeight=p->sequence?(std::max)(100,(height-300)/3):64;
        auto move=[&](int id,int x,int y,int cx,int cy){MoveWindow(GetDlgItem(h,id),x,y,(std::max)(0,cx),(std::max)(0,cy),TRUE);};
        move(BuilderHeading,12,10,width-24,42);move(BuilderSource,12,58,width-24,sourceHeight);
        const int row=66+sourceHeight;
        move(BuilderStageLabel,12,row,80,22);move(BuilderStage,96,row-2,76,24);
        move(BuilderObjectiveLabel,190,row,100,22);move(BuilderObjective,296,row-2,76,24);
        move(BuilderSpacingLabel,390,row,62,22);move(BuilderSpacing,458,row-2,76,24);
        move(BuilderPrefixLabel,552,row,92,22);move(BuilderPrefix,650,row-2,width-662,24);
        move(BuilderSuccess,12,row+32,220,24);move(BuilderFailure,250,row+32,300,24);
        const int buttons=row+(p->sequence?66:34);
        move(BuilderPreview,12,buttons,110,28);move(BuilderApply,132,buttons,140,28);move(BuilderClose,width-112,buttons,100,28);
        move(BuilderReport,12,buttons+38,width-24,height-buttons-50);return 0;
    }
    if(m==WM_GETMINMAXINFO){reinterpret_cast<MINMAXINFO*>(l)->ptMinTrackSize={900,620};return 0;}
    if(m==WM_COMMAND){
        const int id=LOWORD(w);
        if(id==BuilderPreview){PreviewBuilder(*p);return 0;}
        if(id==BuilderApply){ApplyBuilder(*p);return 0;}
        if(id==BuilderClose){DestroyWindow(h);return 0;}
        if(p->ready&&!p->applied&&((HIWORD(w)==EN_CHANGE&&(id==BuilderSource||id==BuilderStage||id==BuilderObjective||id==BuilderSpacing||id==BuilderPrefix))||
            (HIWORD(w)==BN_CLICKED&&(id==BuilderSuccess||id==BuilderFailure)))){
            InvalidateBuilder(*p);BuilderReportText(*p,L"Settings changed. Preview again before applying.");return 0;
        }
    }
    if(m==WM_CLOSE){DestroyWindow(h);return 0;}
    if(m==WM_NCDESTROY){SetWindowLongPtrW(h,GWLP_USERDATA,0);if(p->managed)delete p;}
    return DefWindowProcW(h,m,w,l);
}
inline LRESULT CALLBACK GraphBuilderProc(HWND h,UINT m,WPARAM w,LPARAM l){
    try{return GraphBuilderBody(h,m,w,l);}catch(...){
        if(auto* p=reinterpret_cast<GraphBuilder*>(GetWindowLongPtrW(h,GWLP_USERDATA)))InvalidateBuilder(*p);
        SetDlgItemTextW(h,BuilderReport,L"The builder could not complete. The graph remains available; review it before retrying.");return m==WM_NCCREATE?FALSE:m==WM_CREATE?-1:0;
    }
}
inline HWND OpenGraphBuilder(State& s,bool sequence,std::string bytes,std::wstring label,bool show){
    if(!ApplyProperties(s))return nullptr;
    WNDCLASSEXW cls{sizeof(cls)};cls.hInstance=s.module;cls.lpfnWndProc=GraphBuilderProc;cls.lpszClassName=BuilderClass;cls.hCursor=LoadCursorW(nullptr,IDC_ARROW);cls.hbrBackground=reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1);
    if(!RegisterClassExW(&cls)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return nullptr;
    auto p=std::make_unique<GraphBuilder>();p->graph=s.window;p->generation=s.generation;p->source=s.history.current;p->sequence=sequence;p->block=std::move(bytes);p->label=std::move(label);
    const auto title=(sequence?L"Build sequence from task list - ":L"Instance reusable block - ")+s.history.current.questEditorId;
    auto window=CreateWindowExW(WS_EX_CONTROLPARENT,BuilderClass,title.c_str(),WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,1040,800,s.window,nullptr,s.module,p.get());
    if(!window)return nullptr;p->managed=true;p.release();if(show)ShowWindow(window,SW_SHOWNORMAL);return window;
}
inline HWND OpenSequence(State& s,bool show){return OpenGraphBuilder(s,true,{},L"",show);}
inline HWND OpenBlock(State& s,std::string bytes,std::wstring label,bool show){return OpenGraphBuilder(s,false,std::move(bytes),std::move(label),show);}
} // namespace CKWTQuestGraphUI
