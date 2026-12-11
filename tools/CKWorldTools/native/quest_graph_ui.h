// Native authoring overlay. CK record edits remain in the guarded workbench adapters.
#pragma once
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <windowsx.h>
#include <commctrl.h>
#include <commdlg.h>
#include <filesystem>
#include <fstream>
#include <memory>
#include <sstream>
#include <cstring>
#include <cwctype>
#include <stdexcept>
#include "quest_graph.h"
#include "quest_graph_reconcile.h"
#include "quest_graph_preflight.h"
#include "quest_graph_walkthrough_ui.h"
#include "quest_graph_changes_ui.h"
#include "quest_graph_editing_ui.h"
#include "quest_graph_coverage_ui.h"
#include "quest_graph_buildout.h"
#include "quest_authoring_io.h"
#pragma comment(lib,"comdlg32.lib")

namespace CKWTQuestGraphUI {
namespace G=CKWTQuestGraph;
struct Callbacks {
    std::function<void(const G::Node&)> openNative;
    std::function<bool(const CKWTQuest::Card&)> bindCard;
    std::function<bool(const std::wstring&,const std::wstring&)> insertFragment;
    std::function<std::optional<CKWTQuestReconcile::Snapshot>(std::wstring&)> readNativePage;
    HWND hostWindow{}; // Known stable CK main window; never the logical quest/workbench.
};
inline constexpr wchar_t ClassName[]=L"CKWT.QuestGraph.1",CanvasClass[]=L"CKWT.QuestGraph.Canvas.1";
enum Control:UINT {Kind=64900,Add,LinkKind,Save,Load,Undo,Redo,Copy,Paste,Remove,Template,Search,
    Canvas,Title,Index,Binding,Text,Action,Target,Entry,Terminal,Apply,Native,Bind,Compile,Issues,Status,
    LabelTitle,LabelIndex,LabelBinding,LabelText,LabelAction,LabelTarget,LinkSelected,Walkthrough,CompareNative,Advanced};
inline constexpr UINT RecoveryTimer=0x514752;
struct State {
    HWND window{},owner{},canvas{};HINSTANCE module{};DWORD thread{};std::uint64_t generation{};
    G::History history;G::Document saved;Callbacks callbacks;std::filesystem::path path,recovery;
    std::set<std::uint32_t> selected;std::uint32_t primary{};std::optional<std::size_t> selectedEdge;
    std::vector<G::Diagnostic> diagnostics;std::wstring search,status,outline;bool filling{},propertiesDirty{},closing{};
    double zoom=1,panX=40,panY=40;POINT last{},origin{},cursor{};
    enum class Drag {None,Nodes,Pan,Box,Connect} drag=Drag::None;
    G::Document beforeDrag;std::uint32_t connectFrom{};RECT box{};
};
inline std::map<HWND,std::unique_ptr<State>> Windows;
inline std::uint64_t NextGeneration{};
inline State* Get(HWND h){auto found=Windows.find(h);if(found==Windows.end()||found->second->window!=h||!IsWindow(h))return nullptr;DWORD pid{};if(GetWindowThreadProcessId(h,&pid)!=GetCurrentThreadId()||pid!=GetCurrentProcessId())return nullptr;return found->second.get();}
inline State* CreatingState(HWND h){wchar_t cls[64]{};DWORD pid{};if(!IsWindow(h)||GetWindowThreadProcessId(h,&pid)!=GetCurrentThreadId()||pid!=GetCurrentProcessId()||!GetClassNameW(h,cls,64)||wcscmp(cls,ClassName))return nullptr;return reinterpret_cast<State*>(GetWindowLongPtrW(h,GWLP_USERDATA));}
inline bool Local(const State& s){DWORD pid{};return s.thread==GetCurrentThreadId()&&IsWindow(s.window)&&GetWindowThreadProcessId(s.window,&pid)==s.thread&&pid==GetCurrentProcessId();}
inline std::wstring TextOf(HWND h,int cap=65536){int n=GetWindowTextLengthW(h);if(n<0||n>cap)throw std::length_error("Field exceeds its supported text limit");std::wstring t(static_cast<std::size_t>(n)+1,L'\0');int got=GetWindowTextW(h,t.data(),n+1);t.resize(static_cast<std::size_t>((std::max)(0,got)));return t;}
inline std::wstring Field(const State& s,int id){return TextOf(GetDlgItem(s.window,id));}
inline bool Dirty(const State& s){return s.propertiesDirty||s.history.current!=s.saved;}
inline void Say(State& s,std::wstring text){s.status=std::move(text);SetDlgItemTextW(s.window,Status,s.status.c_str());}
inline std::vector<std::uint32_t> Selection(const State& s){return {s.selected.begin(),s.selected.end()};}
inline COLORREF Color(G::NodeKind k){constexpr COLORREF c[]={RGB(42,91,145),RGB(52,116,94),RGB(129,94,53),RGB(113,73,142),RGB(143,76,108),RGB(142,104,30),RGB(56,110,124),RGB(107,112,118)};return c[static_cast<int>(k)];}
inline POINT Screen(const State& s,double x,double y){return {static_cast<LONG>(std::lround(s.panX+x*s.zoom)),static_cast<LONG>(std::lround(s.panY+y*s.zoom))};}
inline std::pair<double,double> World(const State& s,POINT p){return {(p.x-s.panX)/s.zoom,(p.y-s.panY)/s.zoom};}
inline RECT NodeRect(const State& s,const G::Node& n){auto a=Screen(s,n.x,n.y),b=Screen(s,n.x+220,n.y+104);return {a.x,a.y,b.x,b.y};}
inline std::uint32_t HitNode(const State& s,POINT p){for(auto i=s.history.current.nodes.rbegin();i!=s.history.current.nodes.rend();++i){auto r=NodeRect(s,*i);InflateRect(&r,7,0);if(PtInRect(&r,p))return i->id;}return 0;}
inline bool Pin(const State& s,std::uint32_t id,POINT p,bool output){auto* n=s.history.current.Find(id);if(!n)return false;auto r=NodeRect(s,*n);int x=output?r.right:r.left,y=(r.top+r.bottom)/2;return std::abs(p.x-x)<=10&&std::abs(p.y-y)<=10;}
inline std::wstring Summary(const G::Node& n){
    if(n.reference)return n.reference->referenceDisplay;
    if(n.kind==G::NodeKind::Stage||n.kind==G::NodeKind::Objective)return L"Index "+std::to_wstring(n.index);
    if(n.kind==G::NodeKind::Action)return std::wstring(G::Name(n.action));
    if(!n.binding.empty())return n.binding;
    return n.text.empty()?L"Double-click: native editor":n.text;
}
inline bool Contains(std::wstring value,std::wstring term){auto lower=[](wchar_t c){return static_cast<wchar_t>(towlower(c));};std::transform(value.begin(),value.end(),value.begin(),lower);std::transform(term.begin(),term.end(),term.begin(),lower);return value.find(term)!=std::wstring::npos;}
inline std::optional<CKWTQuest::Card> CardOf(const State& s,const G::Node& n){
    if(n.kind==G::NodeKind::Stage)return CKWTQuest::Card{CKWTQuest::CardKind::Stage,s.history.current.questEditorId,n.index,{},{}};
    if(n.kind==G::NodeKind::Objective)return CKWTQuest::Card{CKWTQuest::CardKind::Objective,s.history.current.questEditorId,n.index,{},{}};
    return n.reference;
}
inline void FocusNode(State& s,std::uint32_t id){if(auto* n=s.history.current.Find(id)){RECT r{};GetClientRect(s.canvas,&r);s.primary=id;s.selected={id};s.panX=(r.right-220*s.zoom)/2-n->x*s.zoom;s.panY=(r.bottom-104*s.zoom)/2-n->y*s.zoom;InvalidateRect(s.canvas,nullptr,FALSE);}}
inline void Refresh(State&);
inline void Changed(State& s,G::Document next){if(s.history.Commit(std::move(next))){s.selectedEdge.reset();Refresh(s);}}

inline bool WriteFile(const std::filesystem::path& path,std::string_view bytes,std::wstring& error){
    std::filesystem::path temp;
    try {if(bytes.size()>G::MaxPayloadBytes)throw std::runtime_error("Graph is too large");
        if(!path.parent_path().empty())std::filesystem::create_directories(path.parent_path());
        temp=path;temp+=L"."+std::to_wstring(GetCurrentProcessId())+L"."+std::to_wstring(GetTickCount64())+L".tmp";
        {std::ofstream file(temp,std::ios::binary|std::ios::trunc);if(!file)throw std::runtime_error("Cannot create graph file");file.write(bytes.data(),static_cast<std::streamsize>(bytes.size()));file.flush();if(!file)throw std::runtime_error("Cannot write graph file");}
        if(!MoveFileExW(temp.c_str(),path.c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH))throw std::runtime_error("Cannot replace graph file");return true;
    }catch(const std::exception& e){if(!temp.empty()){std::error_code ignored;std::filesystem::remove(temp,ignored);}auto text=G::FromUtf8(e.what());error=text?*text:L"Graph file operation failed";return false;}
}
inline std::optional<G::Document> ReadFile(const std::filesystem::path& path,std::wstring& error){
    try {std::ifstream file(path,std::ios::binary|std::ios::ate);if(!file)throw std::runtime_error("Cannot open graph file");auto size=file.tellg();if(size<0||size>static_cast<std::streamoff>(G::MaxPayloadBytes))throw std::runtime_error("Graph file exceeds size limit");std::string bytes(static_cast<std::size_t>(size),'\0');file.seekg(0);file.read(bytes.data(),static_cast<std::streamsize>(bytes.size()));if(!file&&!bytes.empty())throw std::runtime_error("Cannot read graph file");return G::Decode(bytes,&error);}catch(const std::exception& e){auto text=G::FromUtf8(e.what());error=text?*text:L"Graph file operation failed";return std::nullopt;}
}
inline std::filesystem::path RecoveryPath(const State& s){wchar_t local[32768]{};DWORD n=GetEnvironmentVariableW(L"LOCALAPPDATA",local,32768);if(!n||n>=32768)return {};return std::filesystem::path(local)/L"CKWorldTools"/L"QuestGraph"/L"Recovery"/(s.history.current.questEditorId+L".ckquest");}
inline bool Recover(State& s){
    if(!Dirty(s))return true;auto path=RecoveryPath(s);if(path.empty()){Say(s,L"Recovery location is unavailable. Save the graph to a location you can write.");return false;}
    try {auto copy=s.history.current;if(s.propertiesDirty&&copy.nodes.size()>=G::MaxNodes){Say(s,L"Recovery cannot include pending fields at the graph's node limit. The draft must remain open for Save As.");return false;}if(s.propertiesDirty){auto& note=G::AddNode(copy,G::NodeKind::Note,0,-140);note.title=L"Recovered uncommitted inspector";note.text=L"Node "+std::to_wstring(s.primary)+L"\nTitle: "+Field(s,Title)+L"\nIndex: "+Field(s,Index)+L"\nBinding: "+Field(s,Binding)+L"\nText: "+Field(s,Text)+L"\nTarget: "+Field(s,Target);}
        std::wstring error;if(WriteFile(path,G::Encode(copy),error)){s.recovery=path;return true;}Say(s,L"Recovery could not be written: "+error);return false;
    }catch(...){Say(s,L"Recovery could not be written. Save the graph to another location.");return false;}
}
inline std::optional<std::filesystem::path> PickFile(State& s,bool save,bool block=false,const wchar_t* title=nullptr){
    wchar_t path[32768]{};auto initial=block?s.history.current.questEditorId+L"_block.ckquest":s.path.empty()?s.history.current.questEditorId+L".ckquest":s.path.wstring();wcsncpy_s(path,initial.c_str(),_TRUNCATE);
    OPENFILENAMEW ofn{sizeof(ofn)};ofn.hwndOwner=s.window;ofn.lpstrTitle=title;ofn.lpstrFilter=L"Quest graph (*.ckquest)\0*.ckquest\0All files\0*.*\0";ofn.lpstrFile=path;ofn.nMaxFile=32768;ofn.lpstrDefExt=L"ckquest";ofn.Flags=OFN_EXPLORER|OFN_PATHMUSTEXIST|OFN_NOCHANGEDIR|(save?OFN_OVERWRITEPROMPT:OFN_FILEMUSTEXIST);
    if(save?GetSaveFileNameW(&ofn):GetOpenFileNameW(&ofn))return std::filesystem::path(path);return std::nullopt;
}
inline bool ClipboardWrite(HWND owner,std::string_view bytes){auto text=G::FromUtf8(bytes);if(!text||text->size()>G::MaxPayloadBytes)return false;HGLOBAL memory=GlobalAlloc(GMEM_MOVEABLE,(text->size()+1)*sizeof(wchar_t));if(!memory)return false;void* p=GlobalLock(memory);if(!p){GlobalFree(memory);return false;}std::memcpy(p,text->c_str(),(text->size()+1)*sizeof(wchar_t));GlobalUnlock(memory);if(!OpenClipboard(owner)){GlobalFree(memory);return false;}bool ok=EmptyClipboard()&&SetClipboardData(CF_UNICODETEXT,memory);CloseClipboard();if(!ok)GlobalFree(memory);return ok;}
inline std::optional<std::wstring> ClipboardRead(HWND owner){if(!OpenClipboard(owner))return std::nullopt;auto h=GetClipboardData(CF_UNICODETEXT);auto bytes=h?GlobalSize(h):0;const auto* p=static_cast<const wchar_t*>(h?GlobalLock(h):nullptr);std::optional<std::wstring> result;if(p&&bytes>=2&&bytes<=(G::MaxPayloadBytes+1)*sizeof(wchar_t)){std::size_t n=0,cap=bytes/sizeof(wchar_t);while(n<cap&&p[n])++n;if(n<cap)result=std::wstring(p,n);}if(p)GlobalUnlock(h);CloseClipboard();return result;}

inline bool Number(std::wstring_view text,std::uint32_t maximum,std::uint32_t& value){if(text.empty())return false;std::uint64_t n=0;for(auto c:text){if(c<L'0'||c>L'9')return false;n=n*10+static_cast<unsigned>(c-L'0');if(n>maximum)return false;}value=static_cast<std::uint32_t>(n);return true;}
inline std::wstring TargetName(const G::Node& n){std::wstring name=std::wstring(G::Name(n.kind));if(n.kind==G::NodeKind::Stage||n.kind==G::NodeKind::Objective)name+=L" "+std::to_wstring(n.index);if(!n.title.empty())name+=L" — "+n.title;if(!n.binding.empty())name+=L" ("+n.binding+L")";return name;}
inline bool CompatibleTarget(G::ActionKind action,G::NodeKind kind){auto expected=G::Detail::TargetKind(action);return expected&&*expected==kind;}
inline void FillTargets(State& s,const G::Node* selected,std::uint32_t wanted,bool keepInvalid=true){HWND combo=GetDlgItem(s.window,Target);SendMessageW(combo,CB_RESETCONTENT,0,0);int row=static_cast<int>(SendMessageW(combo,CB_ADDSTRING,0,reinterpret_cast<LPARAM>(L"(choose target)")));SendMessageW(combo,CB_SETITEMDATA,row,0);int chosen=0;int pending=static_cast<int>(SendDlgItemMessageW(s.window,Action,CB_GETCURSEL,0,0));auto action=pending>=0&&pending<static_cast<int>(G::ActionKindCount)?static_cast<G::ActionKind>(pending):G::ActionKind::SetStage;
    if(selected)for(auto& node:s.history.current.nodes)if(node.id!=selected->id&&CompatibleTarget(action,node.kind)){auto text=TargetName(node);row=static_cast<int>(SendMessageW(combo,CB_ADDSTRING,0,reinterpret_cast<LPARAM>(text.c_str())));SendMessageW(combo,CB_SETITEMDATA,row,node.id);if(node.id==wanted)chosen=row;}
    if(wanted&&!chosen&&keepInvalid){auto* target=s.history.current.Find(wanted);auto text=target?L"Reselect incompatible target: "+TargetName(*target):std::wstring(L"Missing target — choose a replacement");row=static_cast<int>(SendMessageW(combo,CB_ADDSTRING,0,reinterpret_cast<LPARAM>(text.c_str())));SendMessageW(combo,CB_SETITEMDATA,row,wanted);chosen=row;}SendMessageW(combo,CB_SETCURSEL,chosen,0);
}
inline void FieldLabels(State& s,const G::Node* n){const wchar_t* binding=L"Papyrus property (if needed)",*text=L"Text / notes";bool enabled=n!=nullptr;if(n){if(n->kind==G::NodeKind::Condition){text=L"Boolean expression";binding=L"Not used for conditions";enabled=false;}else if(n->kind==G::NodeKind::Scene)binding=L"Scene property";else if(n->kind==G::NodeKind::Alias)binding=L"Native alias name";else if(n->kind==G::NodeKind::Dialogue)text=L"Dialogue line / notes";else if(n->kind==G::NodeKind::Action){int action=static_cast<int>(SendDlgItemMessageW(s.window,Action,CB_GETCURSEL,0,0));if(action==static_cast<int>(G::ActionKind::ForceAliasTo))binding=L"ObjectReference property";if(action==static_cast<int>(G::ActionKind::CustomFragment))text=L"Custom Papyrus fragment";EnableWindow(GetDlgItem(s.window,Target),action>=0&&action<static_cast<int>(G::ActionKindCount)&&G::Detail::TargetKind(static_cast<G::ActionKind>(action)).has_value());}}SetDlgItemTextW(s.window,LabelBinding,binding);SetDlgItemTextW(s.window,LabelText,text);EnableWindow(GetDlgItem(s.window,Binding),enabled);}
inline bool ApplyProperties(State& s){
    if(!s.propertiesDirty)return true;auto next=s.history.current;auto* n=next.Find(s.primary);if(!n)return false;
    std::uint32_t index=0,target=0;if(!Number(Field(s,Index),65535,index)){Say(s,L"The native index must be an integer between0and65535.");return false;}int targetRow=static_cast<int>(SendDlgItemMessageW(s.window,Target,CB_GETCURSEL,0,0));if(targetRow>=0){LRESULT value=SendDlgItemMessageW(s.window,Target,CB_GETITEMDATA,targetRow,0);if(value!=CB_ERR)target=static_cast<std::uint32_t>(value);}
    n->title=Field(s,Title);n->text=Field(s,Text);n->binding=Field(s,Binding);n->index=static_cast<std::uint16_t>(index);n->target=target;
    int action=static_cast<int>(SendDlgItemMessageW(s.window,Action,CB_GETCURSEL,0,0));if(action>=0&&action<static_cast<int>(G::ActionKindCount))n->action=static_cast<G::ActionKind>(action);
    n->entry=IsDlgButtonChecked(s.window,Entry)==BST_CHECKED;n->terminal=IsDlgButtonChecked(s.window,Terminal)==BST_CHECKED;
    Changed(s,std::move(next));s.propertiesDirty=false;Say(s,L"Graph properties updated. Native quest records still use CK's normal Apply / Compile / Save.");return true;
}
inline bool SaveDocument(State& s,bool choose=false){if(!ApplyProperties(s))return false;auto path=s.path;if(choose||path.empty()){auto selected=PickFile(s,true);if(!selected)return false;path=*selected;}std::wstring error;try {if(!WriteFile(path,G::Encode(s.history.current),error)){Say(s,error);return false;}}catch(const std::exception&){Say(s,L"The graph cannot be serialized. Review validation first.");return false;}s.path=path;s.saved=s.history.current;Say(s,L"Authoring graph saved. This does not replace CK's native record save.");Refresh(s);return true;}
inline bool MayReplace(State& s){if(!Dirty(s))return true;int answer=MessageBoxW(s.window,L"Save this authoring graph before continuing? Native CK records are separate.",L"Quest graph",MB_YESNOCANCEL|MB_ICONQUESTION);if(answer==IDCANCEL)return false;if(answer==IDYES)return SaveDocument(s);Recover(s);return true;}
inline void LoadDocument(State& s){if(!MayReplace(s))return;auto path=PickFile(s,false);if(!path)return;std::wstring error;auto doc=ReadFile(*path,error);if(!doc){Say(s,error);return;}if(!CKWTQuest::SameQuest(CKWTQuest::Card{CKWTQuest::CardKind::Stage,doc->questEditorId,0,{},{}},s.history.current.questEditorId)){Say(s,L"This graph belongs to another quest. Open that quest's workbench, or import a reusable block instead.");return;}s.history.Reset(std::move(*doc));s.saved=s.history.current;s.path=*path;s.selected.clear();s.primary=0;s.propertiesDirty=false;Refresh(s);Say(s,L"Graph opened. Native CK records have not been changed.");}
inline void FillProperties(State& s){s.filling=true;auto* n=s.history.current.Find(s.primary);SetDlgItemTextW(s.window,Title,n?n->title.c_str():L"");SetDlgItemTextW(s.window,Text,n?n->text.c_str():L"");SetDlgItemTextW(s.window,Binding,n?n->binding.c_str():L"");SetDlgItemTextW(s.window,Index,n?std::to_wstring(n->index).c_str():L"0");SendDlgItemMessageW(s.window,Action,CB_SETCURSEL,n?static_cast<int>(n->action):0,0);FillTargets(s,n,n?n->target:0);CheckDlgButton(s.window,Entry,n&&n->entry?BST_CHECKED:BST_UNCHECKED);CheckDlgButton(s.window,Terminal,n&&n->terminal?BST_CHECKED:BST_UNCHECKED);for(int id:{Title,Text,Binding,Index,Target,Action,Entry,Terminal,Apply,Native,Bind,Compile})EnableWindow(GetDlgItem(s.window,id),n!=nullptr);EnableWindow(GetDlgItem(s.window,Target),n&&n->kind==G::NodeKind::Action);FieldLabels(s,n);s.filling=false;s.propertiesDirty=false;}
inline void Refresh(State& s){
    if(!s.history.current.Find(s.primary)){s.primary=0;s.selected.clear();}
    FillProperties(s);s.diagnostics=G::Validate(s.history.current);HWND list=GetDlgItem(s.window,Issues);SendMessageW(list,LB_RESETCONTENT,0,0);
    for(const auto& d:s.diagnostics){std::wstring text=(d.severity==G::Severity::Error?L"Error":L"Review")+std::wstring(L" [")+std::to_wstring(d.node)+L"] "+d.message;SendMessageW(list,LB_ADDSTRING,0,reinterpret_cast<LPARAM>(text.c_str()));}
    if(s.diagnostics.empty())SendMessageW(list,LB_ADDSTRING,0,reinterpret_cast<LPARAM>(L"No graph validation issues."));
    std::wstring title=L"Quest Graph - "+s.history.current.questEditorId+(Dirty(s)?L" *":L"");SetWindowTextW(s.window,title.c_str());
    EnableWindow(GetDlgItem(s.window,Undo),!s.history.undo.empty());EnableWindow(GetDlgItem(s.window,Redo),!s.history.redo.empty());InvalidateRect(s.canvas,nullptr,FALSE);
}
inline void AddKind(State& s,G::NodeKind kind){if(!ApplyProperties(s))return;if(s.history.current.nodes.size()>=G::MaxNodes){Say(s,L"The graph reached its node limit.");return;}RECT r{};GetClientRect(s.canvas,&r);auto [x,y]=World(s,{r.right/2,r.bottom/2});auto next=s.history.current;auto& n=G::AddNode(next,kind,x,y);s.primary=n.id;s.selected={n.id};if(kind==G::NodeKind::Stage){std::set<unsigned> used;for(auto& item:next.nodes)if(item.kind==kind&&item.id!=n.id)used.insert(item.index);unsigned index=10;while(index<65535&&used.contains(index))++index;n.index=static_cast<std::uint16_t>(index);n.entry=std::none_of(next.nodes.begin(),next.nodes.end(),[&](auto& item){return item.id!=n.id&&item.entry;});}Changed(s,std::move(next));}

inline bool AddCardAt(State& s,const CKWTQuest::Card& card,std::optional<POINT> point={},bool attachSelection=true){
    if(!CKWTQuest::Valid(card)||!ApplyProperties(s))return false;
    if(card.kind!=CKWTQuest::CardKind::Reference&&!CKWTQuest::SameQuest(card,s.history.current.questEditorId)){Say(s,L"Quest-local cards must belong to this graph's quest.");return false;}
    auto next=s.history.current;std::uint32_t id=attachSelection?(point?HitNode(s,*point):s.primary):0;auto* destination=next.Find(id);
    if(card.kind!=CKWTQuest::CardKind::Reference&&destination&&destination->kind==G::NodeKind::Action){
        auto targetKind=card.kind==CKWTQuest::CardKind::Stage?G::NodeKind::Stage:G::NodeKind::Objective;
        auto found=std::find_if(next.nodes.begin(),next.nodes.end(),[&](auto& n){return n.kind==targetKind&&n.index==card.index;});
        std::uint32_t target{};
        if(found!=next.nodes.end())target=found->id;
        else {if(next.nodes.size()>=G::MaxNodes)return false;double x=destination->x+270,y=destination->y;auto& n=G::AddNode(next,targetKind,x,y);n.index=card.index;target=n.id;}
        next.Find(id)->target=target;G::AddEdge(next,target,id,G::EdgeKind::Data);
    }
    else if(card.kind==CKWTQuest::CardKind::Reference&&destination){if(destination->kind!=G::NodeKind::Alias&&destination->kind!=G::NodeKind::Condition&&destination->kind!=G::NodeKind::Action){Say(s,L"Drop references on aliases, conditions or actions, or on empty canvas to create an alias.");return false;}destination->reference=card;}
    else {
        auto kind=card.kind==CKWTQuest::CardKind::Reference?G::NodeKind::Alias:card.kind==CKWTQuest::CardKind::Stage?G::NodeKind::Stage:G::NodeKind::Objective;
        if(card.kind!=CKWTQuest::CardKind::Reference){auto found=std::find_if(next.nodes.begin(),next.nodes.end(),[&](auto& n){return n.kind==kind&&n.index==card.index;});if(found!=next.nodes.end()){s.primary=found->id;s.selected={s.primary};if(attachSelection)FocusNode(s,s.primary);Refresh(s);Say(s,L"Selected the existing graph node for that native card.");return true;}}
        if(next.nodes.size()>=G::MaxNodes)return false;POINT p=point.value_or(POINT{140,140});auto [x,y]=World(s,p);auto& n=G::AddNode(next,kind,x,y);id=n.id;n.index=card.index;
        if(card.kind==CKWTQuest::CardKind::Reference){n.reference=card;n.title=card.referenceDisplay;}
        if(kind==G::NodeKind::Stage)n.entry=std::none_of(next.nodes.begin(),next.nodes.end(),[&](auto& other){return other.id!=id&&other.entry;});
    }
    s.primary=id;s.selected={id};Changed(s,std::move(next));Say(s,L"Card attached to the graph. Use Native to open its CK page, then Bind at the native field.");return true;
}
inline void CopySelection(State& s){if(!ApplyProperties(s))return;if(s.selected.empty()){Say(s,L"Select nodes to copy. Drag a selection rectangle or Ctrl-click to select several.");return;}try {Say(s,ClipboardWrite(s.window,G::CopySelection(s.history.current,Selection(s)))?L"Selected nodes and internal connections copied.":L"The clipboard is unavailable.");}catch(...){Say(s,L"The selection cannot be copied.");}}
inline HWND OpenHub(State& s,bool show=true);
inline HWND OpenSequence(State& s,bool show=true);
inline HWND OpenBlock(State& s,std::string bytes,std::wstring label,bool show=true);
inline bool PasteText(State& s,std::wstring_view text){try {if(text.size()>G::MaxPayloadBytes){Say(s,L"Clipboard text exceeds the graph size limit.");return false;}if(auto card=CKWTQuest::Decode(text))return AddCardAt(s,*card);auto bytes=G::ToUtf8(text);std::wstring error;auto block=G::Decode(bytes,&error);if(!block||block->nodes.empty()){Say(s,error.empty()?L"No reusable graph block was found.":error);return false;}return OpenBlock(s,std::move(bytes),L"Clipboard block")!=nullptr;}catch(...){Say(s,L"Clipboard text is invalid or could not be read. The graph was not changed.");return false;}}
inline void PasteSelection(State& s){if(!ApplyProperties(s))return;auto text=ClipboardRead(s.window);if(!text){Say(s,L"The clipboard has no bounded Unicode text.");return;}PasteText(s,*text);}
inline void DeleteSelection(State& s){if(!ApplyProperties(s))return;auto next=s.history.current;if(s.selectedEdge&&*s.selectedEdge<next.edges.size())next.edges.erase(next.edges.begin()+static_cast<std::ptrdiff_t>(*s.selectedEdge));else G::RemoveNodes(next,Selection(s));s.primary=0;s.selected.clear();Changed(s,std::move(next));}
inline bool ConnectNodes(State& s,std::uint32_t from,std::uint32_t to){auto next=s.history.current;int choice=static_cast<int>(SendDlgItemMessageW(s.window,LinkKind,CB_GETCURSEL,0,0));auto kind=static_cast<G::EdgeKind>((std::clamp)(choice,0,3));if(!G::AddEdge(next,from,to,kind)){Say(s,L"Connection refused: choose compatible nodes and avoid duplicate links.");return false;}if(kind==G::EdgeKind::Data){auto* a=next.Find(from);auto* b=next.Find(to);if(a&&b&&b->kind==G::NodeKind::Action&&CompatibleTarget(b->action,a->kind))b->target=a->id;else if(a&&b&&a->kind==G::NodeKind::Action&&CompatibleTarget(a->action,b->kind))a->target=b->id;}Changed(s,std::move(next));Say(s,L"Link added. Action targets use the same named nodes as the target selector.");return true;}

inline HWND OpenOutline(State& s,bool show=true);
inline void TemplateMenu(State& s){HMENU menu=CreatePopupMenu();AppendMenuW(menu,MF_STRING,6,L"Build sequence from task list...");AppendMenuW(menu,MF_STRING,5,L"Build quest from outline...");AppendMenuW(menu,MF_SEPARATOR,0,nullptr);AppendMenuW(menu,MF_STRING,1,L"Insert metro journey example...");AppendMenuW(menu,MF_STRING,7,L"Instance selected block...");AppendMenuW(menu,MF_STRING,2,L"Save selection as reusable block...");AppendMenuW(menu,MF_STRING,3,L"Insert reusable block...");AppendMenuW(menu,MF_STRING,4,L"Open recovery snapshot...");POINT p{};GetCursorPos(&p);int choice=TrackPopupMenu(menu,TPM_RETURNCMD|TPM_NONOTIFY,p.x,p.y,0,s.window,nullptr);DestroyMenu(menu);if(!ApplyProperties(s))return;
    if(choice==5){OpenOutline(s);return;}
    if(choice==6){OpenSequence(s);return;}
    if(choice==1){OpenBlock(s,G::Encode(G::StationJourneyTemplate(s.history.current.questEditorId)),L"Metro journey example");return;}
    if(choice==7){if(s.selected.empty()){Say(s,L"Select the block's nodes first.");return;}OpenBlock(s,G::CopySelection(s.history.current,Selection(s)),L"Selected block");return;}
    if(choice==2){if(s.selected.empty()){Say(s,L"Select the block's nodes first.");return;}auto path=PickFile(s,true,true);if(path){std::wstring error;auto bytes=G::CopySelection(s.history.current,Selection(s));Say(s,WriteFile(*path,bytes,error)?L"Reusable block saved.":error);}}
    if(choice==3||choice==4){auto path=choice==4?std::optional<std::filesystem::path>(RecoveryPath(s)):PickFile(s,false,true);if(!path||path->empty())return;std::wstring error;auto doc=ReadFile(*path,error);if(!doc){Say(s,error);return;}
        if(choice==4){if(!CKWTQuest::SameQuest(CKWTQuest::Card{CKWTQuest::CardKind::Stage,doc->questEditorId,0,{},{}},s.history.current.questEditorId)){Say(s,L"Recovery belongs to another quest.");return;}s.primary=0;s.selected.clear();Changed(s,std::move(*doc));Say(s,L"Recovery restored with its original numbers and bindings as one undo step.");return;}
        OpenBlock(s,G::Encode(*doc),path->filename().wstring());}}

inline void PaintCanvas(State& s,HDC dc,RECT area){
    HBRUSH background=CreateSolidBrush(RGB(245,247,250));FillRect(dc,&area,background);DeleteObject(background);
    HPEN grid=CreatePen(PS_SOLID,1,RGB(228,232,237));auto oldPen=SelectObject(dc,grid);int step=(std::max)(8,static_cast<int>(32*s.zoom));for(int x=static_cast<int>(s.panX)%step;x<area.right;x+=step){MoveToEx(dc,x,0,nullptr);LineTo(dc,x,area.bottom);}for(int y=static_cast<int>(s.panY)%step;y<area.bottom;y+=step){MoveToEx(dc,0,y,nullptr);LineTo(dc,area.right,y);}SelectObject(dc,oldPen);DeleteObject(grid);
    SetBkMode(dc,TRANSPARENT);HFONT defaultFont=static_cast<HFONT>(GetStockObject(DEFAULT_GUI_FONT));LOGFONTW lf{};GetObjectW(defaultFont,sizeof(lf),&lf);lf.lfHeight=-static_cast<LONG>((std::max)(10.,13*s.zoom));HFONT font=CreateFontIndirectW(&lf);auto oldFont=SelectObject(dc,font);
    for(std::size_t i=0;i<s.history.current.edges.size();++i){const auto& edge=s.history.current.edges[i];auto* a=s.history.current.Find(edge.from);auto* b=s.history.current.Find(edge.to);if(!a||!b)continue;auto ra=NodeRect(s,*a),rb=NodeRect(s,*b);POINT from{ra.right,(ra.top+ra.bottom)/2},to{rb.left,(rb.top+rb.bottom)/2};int middle=(from.x+to.x)/2;HPEN pen=CreatePen(edge.kind==G::EdgeKind::Data?PS_DOT:PS_SOLID,s.selectedEdge==i?3:2,edge.kind==G::EdgeKind::True?RGB(30,130,80):edge.kind==G::EdgeKind::False?RGB(180,65,65):RGB(107,118,137));auto old=SelectObject(dc,pen);POINT points[]={from,{middle,from.y},{middle,to.y},to};Polyline(dc,points,4);MoveToEx(dc,to.x-7,to.y-4,nullptr);LineTo(dc,to.x,to.y);LineTo(dc,to.x-7,to.y+4);SelectObject(dc,old);DeleteObject(pen);if(edge.kind!=G::EdgeKind::Flow){RECT label{middle+3,(from.y+to.y)/2-15,middle+100,(from.y+to.y)/2+4};SetTextColor(dc,RGB(70,80,100));auto name=std::wstring(G::Name(edge.kind));DrawTextW(dc,name.c_str(),-1,&label,DT_SINGLELINE|DT_NOPREFIX);}}
    for(const auto& n:s.history.current.nodes){auto r=NodeRect(s,n);RECT intersection{};if(!IntersectRect(&intersection,&r,&area))continue;const bool selected=s.selected.contains(n.id),match=!s.search.empty()&&(Contains(n.title,s.search)||Contains(n.text,s.search)||Contains(n.binding,s.search)||Contains(std::to_wstring(n.index),s.search));HBRUSH fill=CreateSolidBrush(selected?RGB(226,237,253):RGB(255,255,255));HPEN pen=CreatePen(PS_SOLID,selected?3:match?3:1,selected?RGB(42,100,180):match?RGB(220,155,15):RGB(180,190,201));auto oldB=SelectObject(dc,fill),oldP=SelectObject(dc,pen);RoundRect(dc,r.left,r.top,r.right,r.bottom,9,9);SelectObject(dc,oldB);SelectObject(dc,oldP);DeleteObject(fill);DeleteObject(pen);RECT heading=r;heading.bottom=heading.top+static_cast<int>(26*s.zoom);InflateRect(&heading,-2,-2);HBRUSH bar=CreateSolidBrush(Color(n.kind));FillRect(dc,&heading,bar);DeleteObject(bar);SetTextColor(dc,RGB(255,255,255));heading.left+=5;std::wstring kind=std::wstring(G::Name(n.kind))+L"  #"+std::to_wstring(n.id)+(n.entry?L"  START":L"")+(n.terminal?L"  END":L"");DrawTextW(dc,kind.c_str(),-1,&heading,DT_SINGLELINE|DT_VCENTER|DT_END_ELLIPSIS|DT_NOPREFIX);RECT title{r.left+8,heading.bottom+5,r.right-8,heading.bottom+static_cast<int>(29*s.zoom)};SetTextColor(dc,RGB(25,37,55));auto name=n.title.empty()?std::wstring(G::Name(n.kind)):n.title;DrawTextW(dc,name.c_str(),-1,&title,DT_SINGLELINE|DT_END_ELLIPSIS|DT_NOPREFIX);RECT summary{r.left+8,title.bottom+2,r.right-8,r.bottom-6};SetTextColor(dc,RGB(83,96,115));auto text=Summary(n);DrawTextW(dc,text.c_str(),-1,&summary,DT_WORDBREAK|DT_END_ELLIPSIS|DT_NOPREFIX);HBRUSH port=CreateSolidBrush(Color(n.kind));oldB=SelectObject(dc,port);int y=(r.top+r.bottom)/2;Ellipse(dc,r.left-5,y-5,r.left+5,y+5);Ellipse(dc,r.right-5,y-5,r.right+5,y+5);SelectObject(dc,oldB);DeleteObject(port);}
    if(s.drag==State::Drag::Connect){if(auto* n=s.history.current.Find(s.connectFrom)){auto r=NodeRect(s,*n);MoveToEx(dc,r.right,(r.top+r.bottom)/2,nullptr);LineTo(dc,s.cursor.x,s.cursor.y);}}
    if(s.drag==State::Drag::Box){RECT box=s.box;box.left=(std::min)(s.origin.x,s.cursor.x);box.right=(std::max)(s.origin.x,s.cursor.x);box.top=(std::min)(s.origin.y,s.cursor.y);box.bottom=(std::max)(s.origin.y,s.cursor.y);DrawFocusRect(dc,&box);}
    if(s.history.current.nodes.empty()){RECT hint{30,35,area.right-30,area.bottom-20};SetTextColor(dc,RGB(86,101,123));DrawTextW(dc,L"Add a node, insert the metro journey example, or use Blocks... > Build quest from outline.\n\nDrag the right port to a node's left port to connect it.\nDrag native reference cards onto aliases, conditions or actions.\n\nMiddle-drag pans; mouse wheel zooms. Ctrl-click or box-select selects blocks.\n\nFlow arrows are an authoring plan. Use Fragment preview and CK's native Compile / Apply / Save to implement actions.",-1,&hint,DT_WORDBREAK|DT_NOPREFIX);}
    SelectObject(dc,oldFont);DeleteObject(font);
}

inline LRESULT CanvasBody(HWND h,UINT m,WPARAM w,LPARAM l){auto* s=Get(GetParent(h));if(!s)return DefWindowProcW(h,m,w,l);
    if(m==WM_ERASEBKGND)return 1;
    if(m==WM_PRINTCLIENT){RECT r{};GetClientRect(h,&r);PaintCanvas(*s,reinterpret_cast<HDC>(w),r);return 0;}
    if(m==WM_PAINT){PAINTSTRUCT ps{};HDC dc=BeginPaint(h,&ps);RECT r{};GetClientRect(h,&r);if(r.right>0&&r.bottom>0){HDC mem=CreateCompatibleDC(dc);HBITMAP bitmap=CreateCompatibleBitmap(dc,r.right,r.bottom);auto old=SelectObject(mem,bitmap);PaintCanvas(*s,mem,r);BitBlt(dc,0,0,r.right,r.bottom,mem,0,0,SRCCOPY);SelectObject(mem,old);DeleteObject(bitmap);DeleteDC(mem);}EndPaint(h,&ps);return 0;}
    if(m==WM_MOUSEWHEEL){POINT p{GET_X_LPARAM(l),GET_Y_LPARAM(l)};ScreenToClient(h,&p);auto at=World(*s,p);s->zoom=(std::clamp)(s->zoom*(GET_WHEEL_DELTA_WPARAM(w)>0?1.12:1/1.12),.35,2.5);s->panX=p.x-at.first*s->zoom;s->panY=p.y-at.second*s->zoom;InvalidateRect(h,nullptr,FALSE);return 0;}
    if(m==WM_MBUTTONDOWN){SetFocus(h);SetCapture(h);s->drag=State::Drag::Pan;s->last={GET_X_LPARAM(l),GET_Y_LPARAM(l)};return 0;}
    if(m==WM_LBUTTONDOWN){if(!ApplyProperties(*s))return 0;SetFocus(h);POINT p{GET_X_LPARAM(l),GET_Y_LPARAM(l)};s->last=s->origin=s->cursor=p;s->selectedEdge.reset();auto id=HitNode(*s,p);
        if(id&&Pin(*s,id,p,true)){s->drag=State::Drag::Connect;s->connectFrom=id;}
        else if(id){if(GetKeyState(VK_CONTROL)<0){if(s->selected.contains(id))s->selected.erase(id);else s->selected.insert(id);}else if(!s->selected.contains(id))s->selected={id};s->primary=s->selected.contains(id)?id:(s->selected.empty()?0:*s->selected.begin());s->beforeDrag=s->history.current;s->drag=State::Drag::Nodes;}
        else {if(GetKeyState(VK_CONTROL)>=0)s->selected.clear();s->primary=0;s->drag=State::Drag::Box;}
        SetCapture(h);FillProperties(*s);InvalidateRect(h,nullptr,FALSE);return 0;}
    if(m==WM_MOUSEMOVE&&s->drag!=State::Drag::None){POINT p{GET_X_LPARAM(l),GET_Y_LPARAM(l)};if(s->drag==State::Drag::Pan){s->panX+=p.x-s->last.x;s->panY+=p.y-s->last.y;}if(s->drag==State::Drag::Nodes){auto dx=(p.x-s->origin.x)/s->zoom,dy=(p.y-s->origin.y)/s->zoom;for(auto id:s->selected){auto* n=s->history.current.Find(id);auto* before=s->beforeDrag.Find(id);if(n&&before){n->x=before->x+dx;n->y=before->y+dy;}}}s->last=s->cursor=p;InvalidateRect(h,nullptr,FALSE);return 0;}
    if(m==WM_LBUTTONUP||m==WM_MBUTTONUP){POINT p{GET_X_LPARAM(l),GET_Y_LPARAM(l)};auto drag=s->drag;s->drag=State::Drag::None;if(GetCapture()==h)ReleaseCapture();
        if(drag==State::Drag::Nodes){auto after=s->history.current;s->history.current=std::move(s->beforeDrag);Changed(*s,std::move(after));}
        if(drag==State::Drag::Connect){auto target=HitNode(*s,p);if(target)ConnectNodes(*s,s->connectFrom,target);else Say(*s,L"Drop the link on a compatible node.");}
        if(drag==State::Drag::Box){RECT box{(std::min)(s->origin.x,p.x),(std::min)(s->origin.y,p.y),(std::max)(s->origin.x,p.x),(std::max)(s->origin.y,p.y)};for(auto& node:s->history.current.nodes){RECT overlap{},nr=NodeRect(*s,node);if(IntersectRect(&overlap,&box,&nr))s->selected.insert(node.id);}s->primary=s->selected.empty()?0:*s->selected.begin();FillProperties(*s);}InvalidateRect(h,nullptr,FALSE);return 0;}
    if(m==WM_CAPTURECHANGED&&s->drag!=State::Drag::None){if(s->drag==State::Drag::Nodes)s->history.current=std::move(s->beforeDrag);s->drag=State::Drag::None;Refresh(*s);return 0;}
    if(m==WM_LBUTTONDBLCLK){auto id=HitNode(*s,{GET_X_LPARAM(l),GET_Y_LPARAM(l)});if(id){s->primary=id;Refresh(*s);SendMessageW(s->window,WM_COMMAND,Native,0);}return 0;}
    if(m==WM_KEYDOWN){bool ctrl=GetKeyState(VK_CONTROL)<0;if(ctrl){int command=w=='K'?Advanced:w=='C'?Copy:w=='V'?Paste:w=='Z'?Undo:w=='Y'?Redo:w=='S'?Save:0;if(command){SendMessageW(s->window,WM_COMMAND,command,0);return 0;}if(w=='A'){s->selected.clear();for(auto& n:s->history.current.nodes)s->selected.insert(n.id);s->primary=s->selected.empty()?0:*s->selected.begin();Refresh(*s);return 0;}if(w=='F'){SetFocus(GetDlgItem(s->window,Search));return 0;}}
        if(w==VK_DELETE){DeleteSelection(*s);return 0;}if(w==VK_ESCAPE){if(s->drag==State::Drag::Nodes)s->history.current=std::move(s->beforeDrag);s->drag=State::Drag::None;if(GetCapture()==h)ReleaseCapture();Refresh(*s);return 0;}}
    if(m==WM_GETDLGCODE)return DLGC_WANTARROWS|DLGC_WANTCHARS;
    return DefWindowProcW(h,m,w,l);
}
inline LRESULT CALLBACK CanvasProc(HWND h,UINT m,WPARAM w,LPARAM l){try{return CanvasBody(h,m,w,l);}catch(...){if(auto* s=Get(GetParent(h)))Say(*s,L"The graph operation was refused. Save your current draft before continuing.");return 0;}}

// These reviews hold immutable authoring snapshots. Every native read/import
// reacquires the registered graph and its generation after native callbacks.
inline std::size_t AddCards(HWND,const std::vector<CKWTQuest::Card>&);
inline LRESULT CALLBACK ReviewKeys(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR){
    if(m==WM_KEYDOWN){HWND parent=GetParent(h);if(w==VK_TAB){auto next=GetNextDlgTabItem(parent,h,GetKeyState(VK_SHIFT)<0);if(next)SetFocus(next);return 0;}if(w==VK_ESCAPE){SendMessageW(parent,WM_CLOSE,0,0);return 0;}}
    if(m==WM_NCDESTROY)RemoveWindowSubclass(h,ReviewKeys,id);
    return DefSubclassProc(h,m,w,l);
}
inline HWND ReviewChild(HWND owner,const wchar_t* cls,const wchar_t* text,DWORD style,int id){
    auto child=CreateWindowExW(0,cls,text,WS_CHILD|WS_VISIBLE|style,0,0,0,0,owner,reinterpret_cast<HMENU>(static_cast<UINT_PTR>(id)),nullptr,nullptr);
    SendMessageW(child,WM_SETFONT,reinterpret_cast<WPARAM>(GetStockObject(DEFAULT_GUI_FONT)),TRUE);
    if(style&WS_TABSTOP)SetWindowSubclass(child,ReviewKeys,0x515256,0);
    return child;
}
inline void InitialReviewLayout(HWND window){RECT client{};GetClientRect(window,&client);SendMessageW(window,WM_SIZE,0,MAKELPARAM(client.right,client.bottom));}
struct NativeReview {
    HWND window{},graph{};std::uint64_t generation{};bool managed{};
    G::Document document;CKWTQuestReconcile::Snapshot snapshot;CKWTQuestReconcile::Result result;
};
inline constexpr wchar_t NativeReviewClass[]=L"CKWT.QuestGraph.NativeReview.1";
inline State* ReviewGraph(HWND graph,std::uint64_t generation){auto* live=Get(graph);return live&&live->generation==generation?live:nullptr;}
inline bool RefreshNativeReview(NativeReview& review,bool import){
    const HWND window=review.window,graph=review.graph;const auto generation=review.generation;
    auto stillOpen=[&](){return IsWindow(window)&&GetWindowLongPtrW(window,GWLP_USERDATA)==reinterpret_cast<LONG_PTR>(&review);};
    auto fail=[&](const std::wstring& message){if(stillOpen())SetDlgItemTextW(window,4,message.c_str());return false;};
    auto* live=ReviewGraph(graph,generation);
    if(!live)return fail(L"The source graph has closed. Open a new comparison from the current graph.");
    if(!ApplyProperties(*live))return fail(L"Correct or preserve the current graph fields before comparing.");
    auto callback=live->callbacks.readNativePage;
    if(!callback)return fail(L"Native comparison is unavailable for this detached draft.");
    std::wstring error;auto snapshot=callback(error);
    if(!stillOpen())return false;
    live=ReviewGraph(graph,generation);
    if(!live)return fail(L"The graph closed while reading CK; this report was not refreshed.");
    if(!snapshot)return fail(error.empty()?L"Open the native Quest Stages or Quest Objectives page, then refresh.":error);
    auto result=CKWTQuestReconcile::Compare(live->history.current,*snapshot);
    if(!result.ok)return fail(result.error);
    std::size_t imported{};
    if(import&&!result.missingCards.empty()){
        imported=AddCards(graph,result.missingCards);
        if(!stillOpen())return false;
        live=ReviewGraph(graph,generation);
        if(!live)return fail(L"The graph closed during import.");
        result=CKWTQuestReconcile::Compare(live->history.current,*snapshot);
        if(!result.ok)return fail(result.error);
    }
    review.document=live->history.current;review.snapshot=std::move(*snapshot);review.result=std::move(result);
    SendDlgItemMessageW(review.window,1,LB_RESETCONTENT,0,0);
    for(const auto& item:review.result.items){
        std::wstring text=std::to_wstring(item.index)+L" — ";
        using P=CKWTQuestReconcile::Presence;
        text+=item.presence==P::Matched?L"Index present in graph and current native page":item.presence==P::GraphOnly?L"Graph draft: index absent from current native page":L"Native row: no graph node";
        SendDlgItemMessageW(review.window,1,LB_ADDSTRING,0,reinterpret_cast<LPARAM>(text.c_str()));
    }
    const bool stages=review.snapshot.kind==CKWTQuest::CardKind::Stage;
    auto summary=review.snapshot.questEditorId+(stages?L" — Quest Stages":L" — Quest Objectives")+L" snapshot. Matched "+std::to_wstring(review.result.matched)+L", graph only "+std::to_wstring(review.result.graphOnly)+L", native only "+std::to_wstring(review.result.nativeOnly)+L".";
    SetDlgItemTextW(review.window,5,summary.c_str());
    std::wstring message=import?L"Imported "+std::to_wstring(imported)+L" missing native rows. ":L"";
    message+=L"Indices establish presence only, not record identity. This comparison never deletes, renumbers or writes native records. Refresh after changes; double-click a graph row to focus it.";
    SetDlgItemTextW(review.window,4,message.c_str());return true;
}
inline LRESULT NativeReviewBody(HWND h,UINT m,WPARAM w,LPARAM l){
    auto* p=reinterpret_cast<NativeReview*>(GetWindowLongPtrW(h,GWLP_USERDATA));
    if(m==WM_NCCREATE){p=static_cast<NativeReview*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);p->window=h;SetWindowLongPtrW(h,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(p));}
    if(!p)return DefWindowProcW(h,m,w,l);
    if(m==WM_CREATE){ReviewChild(h,L"STATIC",L"Current native page comparison",SS_LEFT,5);ReviewChild(h,L"LISTBOX",L"",WS_BORDER|WS_VSCROLL|WS_HSCROLL|LBS_NOTIFY|LBS_NOINTEGRALHEIGHT|WS_TABSTOP,1);ReviewChild(h,L"BUTTON",L"Refresh current CK page",BS_PUSHBUTTON|WS_TABSTOP,2);ReviewChild(h,L"BUTTON",L"Import missing native rows",BS_PUSHBUTTON|WS_TABSTOP,3);ReviewChild(h,L"STATIC",L"",SS_LEFT,4);InitialReviewLayout(h);return 0;}
    if(m==WM_SIZE){int width=LOWORD(l),height=HIWORD(l);MoveWindow(GetDlgItem(h,5),12,10,width-24,40,TRUE);MoveWindow(GetDlgItem(h,1),12,54,width-24,(std::max)(80,height-174),TRUE);MoveWindow(GetDlgItem(h,2),12,height-111,190,28,TRUE);MoveWindow(GetDlgItem(h,3),212,height-111,220,28,TRUE);MoveWindow(GetDlgItem(h,4),12,height-75,width-24,68,TRUE);return 0;}
    if(m==WM_GETMINMAXINFO){reinterpret_cast<MINMAXINFO*>(l)->ptMinTrackSize={740,500};return 0;}
    if(m==WM_COMMAND){const int id=LOWORD(w);if(id==2||id==3){RefreshNativeReview(*p,id==3);return 0;}if(id==1&&HIWORD(w)==LBN_DBLCLK){
        auto* live=ReviewGraph(p->graph,p->generation);if(!live||live->propertiesDirty||live->history.current!=p->document){SetDlgItemTextW(h,4,L"The graph changed. Refresh this comparison before navigating its rows.");return 0;}
        auto selected=SendDlgItemMessageW(h,1,LB_GETCURSEL,0,0);
        if(selected>=0&&static_cast<std::size_t>(selected)<p->result.items.size()){auto node=p->result.items[static_cast<std::size_t>(selected)].node;if(node){FocusNode(*live,node);Refresh(*live);SetForegroundWindow(live->window);}}
        return 0;}}
    if(m==WM_CLOSE){DestroyWindow(h);return 0;}
    if(m==WM_NCDESTROY){SetWindowLongPtrW(h,GWLP_USERDATA,0);if(p->managed)delete p;}
    return DefWindowProcW(h,m,w,l);
}
inline LRESULT CALLBACK NativeReviewProc(HWND h,UINT m,WPARAM w,LPARAM l){try{return NativeReviewBody(h,m,w,l);}catch(...){SetDlgItemTextW(h,4,L"Comparison could not complete. Your graph and native records were preserved.");return m==WM_NCCREATE?FALSE:m==WM_CREATE?-1:0;}}
inline HWND OpenNativeReview(State& s,bool show=true){
    if(!ApplyProperties(s))return nullptr;
    WNDCLASSEXW cls{sizeof(cls)};cls.hInstance=s.module;cls.lpfnWndProc=NativeReviewProc;cls.lpszClassName=NativeReviewClass;cls.hCursor=LoadCursorW(nullptr,IDC_ARROW);cls.hbrBackground=reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1);
    if(!RegisterClassExW(&cls)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return nullptr;
    auto p=std::make_unique<NativeReview>();p->graph=s.window;p->generation=s.generation;
    auto window=CreateWindowExW(WS_EX_CONTROLPARENT,NativeReviewClass,L"Quest graph / native page comparison",WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,870,600,s.window,nullptr,s.module,p.get());
    if(!window)return nullptr;p->managed=true;auto* raw=p.release();RefreshNativeReview(*raw,false);if(!IsWindow(window))return nullptr;if(show)ShowWindow(window,SW_SHOWNORMAL);return window;
}

// Outline builder and native build checklist. Both re-read the registered live
// graph (window + generation) for every action, like the native comparison.
// Titles and outlines are Unicode; the stock ANSI fixed font cannot show them.
// One shared font for the process lifetime, created on first use.
inline HFONT TextFont(){static const HFONT font=CreateFontW(-13,0,0,0,FW_NORMAL,FALSE,FALSE,FALSE,DEFAULT_CHARSET,OUT_DEFAULT_PRECIS,CLIP_DEFAULT_PRECIS,CLEARTYPE_QUALITY,FIXED_PITCH|FF_MODERN,L"Consolas");return font?font:static_cast<HFONT>(GetStockObject(DEFAULT_GUI_FONT));}
struct OutlineBuilder {HWND window{},graph{};std::uint64_t generation{};bool managed{};};
inline constexpr wchar_t OutlineClass[]=L"CKWT.QuestGraph.Outline.1";
enum OutlineControl:int {OutlineText=1,OutlineCheck,OutlineApply,OutlineInsertExample,OutlineReport,OutlineHeading,OutlineClose,OutlineLoad,OutlineSave};
inline bool OutlineFile(HWND window,bool save,const std::filesystem::path& chosen={}){
    auto path=chosen;
    if(path.empty()){
        wchar_t buffer[32768]{};OPENFILENAMEW dialog{sizeof(dialog)};dialog.hwndOwner=window;dialog.lpstrFilter=L"UTF-8 outline (*.txt)\0*.txt\0All files\0*.*\0";dialog.lpstrFile=buffer;dialog.nMaxFile=32768;dialog.lpstrDefExt=L"txt";dialog.Flags=OFN_EXPLORER|OFN_NOCHANGEDIR|OFN_PATHMUSTEXIST|(save?OFN_OVERWRITEPROMPT:OFN_FILEMUSTEXIST);
        if(!(save?GetSaveFileNameW(&dialog):GetOpenFileNameW(&dialog)))return false;path=buffer;
    }
    try{
        if(save){std::wstring error;auto text=TextOf(GetDlgItem(window,OutlineText),static_cast<int>(CKWTQuestBuildout::MaxOutlineCharacters));if(!WriteFile(path,G::ToUtf8(text),error)){SetDlgItemTextW(window,OutlineReport,error.c_str());return false;}}
        else {auto text=CKWTQuestAuthoring::ReadText(path);SetDlgItemTextW(window,OutlineText,text.c_str());}
        SetDlgItemTextW(window,OutlineReport,save?L"Outline saved as UTF-8. The graph has not changed.":L"Outline loaded. Choose Check to review it, then Apply to graph.");return true;
    }catch(...){SetDlgItemTextW(window,OutlineReport,L"Could not read or write this UTF-8 outline. Existing graph data was preserved.");return false;}
}
inline void RememberOutline(const OutlineBuilder& builder){
    if(auto* live=ReviewGraph(builder.graph,builder.generation))try{live->outline=TextOf(GetDlgItem(builder.window,OutlineText),static_cast<int>(CKWTQuestBuildout::MaxOutlineCharacters));}catch(...){}
}
inline bool RunOutline(OutlineBuilder& builder,bool apply){
    const HWND window=builder.window;
    auto report=[&](const std::wstring& text){SetDlgItemTextW(window,OutlineReport,text.c_str());};
    auto* live=ReviewGraph(builder.graph,builder.generation);
    if(!live){report(L"The source graph has closed. Reopen the outline builder from the current graph.");return false;}
    if(!ApplyProperties(*live)){report(L"Correct or preserve the graph inspector fields before using the outline.");return false;}
    std::wstring text;
    try{text=TextOf(GetDlgItem(window,OutlineText),static_cast<int>(CKWTQuestBuildout::MaxOutlineCharacters));}catch(...){report(L"The outline exceeds 256 KiB.");return false;}
    live->outline=text;
    auto result=CKWTQuestBuildout::BuildOutline(live->history.current,text);
    auto summary=CKWTQuestBuildout::Describe(result);
    if(result.ok&&apply){
        if(result.document==live->history.current)summary=L"Nothing to apply: every outline line already exists in the graph.\r\n"+summary;
        else {
            live->selected={result.created.begin(),result.created.end()};live->primary=result.created.empty()?0:result.created.front();
            Changed(*live,std::move(result.document));Say(*live,L"Outline applied as one graph undo step. Native CK records are unchanged.");
            summary=L"Applied. "+summary;
        }
    }
    report(summary);return result.ok;
}
inline LRESULT OutlineBody(HWND h,UINT m,WPARAM w,LPARAM l){
    auto* p=reinterpret_cast<OutlineBuilder*>(GetWindowLongPtrW(h,GWLP_USERDATA));
    if(m==WM_NCCREATE){p=static_cast<OutlineBuilder*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);p->window=h;SetWindowLongPtrW(h,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(p));}
    if(!p)return DefWindowProcW(h,m,w,l);
    if(m==WM_CREATE){
        ReviewChild(h,L"STATIC",L"Describe the quest one directive per line. Check previews the result; Apply creates or reuses graph nodes as one undo step and arranges the new cards. Native CK records are never changed.",SS_LEFT,OutlineHeading);
        auto* live=ReviewGraph(p->graph,p->generation);
        const std::wstring initial=live&&!live->outline.empty()?live->outline:std::wstring(CKWTQuestBuildout::OutlineExample);
        auto edit=ReviewChild(h,L"EDIT",L"",WS_BORDER|WS_TABSTOP|ES_MULTILINE|ES_AUTOVSCROLL|ES_AUTOHSCROLL|ES_WANTRETURN|WS_VSCROLL|WS_HSCROLL,OutlineText);
        SendMessageW(edit,EM_LIMITTEXT,CKWTQuestBuildout::MaxOutlineCharacters,0);SendMessageW(edit,WM_SETFONT,reinterpret_cast<WPARAM>(TextFont()),TRUE);SetWindowTextW(edit,initial.c_str());
        for(auto pair:{std::pair{OutlineCheck,L"Check"},{OutlineApply,L"Apply to graph"},{OutlineInsertExample,L"Replace with example"},{OutlineLoad,L"Load outline..."},{OutlineSave,L"Save outline..."},{OutlineClose,L"Close"}})ReviewChild(h,L"BUTTON",pair.second,BS_PUSHBUTTON|WS_TABSTOP,pair.first);
        auto report=ReviewChild(h,L"EDIT",CKWTQuestBuildout::OutlineSyntax,WS_BORDER|ES_READONLY|ES_MULTILINE|ES_AUTOVSCROLL|WS_VSCROLL|WS_TABSTOP,OutlineReport);
        SendMessageW(report,WM_SETFONT,reinterpret_cast<WPARAM>(TextFont()),TRUE);
        InitialReviewLayout(h);return 0;
    }
    if(m==WM_SIZE){
        int width=LOWORD(l),height=HIWORD(l),text=(std::max)(140,(height-150)*11/20);
        auto move=[&](int id,int x,int y,int cx,int cy){MoveWindow(GetDlgItem(h,id),x,y,(std::max)(0,cx),(std::max)(0,cy),TRUE);};
        move(OutlineHeading,12,10,width-24,34);move(OutlineText,12,48,width-24,text);
        const int buttons=48+text+8;move(OutlineCheck,12,buttons,80,28);move(OutlineApply,100,buttons,120,28);move(OutlineInsertExample,228,buttons,150,28);move(OutlineLoad,386,buttons,108,28);move(OutlineSave,502,buttons,108,28);move(OutlineClose,width-112,buttons,100,28);
        move(OutlineReport,12,buttons+36,width-24,height-buttons-46);return 0;
    }
    if(m==WM_GETMINMAXINFO){reinterpret_cast<MINMAXINFO*>(l)->ptMinTrackSize={760,560};return 0;}
    if(m==WM_COMMAND){switch(LOWORD(w)){
        case OutlineCheck:RunOutline(*p,false);return 0;
        case OutlineApply:RunOutline(*p,true);return 0;
        case OutlineLoad:OutlineFile(h,false);return 0;
        case OutlineSave:OutlineFile(h,true);return 0;
        case OutlineInsertExample:SetDlgItemTextW(h,OutlineText,CKWTQuestBuildout::OutlineExample);SetDlgItemTextW(h,OutlineReport,CKWTQuestBuildout::OutlineSyntax);return 0;
        case OutlineClose:DestroyWindow(h);return 0;}}
    if(m==WM_CLOSE){DestroyWindow(h);return 0;}
    if(m==WM_DESTROY){RememberOutline(*p);return 0;}
    if(m==WM_NCDESTROY){SetWindowLongPtrW(h,GWLP_USERDATA,0);if(p->managed)delete p;}
    return DefWindowProcW(h,m,w,l);
}
inline LRESULT CALLBACK OutlineProc(HWND h,UINT m,WPARAM w,LPARAM l){try{return OutlineBody(h,m,w,l);}catch(...){SetDlgItemTextW(h,OutlineReport,L"The outline could not be processed. Your graph was preserved.");return m==WM_NCCREATE?FALSE:m==WM_CREATE?-1:0;}}
inline HWND OpenOutline(State& s,bool show){
    if(!ApplyProperties(s))return nullptr;
    WNDCLASSEXW cls{sizeof(cls)};cls.hInstance=s.module;cls.lpfnWndProc=OutlineProc;cls.lpszClassName=OutlineClass;cls.hCursor=LoadCursorW(nullptr,IDC_ARROW);cls.hbrBackground=reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1);
    if(!RegisterClassExW(&cls)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return nullptr;
    auto p=std::make_unique<OutlineBuilder>();p->graph=s.window;p->generation=s.generation;
    auto title=L"Build quest from outline - "+s.history.current.questEditorId;
    auto window=CreateWindowExW(WS_EX_CONTROLPARENT,OutlineClass,title.c_str(),WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,980,760,s.window,nullptr,s.module,p.get());
    if(!window)return nullptr;p->managed=true;p.release();if(show)ShowWindow(window,SW_SHOWNORMAL);return window;
}

struct ChecklistReview {HWND window{},graph{};std::uint64_t generation{};bool managed{};std::wstring questId,text;};
inline constexpr wchar_t ChecklistClass[]=L"CKWT.QuestGraph.Checklist.1";
enum ChecklistControl:int {ChecklistText=1,ChecklistRefresh,ChecklistCopy,ChecklistSave,ChecklistStatus,ChecklistHeading};
inline bool RefreshChecklist(ChecklistReview& review){
    auto* live=ReviewGraph(review.graph,review.generation);
    if(!live){SetDlgItemTextW(review.window,ChecklistStatus,L"The source graph has closed. Reopen the checklist from the current graph.");return false;}
    if(!ApplyProperties(*live)){SetDlgItemTextW(review.window,ChecklistStatus,L"Correct or preserve the graph inspector fields before generating the checklist.");return false;}
    review.questId=live->history.current.questEditorId;review.text=CKWTQuestBuildout::Checklist(live->history.current);
    SetDlgItemTextW(review.window,ChecklistText,review.text.c_str());
    SetDlgItemTextW(review.window,ChecklistStatus,L"Generated from the current graph. Refresh after graph edits; the checklist never reads or writes native CK records.");return true;
}
inline bool SaveChecklist(ChecklistReview& review,const std::filesystem::path& chosen={}){
    auto path=chosen;
    if(path.empty()){
        wchar_t buffer[32768]{};auto initial=review.questId+L"_build_checklist.txt";wcsncpy_s(buffer,initial.c_str(),_TRUNCATE);
        OPENFILENAMEW ofn{sizeof(ofn)};ofn.hwndOwner=review.window;ofn.lpstrFilter=L"Text (*.txt)\0*.txt\0All files\0*.*\0";ofn.lpstrFile=buffer;ofn.nMaxFile=32768;ofn.lpstrDefExt=L"txt";ofn.Flags=OFN_EXPLORER|OFN_PATHMUSTEXIST|OFN_NOCHANGEDIR|OFN_OVERWRITEPROMPT;
        if(!GetSaveFileNameW(&ofn))return false;path=buffer;
    }
    std::wstring error;bool saved=false;
    try{saved=WriteFile(path,"\xEF\xBB\xBF"+G::ToUtf8(review.text),error);}catch(...){error=L"The checklist could not be encoded.";}
    SetDlgItemTextW(review.window,ChecklistStatus,saved?(L"Checklist saved: "+path.wstring()).c_str():error.c_str());return saved;
}
inline LRESULT ChecklistBody(HWND h,UINT m,WPARAM w,LPARAM l){
    auto* p=reinterpret_cast<ChecklistReview*>(GetWindowLongPtrW(h,GWLP_USERDATA));
    if(m==WM_NCCREATE){p=static_cast<ChecklistReview*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);p->window=h;SetWindowLongPtrW(h,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(p));}
    if(!p)return DefWindowProcW(h,m,w,l);
    if(m==WM_CREATE){
        ReviewChild(h,L"STATIC",L"Everything to create, paste and assign in Creation Kit for this quest, in working order. CK remains the source of truth.",SS_LEFT,ChecklistHeading);
        auto edit=ReviewChild(h,L"EDIT",L"",WS_BORDER|WS_TABSTOP|ES_READONLY|ES_MULTILINE|ES_AUTOVSCROLL|WS_VSCROLL|WS_HSCROLL,ChecklistText);
        SendMessageW(edit,EM_LIMITTEXT,CKWTQuestBuildout::MaxChecklistCharacters+65536,0);SendMessageW(edit,WM_SETFONT,reinterpret_cast<WPARAM>(TextFont()),TRUE);
        for(auto pair:{std::pair{ChecklistRefresh,L"Refresh"},{ChecklistCopy,L"Copy all"},{ChecklistSave,L"Save as text..."}})ReviewChild(h,L"BUTTON",pair.second,BS_PUSHBUTTON|WS_TABSTOP,pair.first);
        ReviewChild(h,L"STATIC",L"",SS_LEFT,ChecklistStatus);InitialReviewLayout(h);return 0;
    }
    if(m==WM_SIZE){
        int width=LOWORD(l),height=HIWORD(l);auto move=[&](int id,int x,int y,int cx,int cy){MoveWindow(GetDlgItem(h,id),x,y,(std::max)(0,cx),(std::max)(0,cy),TRUE);};
        move(ChecklistHeading,12,10,width-24,20);move(ChecklistText,12,34,width-24,height-120);
        move(ChecklistRefresh,12,height-78,110,28);move(ChecklistCopy,132,height-78,110,28);move(ChecklistSave,252,height-78,140,28);move(ChecklistStatus,12,height-42,width-24,36);return 0;
    }
    if(m==WM_GETMINMAXINFO){reinterpret_cast<MINMAXINFO*>(l)->ptMinTrackSize={760,520};return 0;}
    if(m==WM_COMMAND){switch(LOWORD(w)){
        case ChecklistRefresh:RefreshChecklist(*p);return 0;
        case ChecklistCopy:SetDlgItemTextW(h,ChecklistStatus,ClipboardWrite(h,G::ToUtf8(p->text))?L"Checklist copied to the clipboard.":L"The clipboard is unavailable.");return 0;
        case ChecklistSave:SaveChecklist(*p);return 0;}}
    if(m==WM_CLOSE){DestroyWindow(h);return 0;}
    if(m==WM_NCDESTROY){SetWindowLongPtrW(h,GWLP_USERDATA,0);if(p->managed)delete p;}
    return DefWindowProcW(h,m,w,l);
}
inline LRESULT CALLBACK ChecklistProc(HWND h,UINT m,WPARAM w,LPARAM l){try{return ChecklistBody(h,m,w,l);}catch(...){SetDlgItemTextW(h,ChecklistStatus,L"The checklist could not be generated. Your graph was preserved.");return m==WM_NCCREATE?FALSE:m==WM_CREATE?-1:0;}}
inline HWND OpenChecklist(State& s,bool show=true){
    if(!ApplyProperties(s))return nullptr;
    WNDCLASSEXW cls{sizeof(cls)};cls.hInstance=s.module;cls.lpfnWndProc=ChecklistProc;cls.lpszClassName=ChecklistClass;cls.hCursor=LoadCursorW(nullptr,IDC_ARROW);cls.hbrBackground=reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1);
    if(!RegisterClassExW(&cls)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return nullptr;
    auto p=std::make_unique<ChecklistReview>();p->graph=s.window;p->generation=s.generation;
    auto title=L"Native build checklist - "+s.history.current.questEditorId;
    auto window=CreateWindowExW(WS_EX_CONTROLPARENT,ChecklistClass,title.c_str(),WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,1000,800,s.window,nullptr,s.module,p.get());
    if(!window)return nullptr;p->managed=true;auto* raw=p.release();RefreshChecklist(*raw);if(!IsWindow(window))return nullptr;if(show)ShowWindow(window,SW_SHOWNORMAL);return window;
}

struct ToolSnapshot {HWND graph{};std::uint64_t generation{};G::Document document;};
using ToolApply=std::function<bool(const G::Document&,std::wstring&)>;
using ToolFocus=std::function<bool(std::uint32_t,std::wstring&)>;
struct ToolCallbacks {ToolApply apply;ToolFocus focus;};
inline State* CurrentToolSnapshot(const ToolSnapshot& snapshot,std::wstring& error){
    auto* live=ReviewGraph(snapshot.graph,snapshot.generation);
    if(!live){error=L"The source graph closed. Reopen this tool from the current graph.";return nullptr;}
    if(live->propertiesDirty||live->history.current!=snapshot.document){error=L"The source graph changed. Reopen this tool to use a fresh preview.";return nullptr;}
    return live;
}
inline ToolCallbacks CaptureToolCallbacks(State& s){
    auto snapshot=std::make_shared<const ToolSnapshot>(ToolSnapshot{s.window,s.generation,s.history.current});
    ToolCallbacks callbacks;
    callbacks.apply=[snapshot](const G::Document& next,std::wstring& error){
        auto* live=CurrentToolSnapshot(*snapshot,error);if(!live)return false;
        if(next.questEditorId!=snapshot->document.questEditorId){error=L"Tool changes cannot replace or rename the owning quest.";return false;}
        try {
            if(!G::Detail::Structural(next)){error=L"The proposed graph is malformed; no changes were applied.";return false;}
            // A tool must not create a document that cannot be saved or recovered.
            (void)G::Encode(next);
            if(live->history.Commit(next)){
                std::erase_if(live->selected,[&](auto id){return !live->history.current.Find(id);});
                if(!live->history.current.Find(live->primary))live->primary=live->selected.empty()?0:*live->selected.begin();
                live->selectedEdge.reset();Refresh(*live);
            }
            Say(*live,L"Tool preview applied as one graph undo step. Native CK records are unchanged.");return true;
        }catch(const std::exception&){error=L"The proposed graph exceeds document limits or could not be committed. Your graph remains available.";return false;}
    };
    callbacks.focus=[snapshot](std::uint32_t node,std::wstring& error){
        auto* live=CurrentToolSnapshot(*snapshot,error);if(!live)return false;
        if(!live->history.current.Find(node)){error=L"This row refers to a removed node; it cannot be focused in the current graph.";return false;}
        FocusNode(*live,node);Refresh(*live);SetForegroundWindow(live->window);return true;
    };
    return callbacks;
}
inline HWND OpenMergeReview(State& s,const G::Document& base,const G::Document& incoming,bool show=true){
    if(!ApplyProperties(s))return nullptr;auto callbacks=CaptureToolCallbacks(s);
    return CKWTQuestChangesUI::OpenMerge(s.window,s.module,base,s.history.current,incoming,std::move(callbacks.apply),std::move(callbacks.focus),show);
}
inline HWND PickMergeReview(State& s){
    if(!ApplyProperties(s))return nullptr;const auto graph=s.window;const auto generation=s.generation;const auto current=s.history.current;
    auto basePath=PickFile(s,false,false,L"Merge: choose the common ancestor workspace");
    auto* live=ReviewGraph(graph,generation);if(!live||!basePath)return nullptr;
    if(live->propertiesDirty||live->history.current!=current){Say(*live,L"The graph changed while choosing merge inputs. Start a new merge preview.");return nullptr;}
    auto incomingPath=PickFile(*live,false,false,L"Merge: choose the incoming edited workspace");
    live=ReviewGraph(graph,generation);if(!live||!incomingPath)return nullptr;
    if(live->propertiesDirty||live->history.current!=current){Say(*live,L"The graph changed while choosing merge inputs. Start a new merge preview.");return nullptr;}
    std::wstring error;auto base=ReadFile(*basePath,error);if(!base){Say(*live,error);return nullptr;}
    auto incoming=ReadFile(*incomingPath,error);if(!incoming){Say(*live,error);return nullptr;}
    return OpenMergeReview(*live,*base,*incoming);
}
enum class AdvancedFeature:UINT {Impact=1,Layout,Refactor,Coverage,Merge,Checklist};
inline HWND OpenAdvancedTool(State& s,AdvancedFeature feature,bool show=true){
    if(!ApplyProperties(s))return nullptr;
    auto callbacks=CaptureToolCallbacks(s);
    switch(feature){
    case AdvancedFeature::Impact:return CKWTQuestChangesUI::OpenImpact(s.window,s.module,s.saved,s.history.current,std::move(callbacks.focus),show);
    case AdvancedFeature::Layout:return CKWTQuestEditingUI::OpenLayout(s.window,s.module,s.history.current,Selection(s),std::move(callbacks.apply),show);
    case AdvancedFeature::Refactor:return CKWTQuestEditingUI::OpenRefactor(s.window,s.module,s.history.current,s.primary,std::move(callbacks.apply),show);
    case AdvancedFeature::Coverage:return CKWTQuestCoverageUI::Open(s.window,s.module,s.history.current,s.primary,std::move(callbacks.focus),show);
    case AdvancedFeature::Merge:return PickMergeReview(s);
    case AdvancedFeature::Checklist:return OpenChecklist(s,show);
    }return nullptr;
}
inline void AdvancedMenu(State& s){
    const HWND graph=s.window;const auto generation=s.generation;HMENU menu=CreatePopupMenu();if(!menu)return;
    for(auto entry:{std::pair{AdvancedFeature::Impact,L"Review changes and affected fragments..."},{AdvancedFeature::Layout,L"Arrange graph dependencies..."},{AdvancedFeature::Refactor,L"Rename / renumber graph bindings..."},{AdvancedFeature::Coverage,L"Analyze branch coverage..."},{AdvancedFeature::Merge,L"Merge another workspace (three-way)..."},{AdvancedFeature::Checklist,L"Native build checklist..."}})AppendMenuW(menu,MF_STRING,static_cast<UINT_PTR>(entry.first),entry.second);
    RECT button{};GetWindowRect(GetDlgItem(graph,Advanced),&button);
    auto choice=TrackPopupMenu(menu,TPM_RETURNCMD|TPM_NONOTIFY,button.left,button.bottom,0,graph,nullptr);DestroyMenu(menu);
    if(auto* live=ReviewGraph(graph,generation);live&&choice>=1&&choice<=static_cast<int>(AdvancedFeature::Checklist))OpenAdvancedTool(*live,static_cast<AdvancedFeature>(choice));
}

struct FragmentWindow {
    HWND owner{},window{},edit{};std::uint64_t generation{};
    std::wstring quest,code;Callbacks callbacks;bool managed{},reported{};
    G::Document document;G::FragmentResult fragment;
    std::unique_ptr<CKWTQuestPreflight::Job> job;
};
inline constexpr wchar_t FragmentClass[]=L"CKWT.QuestGraph.Fragment.1";
inline constexpr UINT PreflightTimer=0x515046;
inline bool CurrentFragment(const FragmentWindow& p){auto* live=ReviewGraph(p.owner,p.generation);return live&&!live->propertiesDirty&&live->history.current==p.document;}
inline std::wstring DependencyText(const G::FragmentResult& fragment){
    std::wstring text;
    for(const auto& property:fragment.properties){text+=property.type+L" Property "+property.name+L" Auto\r\n  Used by nodes: ";for(auto node:property.nodes)text+=std::to_wstring(node)+L" ";text+=property.nativeAlias?L"\r\n  Native alias property; configure alias in CK.\r\n":L"\r\n  Assign this property in CK.\r\n";}
    if(text.empty())text=L"No typed properties required by the explicit actions.\r\n";
    if(!fragment.manualDependencyNodes.empty()){text+=L"\r\nConditions/custom source may need additional declarations. Types are not inferred. Nodes: ";for(auto node:fragment.manualDependencyNodes)text+=std::to_wstring(node)+L" ";}
    return text;
}
inline void FinishPreflight(FragmentWindow& p){
    if(!p.job)return;const auto& result=p.job->Poll();if(result.state==CKWTQuestPreflight::State::Running||p.reported)return;
    p.reported=true;KillTimer(p.window,PreflightTimer);SetDlgItemTextW(p.window,4,L"Papyrus preflight");
    SendDlgItemMessageW(p.window,6,LB_RESETCONTENT,0,0);
    for(const auto& issue:result.diagnostics){auto text=(issue.node?L"Node "+std::to_wstring(issue.node)+L": ":L"")+issue.message;SendDlgItemMessageW(p.window,6,LB_ADDSTRING,0,reinterpret_cast<LPARAM>(text.c_str()));}
    SetDlgItemTextW(p.window,8,result.output.c_str());
    std::wstring status;using S=CKWTQuestPreflight::State;
    switch(result.state){case S::Succeeded:status=L"Snapshot preflight passed. Property assignment and native CK compilation still need review.";break;case S::TimedOut:status=L"Preflight timed out; its compiler process was stopped.";break;case S::Cancelled:status=L"Preflight cancelled; the graph and native fragment are unchanged.";break;default:status=L"Preflight failed. Select an error and double-click to focus its graph node.";break;}
    if(!CurrentFragment(p))status+=L" The graph changed: reopen the preview before inserting or navigating errors.";
    if(result.outputTruncated)status+=L" Compiler output reached the capture limit.";
    status+=L"\r\nRetained source, map and log: "+result.workspace.wstring();SetDlgItemTextW(p.window,7,status.c_str());
}
inline bool StartPreflight(FragmentWindow& p,std::filesystem::path game={}){
    if(p.job&&p.job->GetResult().state==CKWTQuestPreflight::State::Running){p.job->Cancel();FinishPreflight(p);return true;}
    if(!CurrentFragment(p)){SetDlgItemTextW(p.window,7,L"The graph changed or closed. Reopen the preview to preflight its current fragment.");return false;}
    if(game.empty()){wchar_t path[32768]{};auto size=GetModuleFileNameW(nullptr,path,32768);if(!size||size>=32768){SetDlgItemTextW(p.window,7,L"Cannot locate the CK installation for its compiler.");return false;}game=std::filesystem::path(path).parent_path();}
    CKWTQuestPreflight::Options options;options.gameDirectory=std::move(game);std::wstring error;
    auto job=CKWTQuestPreflight::Job::Start(p.fragment,options,error);
    if(!job){SetDlgItemTextW(p.window,7,error.c_str());return false;}
    p.job=std::move(job);p.reported=false;SendDlgItemMessageW(p.window,6,LB_RESETCONTENT,0,0);SetDlgItemTextW(p.window,8,L"");SetDlgItemTextW(p.window,4,L"Cancel preflight");SetDlgItemTextW(p.window,7,L"Compiling the captured fragment in an isolated Quest wrapper. No native script or PEX is installed.");
    if(!SetTimer(p.window,PreflightTimer,50,nullptr)){p.job->Cancel();FinishPreflight(p);return false;}return true;
}
inline bool FocusPreflightIssue(FragmentWindow& p,std::size_t index){
    if(!p.job||index>=p.job->GetResult().diagnostics.size())return false;
    if(!CurrentFragment(p)){SetDlgItemTextW(p.window,7,L"The graph changed. Reopen the preview before navigating old diagnostics.");return false;}
    const auto& issue=p.job->GetResult().diagnostics[index];auto* live=ReviewGraph(p.owner,p.generation);
    if(!issue.node||!live)return false;FocusNode(*live,issue.node);Refresh(*live);SetForegroundWindow(live->window);return true;
}
inline LRESULT FragmentBody(HWND h,UINT m,WPARAM w,LPARAM l){auto* p=reinterpret_cast<FragmentWindow*>(GetWindowLongPtrW(h,GWLP_USERDATA));if(m==WM_NCCREATE){p=static_cast<FragmentWindow*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);p->window=h;SetWindowLongPtrW(h,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(p));}if(!p)return DefWindowProcW(h,m,w,l);
    if(m==WM_CREATE){
        ReviewChild(h,L"STATIC",L"Captured Quest-context fragment. Preflight checks this wrapper only; review properties, then use native CK Compile / Apply / Save.",SS_LEFT,10);
        p->edit=ReviewChild(h,L"EDIT",p->code.c_str(),WS_BORDER|WS_TABSTOP|ES_READONLY|ES_MULTILINE|WS_VSCROLL|WS_HSCROLL,1);SendMessageW(p->edit,WM_SETFONT,reinterpret_cast<WPARAM>(GetStockObject(ANSI_FIXED_FONT)),TRUE);
        for(auto pair:{std::pair{2,L"Copy source"},{3,L"Insert at native fragment"},{4,L"Papyrus preflight"},{9,L"Copy compiler log"}})ReviewChild(h,L"BUTTON",pair.second,BS_PUSHBUTTON|WS_TABSTOP,pair.first);
        ReviewChild(h,L"STATIC",L"Required properties / graph dependencies",SS_LEFT,11);
        ReviewChild(h,L"EDIT",DependencyText(p->fragment).c_str(),WS_BORDER|ES_READONLY|ES_MULTILINE|WS_VSCROLL|WS_HSCROLL|WS_TABSTOP,5);
        ReviewChild(h,L"STATIC",L"Compiler errors — double-click to focus node",SS_LEFT,12);
        ReviewChild(h,L"LISTBOX",L"",WS_BORDER|WS_VSCROLL|WS_HSCROLL|LBS_NOTIFY|LBS_NOINTEGRALHEIGHT|WS_TABSTOP,6);
        ReviewChild(h,L"EDIT",L"Compiler output appears here.",WS_BORDER|ES_READONLY|ES_MULTILINE|WS_VSCROLL|WS_HSCROLL|WS_TABSTOP,8);
        ReviewChild(h,L"STATIC",L"This preview belongs to a captured graph snapshot. No native record or script is changed by preflight.",SS_LEFT,7);InitialReviewLayout(h);return 0;
    }
    if(m==WM_SIZE){int width=LOWORD(l),height=HIWORD(l),split=(std::max)(400,width-410);auto move=[&](int id,int x,int y,int cx,int cy){MoveWindow(GetDlgItem(h,id),x,y,(std::max)(0,cx),(std::max)(0,cy),TRUE);};move(10,12,10,width-24,40);move(1,12,58,split-24,height-182);move(11,split,58,width-split-12,20);move(5,split,80,width-split-12,160);move(12,split,247,width-split-12,20);move(6,split,270,width-split-12,130);move(8,split,407,width-split-12,height-531);move(2,12,height-115,110,28);move(3,132,height-115,190,28);move(4,332,height-115,160,28);move(9,502,height-115,150,28);move(7,12,height-78,width-24,70);return 0;}
    if(m==WM_GETMINMAXINFO){reinterpret_cast<MINMAXINFO*>(l)->ptMinTrackSize={980,730};return 0;}
    if(m==WM_TIMER&&w==PreflightTimer){FinishPreflight(*p);return 0;}
    if(m==WM_COMMAND){const int id=LOWORD(w);if(id==2){ClipboardWrite(h,G::ToUtf8(p->code));return 0;}if(id==3){if(!CurrentFragment(*p)){SetDlgItemTextW(h,7,L"The graph changed or closed. Reopen the preview before inserting its fragment.");return 0;}auto callback=p->callbacks.insertFragment;auto quest=p->quest,code=p->code;if(callback)callback(quest,code);return 0;}if(id==4){StartPreflight(*p);return 0;}if(id==9){if(p->job)ClipboardWrite(h,G::ToUtf8(p->job->GetResult().output));return 0;}if(id==6){auto selected=SendDlgItemMessageW(h,6,LB_GETCURSEL,0,0);if(selected>=0&&p->job&&static_cast<std::size_t>(selected)<p->job->GetResult().diagnostics.size()){if(HIWORD(w)==LBN_DBLCLK)FocusPreflightIssue(*p,static_cast<std::size_t>(selected));else if(HIWORD(w)==LBN_SELCHANGE)SetDlgItemTextW(h,7,p->job->GetResult().diagnostics[static_cast<std::size_t>(selected)].message.c_str());}return 0;}}
    if(m==WM_CLOSE){DestroyWindow(h);return 0;}if(m==WM_NCDESTROY){KillTimer(h,PreflightTimer);SetWindowLongPtrW(h,GWLP_USERDATA,0);if(p->managed)delete p;}
    return DefWindowProcW(h,m,w,l);
}
inline LRESULT CALLBACK FragmentProc(HWND h,UINT m,WPARAM w,LPARAM l){try{return FragmentBody(h,m,w,l);}catch(...){return m==WM_NCCREATE?FALSE:m==WM_CREATE?-1:0;}}
inline HWND FragmentPreview(State& s,bool show=true){if(!ApplyProperties(s))return nullptr;auto result=G::CompileFragment(s.history.current,s.primary);if(!result.ok){Say(s,L"Fragment generation refused. Review the validation list and select a stage containing supported actions.");Refresh(s);return nullptr;}WNDCLASSEXW cls{sizeof(cls)};cls.hInstance=s.module;cls.lpfnWndProc=FragmentProc;cls.lpszClassName=FragmentClass;cls.hCursor=LoadCursorW(nullptr,IDC_ARROW);cls.hbrBackground=reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1);if(!RegisterClassExW(&cls)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return nullptr;auto p=std::make_unique<FragmentWindow>();p->owner=s.window;p->generation=s.generation;p->document=s.history.current;p->quest=s.history.current.questEditorId;p->code=result.code;p->fragment=std::move(result);p->callbacks=s.callbacks;auto window=CreateWindowExW(WS_EX_CONTROLPARENT,FragmentClass,L"Quest fragment preview / Papyrus preflight",WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,1140,800,s.window,nullptr,s.module,p.get());if(window){p->managed=true;p.release();if(show)ShowWindow(window,SW_SHOWNORMAL);}return window;}
inline LRESULT CALLBACK ControlKeys(HWND h,UINT m,WPARAM w,LPARAM l,UINT_PTR id,DWORD_PTR){if(m==WM_KEYDOWN){HWND owner=GetParent(h);auto* s=Get(owner);if(s){if(w==VK_TAB){auto next=GetNextDlgTabItem(owner,h,GetKeyState(VK_SHIFT)<0);if(next)SetFocus(next);return 0;}if(GetKeyState(VK_CONTROL)<0&&(w=='S'||w=='F'||w=='K')){if(w=='S')SendMessageW(owner,WM_COMMAND,Save,0);else if(w=='K')OpenHub(*s);else SetFocus(GetDlgItem(owner,Search));return 0;}if(GetDlgCtrlID(h)==Search&&w==VK_RETURN){if(!ApplyProperties(*s))return 0;std::vector<std::uint32_t> found;for(auto& n:s->history.current.nodes)if(Contains(n.title,s->search)||Contains(n.text,s->search)||Contains(n.binding,s->search)||Contains(std::to_wstring(n.index),s->search))found.push_back(n.id);if(!found.empty()){auto current=std::find(found.begin(),found.end(),s->primary);auto next=current==found.end()||std::next(current)==found.end()?found.begin():std::next(current);FocusNode(*s,*next);Refresh(*s);}return 0;}}}if(m==WM_NCDESTROY)RemoveWindowSubclass(h,ControlKeys,id);return DefSubclassProc(h,m,w,l);}
inline HWND Child(State& s,const wchar_t* cls,const wchar_t* text,DWORD style,int id){auto h=CreateWindowExW(0,cls,text,WS_CHILD|WS_VISIBLE|style,0,0,0,0,s.window,reinterpret_cast<HMENU>(static_cast<UINT_PTR>(id)),s.module,nullptr);SendMessageW(h,WM_SETFONT,reinterpret_cast<WPARAM>(GetStockObject(DEFAULT_GUI_FONT)),TRUE);if(style&WS_TABSTOP)SetWindowSubclass(h,ControlKeys,0x5147524b,0);return h;}
inline void Layout(State& s){RECT r{};GetClientRect(s.window,&r);const int width=static_cast<int>(r.right),height=static_cast<int>(r.bottom),gap=8,right=330,toolbar=38,properties=width-right;auto place=[&](int id,int x,int y,int cx,int cy){HWND control=GetDlgItem(s.window,id);wchar_t cls[32]{};GetClassNameW(control,cls,32);if(!_wcsicmp(cls,L"ComboBox"))cy=(std::max)(cy,240);MoveWindow(control,x,y,(std::max)(0,cx),(std::max)(0,cy),TRUE);};
    int x=gap;auto tool=[&](int id,int cx){place(id,x,7,cx,25);x+=cx+4;};tool(Kind,104);tool(Add,45);tool(LinkKind,72);tool(LinkSelected,48);tool(Undo,47);tool(Redo,47);tool(Copy,47);tool(Paste,47);tool(Remove,55);tool(Save,48);tool(Load,48);tool(Template,82);tool(Advanced,88);place(Search,x,7,(std::max)(80,width-x-gap),25);
    place(Canvas,0,toolbar,(std::max)(200,properties-gap),height-toolbar-50);int px=properties+5,pw=right-18,y=toolbar;
    auto field=[&](int label,int edit,int cy=24){place(label,px,y,pw,18);y+=18;place(edit,px,y,pw,cy);y+=cy+7;};field(LabelTitle,Title);field(LabelIndex,Index);field(LabelBinding,Binding);field(LabelText,Text,72);field(LabelAction,Action);field(LabelTarget,Target);place(Entry,px,y,145,23);place(Terminal,px+150,y,145,23);y+=29;place(Apply,px,y,145,27);place(Native,px+150,y,145,27);y+=32;place(Bind,px,y,pw,27);y+=32;place(Compile,px,y,pw,27);y+=32;place(Walkthrough,px,y,145,27);place(CompareNative,px+150,y,145,27);y+=34;place(Issues,px,y,pw,(std::max)(50,height-y-57));place(Status,gap,height-47,width-2*gap,42);
}
inline LRESULT WindowBody(HWND h,UINT m,WPARAM w,LPARAM l){auto* s=CreatingState(h);if(m==WM_NCCREATE){s=static_cast<State*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);s->window=h;SetWindowLongPtrW(h,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(s));}if(!s)return DefWindowProcW(h,m,w,l);
    if(m==WM_CREATE){Child(*s,WC_COMBOBOXW,L"",CBS_DROPDOWNLIST|WS_VSCROLL|WS_TABSTOP,Kind);for(int i=0;i<8;++i){auto name=std::wstring(G::Name(static_cast<G::NodeKind>(i)));SendDlgItemMessageW(h,Kind,CB_ADDSTRING,0,reinterpret_cast<LPARAM>(name.c_str()));}SendDlgItemMessageW(h,Kind,CB_SETCURSEL,0,0);
        for(auto pair:{std::pair{Add,L"Add"},{LinkSelected,L"Link"},{Undo,L"Undo"},{Redo,L"Redo"},{Copy,L"Copy"},{Paste,L"Paste"},{Remove,L"Delete"},{Save,L"Save"},{Load,L"Open"},{Template,L"Blocks..."},{Advanced,L"Find tools..."}})Child(*s,L"BUTTON",pair.second,BS_PUSHBUTTON|WS_TABSTOP,pair.first);
        Child(*s,WC_COMBOBOXW,L"",CBS_DROPDOWNLIST|WS_VSCROLL|WS_TABSTOP,LinkKind);for(int i=0;i<4;++i){auto text=std::wstring(G::Name(static_cast<G::EdgeKind>(i)));SendDlgItemMessageW(h,LinkKind,CB_ADDSTRING,0,reinterpret_cast<LPARAM>(text.c_str()));}SendDlgItemMessageW(h,LinkKind,CB_SETCURSEL,0,0);
        Child(*s,L"EDIT",L"",WS_BORDER|ES_AUTOHSCROLL|WS_TABSTOP,Search);SendDlgItemMessageW(h,Search,EM_SETCUEBANNER,TRUE,reinterpret_cast<LPARAM>(L"Search nodes / indices"));s->canvas=Child(*s,CanvasClass,L"",WS_TABSTOP|WS_BORDER,Canvas);
        for(auto pair:{std::pair{LabelTitle,L"Node title"},{LabelIndex,L"Native stage / objective index"},{LabelBinding,L"Papyrus binding / condition expression"},{LabelText,L"Text / notes / custom fragment"},{LabelAction,L"Action"},{LabelTarget,L"Action target"}})Child(*s,L"STATIC",pair.second,SS_LEFT,pair.first);
        for(int id:{Title,Index,Binding})Child(*s,L"EDIT",L"",WS_BORDER|ES_AUTOHSCROLL|WS_TABSTOP,id);
        Child(*s,WC_COMBOBOXW,L"",CBS_DROPDOWNLIST|WS_VSCROLL|WS_TABSTOP,Target);
        Child(*s,L"EDIT",L"",WS_BORDER|ES_MULTILINE|ES_AUTOVSCROLL|WS_VSCROLL|WS_TABSTOP,Text);SendDlgItemMessageW(h,Title,EM_LIMITTEXT,256,0);SendDlgItemMessageW(h,Binding,EM_LIMITTEXT,99,0);SendDlgItemMessageW(h,Index,EM_LIMITTEXT,5,0);SendDlgItemMessageW(h,Text,EM_LIMITTEXT,65536,0);
        Child(*s,WC_COMBOBOXW,L"",CBS_DROPDOWNLIST|WS_VSCROLL|WS_TABSTOP,Action);for(unsigned i=0;i<G::ActionKindCount;++i){auto name=std::wstring(G::Name(static_cast<G::ActionKind>(i)));SendDlgItemMessageW(h,Action,CB_ADDSTRING,0,reinterpret_cast<LPARAM>(name.c_str()));}
        Child(*s,L"BUTTON",L"Entry",BS_AUTOCHECKBOX|WS_TABSTOP,Entry);Child(*s,L"BUTTON",L"Terminal",BS_AUTOCHECKBOX|WS_TABSTOP,Terminal);Child(*s,L"BUTTON",L"Apply graph fields",BS_PUSHBUTTON|WS_TABSTOP,Apply);Child(*s,L"BUTTON",L"Native editor...",BS_PUSHBUTTON|WS_TABSTOP,Native);Child(*s,L"BUTTON",L"Bind card at last native field",BS_PUSHBUTTON|WS_TABSTOP,Bind);Child(*s,L"BUTTON",L"Preview / insert stage fragment...",BS_PUSHBUTTON|WS_TABSTOP,Compile);Child(*s,L"BUTTON",L"Walkthrough...",BS_PUSHBUTTON|WS_TABSTOP,Walkthrough);Child(*s,L"BUTTON",L"Compare CK page...",BS_PUSHBUTTON|WS_TABSTOP,CompareNative);Child(*s,L"LISTBOX",L"",WS_BORDER|WS_VSCROLL|LBS_NOTIFY|LBS_NOINTEGRALHEIGHT|WS_TABSTOP,Issues);Child(*s,L"STATIC",L"Flow links are an authoring plan. Native CK Compile / Apply / Save remains explicit.",SS_LEFT,Status);SetTimer(h,RecoveryTimer,20000,nullptr);Layout(*s);Refresh(*s);return 0;}
    if(m==WM_SIZE){Layout(*s);return 0;}if(m==WM_GETMINMAXINFO){auto* info=reinterpret_cast<MINMAXINFO*>(l);info->ptMinTrackSize={1120,760};return 0;}
    if(m==WM_TIMER&&w==RecoveryTimer){Recover(*s);return 0;}
    if(m==WM_COMMAND){int id=LOWORD(w),notification=HIWORD(w);if(!s->filling&&((notification==EN_CHANGE&&(id==Title||id==Index||id==Binding||id==Text))||(notification==CBN_SELCHANGE&&(id==Action||id==Target))||id==Entry||id==Terminal)){s->propertiesDirty=true;if(id==Action&&notification==CBN_SELCHANGE){auto* n=s->history.current.Find(s->primary);auto row=SendDlgItemMessageW(h,Target,CB_GETCURSEL,0,0);auto target=row>=0?SendDlgItemMessageW(h,Target,CB_GETITEMDATA,row,0):0;FillTargets(*s,n,target==CB_ERR?0:static_cast<std::uint32_t>(target),false);FieldLabels(*s,n);}return 0;}
        if(id==Search&&notification==EN_CHANGE){s->search=Field(*s,Search);InvalidateRect(s->canvas,nullptr,FALSE);return 0;}
        if(id==Issues&&(notification==LBN_DBLCLK||notification==LBN_SELCHANGE)){int index=static_cast<int>(SendDlgItemMessageW(h,Issues,LB_GETCURSEL,0,0));if(index>=0&&static_cast<std::size_t>(index)<s->diagnostics.size()){auto diagnostic=s->diagnostics[static_cast<std::size_t>(index)];if(notification==LBN_DBLCLK){if(!ApplyProperties(*s))return 0;FocusNode(*s,diagnostic.node);Refresh(*s);}Say(*s,diagnostic.message);}return 0;}
        switch(id){case Add:{int k=static_cast<int>(SendDlgItemMessageW(h,Kind,CB_GETCURSEL,0,0));if(k>=0&&k<8)AddKind(*s,static_cast<G::NodeKind>(k));break;}case LinkSelected:if(ApplyProperties(*s)){if(s->selected.size()==2){auto first=*s->selected.begin(),last=*s->selected.rbegin();ConnectNodes(*s,s->primary==first?last:first,s->primary);}else Say(*s,L"Select source, thenCtrl-selectdestination; Link connects the two selected nodes.");}break;case Save:SaveDocument(*s,GetKeyState(VK_SHIFT)<0);break;case Load:LoadDocument(*s);break;case Undo:if(ApplyProperties(*s)&&s->history.Undo())Refresh(*s);break;case Redo:if(ApplyProperties(*s)&&s->history.Redo())Refresh(*s);break;case Copy:CopySelection(*s);break;case Paste:PasteSelection(*s);break;case Remove:DeleteSelection(*s);break;case Template:TemplateMenu(*s);break;case Advanced:OpenHub(*s);break;case Apply:ApplyProperties(*s);break;case Compile:FragmentPreview(*s);break;case Walkthrough:if(ApplyProperties(*s))CKWTQuestWalkthroughUI::Open(s->window,s->module,s->history.current,s->primary);break;case CompareNative:OpenNativeReview(*s);break;
        case Native:{if(!ApplyProperties(*s))return 0;auto* n=s->history.current.Find(s->primary);if(n&&s->callbacks.openNative){auto node=*n;auto callback=s->callbacks.openNative;callback(node);}return 0;}
        case Bind:{if(!ApplyProperties(*s))return 0;auto* n=s->history.current.Find(s->primary);if(n&&n->kind==G::NodeKind::Action){Say(*s,L"Actions retain their operation through generated stage fragments. Select the owning stage and use Fragment preview.");return 0;}auto card=n?CardOf(*s,*n):std::nullopt;if(card&&s->callbacks.bindCard){auto callback=s->callbacks.bindCard;callback(*card);}else Say(*s,L"Select a native stage/objective or attach a reference card first. Objective binding uses the workbench's explicitly selected operation.");return 0;}}
        return 0;}
    if(m==WM_CLOSE){if(!MayReplace(*s))return 0;s->closing=true;DestroyWindow(h);return 0;}
    if(m==WM_DESTROY){KillTimer(h,RecoveryTimer);if(!s->closing)Recover(*s);return 0;}
    if(m==WM_NCDESTROY){SetWindowLongPtrW(h,GWLP_USERDATA,0);Windows.erase(h);return DefWindowProcW(h,m,w,l);}
    return DefWindowProcW(h,m,w,l);
}
inline LRESULT CALLBACK WindowProc(HWND h,UINT m,WPARAM w,LPARAM l){try{return WindowBody(h,m,w,l);}catch(...){if(auto* s=Get(h))Say(*s,L"This operation could not be completed. Your graph remains available for Save As.");return m==WM_NCCREATE?FALSE:m==WM_CREATE?-1:0;}}

inline HWND CreateGraph(HWND owner,HINSTANCE module,std::wstring questId,Callbacks callbacks,bool show){
    if(!CKWTQuest::ValidQuestId(questId)||!IsWindow(owner))return nullptr;
    for(auto& [window,state]:Windows)if(state->owner==owner&&state->history.current.questEditorId==questId){state->callbacks=std::move(callbacks);if(show){ShowWindow(window,SW_SHOWNORMAL);SetForegroundWindow(window);}return window;}
    WNDCLASSEXW canvas{sizeof(canvas)};canvas.hInstance=module;canvas.lpfnWndProc=CanvasProc;canvas.lpszClassName=CanvasClass;canvas.style=CS_DBLCLKS;canvas.hCursor=LoadCursorW(nullptr,IDC_ARROW);if(!RegisterClassExW(&canvas)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return nullptr;
    WNDCLASSEXW cls{sizeof(cls)};cls.hInstance=module;cls.lpfnWndProc=WindowProc;cls.lpszClassName=ClassName;cls.hCursor=LoadCursorW(nullptr,IDC_ARROW);cls.hbrBackground=reinterpret_cast<HBRUSH>(COLOR_BTNFACE+1);if(!RegisterClassExW(&cls)&&GetLastError()!=ERROR_CLASS_ALREADY_EXISTS)return nullptr;
    auto state=std::make_unique<State>();state->owner=owner;state->module=module;state->thread=GetCurrentThreadId();state->generation=++NextGeneration;state->history.Reset(G::EmptyTemplate(std::move(questId)));state->saved=state->history.current;state->callbacks=std::move(callbacks);
    // The quest/workbench is only the logical owner. Win32 destroys owned
    // windows before their owner's teardown notification, so use CK's stable
    // root owner to permit a failed recovery to keep its draft alive.
    HWND physicalOwner=IsWindow(state->callbacks.hostWindow)?state->callbacks.hostWindow:nullptr;if(physicalOwner==owner)physicalOwner=nullptr;
    auto* raw=state.get();HWND window=CreateWindowExW(WS_EX_CONTROLPARENT,ClassName,L"Quest Graph",WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,1300,850,physicalOwner,nullptr,module,raw);if(!window)return nullptr;Windows.emplace(window,std::move(state));if(show)ShowWindow(window,SW_SHOWNORMAL);
    auto recovery=RecoveryPath(*raw);std::error_code error;if(show&&std::filesystem::is_regular_file(recovery,error)){auto generation=raw->generation;int choice=MessageBoxW(window,L"A recovery snapshot exists for this quest. Restore it into this authoring graph? This does not change native CK records.",L"Quest graph recovery",MB_YESNO|MB_ICONQUESTION);auto* live=IsWindow(window)?Get(window):nullptr;if(live&&live->generation==generation&&choice==IDYES){std::wstring message;auto recovered=ReadFile(recovery,message);if(recovered&&recovered->questEditorId==live->history.current.questEditorId){live->history.Reset(std::move(*recovered));Refresh(*live);Say(*live,L"Recovery restored as an unsaved authoring graph. Review it before native handoff.");}else Say(*live,message.empty()?L"Recovery belongs to another quest.":message);}}
    return IsWindow(window)?window:nullptr;
}
inline HWND Open(HWND owner,HINSTANCE module,std::wstring questId,Callbacks callbacks){return CreateGraph(owner,module,std::move(questId),std::move(callbacks),true);}
inline HWND LogicalOwner(HWND from){std::vector<HWND> pending{from};std::set<HWND> seen;for(std::size_t i=0;i<pending.size()&&seen.size()<64;++i){HWND h=pending[i];if(!IsWindow(h)||!seen.insert(h).second)continue;if(auto* state=Get(h))return state->owner;HWND parent=GetParent(h),owner=GetWindow(h,GW_OWNER);if(parent)pending.push_back(parent);if(owner)pending.push_back(owner);}return nullptr;}
inline std::size_t AddCards(HWND graph,const std::vector<CKWTQuest::Card>& cards){auto* s=Get(graph);if(!s||!Local(*s)||!ApplyProperties(*s)||cards.size()>G::MaxNodes)return 0;auto next=s->history.current;std::map<std::pair<G::NodeKind,std::uint16_t>,std::uint32_t> indexed;for(auto& node:next.nodes)if(node.kind==G::NodeKind::Stage||node.kind==G::NodeKind::Objective)indexed[{node.kind,node.index}]=node.id;std::size_t accepted=0;std::uint32_t last{};for(auto& card:cards){if(!CKWTQuest::Valid(card)||(card.kind!=CKWTQuest::CardKind::Reference&&!CKWTQuest::SameQuest(card,next.questEditorId)))continue;auto kind=card.kind==CKWTQuest::CardKind::Stage?G::NodeKind::Stage:card.kind==CKWTQuest::CardKind::Objective?G::NodeKind::Objective:G::NodeKind::Alias;if(kind!=G::NodeKind::Alias){auto found=indexed.find({kind,card.index});if(found!=indexed.end()){last=found->second;++accepted;continue;}}if(next.nodes.size()>=G::MaxNodes)break;auto count=next.nodes.size();auto& node=G::AddNode(next,kind,40+static_cast<double>(count%3)*260,40+static_cast<double>(count/3)*150);node.index=card.index;last=node.id;if(kind==G::NodeKind::Alias){node.reference=card;node.title=card.referenceDisplay;}else indexed[{kind,card.index}]=node.id;++accepted;}if(last){s->primary=last;s->selected={last};}if(s->history.Commit(std::move(next)))Refresh(*s);else if(last)Refresh(*s);return accepted;}
inline bool AddCard(HWND graph,const CKWTQuest::Card& card){return AddCards(graph,{card})==1;}
inline bool AcceptCardDrop(HWND graph,POINT screen,const CKWTQuest::Card& card){auto* s=Get(graph);if(!s||!Local(*s))return false;RECT area{};GetWindowRect(graph,&area);if(!PtInRect(&area,screen))return false;POINT p=screen;ScreenToClient(s->canvas,&p);RECT canvas{};GetClientRect(s->canvas,&canvas);return AddCardAt(*s,card,PtInRect(&canvas,p)?std::optional<POINT>(p):std::nullopt);}
inline void Close(HWND owner){std::vector<HWND> close;for(auto& [window,state]:Windows)if(state->owner==owner)close.push_back(window);for(HWND window:close)if(auto* state=Get(window)){if(!Recover(*state)){state->owner=nullptr;state->callbacks={};SetWindowLongPtrW(window,GWLP_HWNDPARENT,0);SetWindowTextW(window,L"Detached quest draft — save to preserve your work");Say(*state,L"The native quest closed, and recovery could not be written. This draft remains open: use Save to choose a writable location. Native handoff is disabled.");continue;}state->closing=true;DestroyWindow(window);}}
} // namespace CKWTQuestGraphUI

#include "quest_graph_builders_ui.h"


#include "quest_graph_hub_ui.h"
