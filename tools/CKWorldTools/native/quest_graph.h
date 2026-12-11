// Quest authoring overlay. Pure data: no CK pointers, native record writes or script execution.
#pragma once
#include "quest_cards.h"
#include <algorithm>
#include <cmath>
#include <charconv>
#include <cstdint>
#include <functional>
#include <map>
#include <optional>
#include <limits>
#include <stdexcept>
#include <set>
#include <string>
#include <string_view>
#include <vector>

namespace CKWTQuestGraph {
enum class NodeKind { Stage, Objective, Alias, Scene, Dialogue, Condition, Action, Note };
enum class EdgeKind { Flow, True, False, Data };
// Append only: persisted workspaces store the numeric value.
enum class ActionKind { SetStage, ShowObjective, CompleteObjective, FailObjective, StartScene, StopScene, ForceAliasTo, ClearAlias, CustomFragment,
    HideObjective, CompleteAllObjectives, FailAllObjectives, CompleteQuest, StopQuest };
inline constexpr unsigned ActionKindCount=14;
enum class Severity { Error, Warning };
struct Node {
    std::uint32_t id{};
    NodeKind kind{NodeKind::Stage};
    std::wstring title, text, binding;
    std::uint16_t index{};
    double x{}, y{};
    bool entry{}, terminal{};
    std::uint32_t target{};
    ActionKind action{ActionKind::SetStage};
    std::optional<CKWTQuest::Card> reference;
    bool operator==(const Node&) const = default;
};
struct Edge {
    std::uint32_t from{}, to{};
    EdgeKind kind{EdgeKind::Flow};
    std::wstring label;
    bool operator==(const Edge&) const = default;
};
struct Document {
    std::wstring questEditorId;
    std::vector<Node> nodes;
    std::vector<Edge> edges;
    std::uint32_t nextId{1};
    Node* Find(std::uint32_t id);
    const Node* Find(std::uint32_t id) const;
    bool operator==(const Document&) const = default;
};
struct Diagnostic { Severity severity; std::uint32_t node{}; std::wstring message; };
inline constexpr std::size_t MaxNodes=4096, MaxEdges=16384, MaxPayloadBytes=8*1024*1024;
std::wstring_view Name(NodeKind);
std::wstring_view Name(EdgeKind);
std::wstring_view Name(ActionKind);
Node& AddNode(Document&, NodeKind, double x=0, double y=0);
bool AddEdge(Document&, std::uint32_t from, std::uint32_t to, EdgeKind=EdgeKind::Flow, std::wstring label={});
void RemoveNodes(Document&, const std::vector<std::uint32_t>&);
std::vector<Diagnostic> Validate(const Document&);
bool HasErrors(const std::vector<Diagnostic>&);
std::string ToUtf8(std::wstring_view);
std::optional<std::wstring> FromUtf8(std::string_view);
// Versioned UTF-8 length-prefixed text. Decode checks structural safety; semantic
// diagnostics remain available so incomplete authoring documents can be saved.
std::string Encode(const Document&);
std::optional<Document> Decode(std::string_view, std::wstring* error=nullptr);
std::string CopySelection(const Document&, const std::vector<std::uint32_t>&);
std::vector<std::uint32_t> PasteSelection(Document&, std::string_view, double dx=30, double dy=30, std::wstring* error=nullptr);
struct History {
    Document current;
    std::vector<Document> undo, redo;
    bool Commit(Document next);
    bool Undo();
    bool Redo();
    void Reset(Document next);
};
struct RequiredProperty {
    std::wstring type, name;
    std::vector<std::uint32_t> nodes;
    bool nativeAlias{};
};
struct SourceLine { std::uint32_t line{}, node{}; };
struct FragmentResult {
    bool ok{};
    std::wstring code;
    std::vector<Diagnostic> diagnostics;
    std::vector<RequiredProperty> properties;
    std::vector<SourceLine> sourceMap;
    // Conditions/custom source are left to the real compiler. No identifier
    // guessing or fabricated property declarations occur for arbitrary code.
    std::vector<std::uint32_t> manualDependencyNodes;
};
FragmentResult CompileFragment(const Document&, std::uint32_t sourceNode);
Document StationJourneyTemplate(std::wstring questEditorId);
Document EmptyTemplate(std::wstring questEditorId);
} // namespace CKWTQuestGraph

namespace CKWTQuestGraph {
inline Node* Document::Find(std::uint32_t id) { for(auto& n:nodes)if(n.id==id)return &n;return nullptr; }
inline const Node* Document::Find(std::uint32_t id) const { for(const auto& n:nodes)if(n.id==id)return &n;return nullptr; }
inline std::wstring_view Name(NodeKind k) { switch(k) {
case NodeKind::Stage:return L"Stage";case NodeKind::Objective:return L"Objective";case NodeKind::Alias:return L"Alias";
case NodeKind::Scene:return L"Scene";case NodeKind::Dialogue:return L"Dialogue";case NodeKind::Condition:return L"Condition";
case NodeKind::Action:return L"Action";case NodeKind::Note:return L"Note";}return L"Unknown"; }
inline std::wstring_view Name(EdgeKind k) { switch(k){case EdgeKind::Flow:return L"Flow";case EdgeKind::True:return L"True";case EdgeKind::False:return L"False";case EdgeKind::Data:return L"Data";}return L"Unknown"; }
inline std::wstring_view Name(ActionKind k) { switch(k){case ActionKind::SetStage:return L"Set stage";case ActionKind::ShowObjective:return L"Show objective";case ActionKind::CompleteObjective:return L"Complete objective";case ActionKind::FailObjective:return L"Fail objective";case ActionKind::StartScene:return L"Start scene";case ActionKind::StopScene:return L"Stop scene";case ActionKind::ForceAliasTo:return L"Force alias to reference property";case ActionKind::ClearAlias:return L"Clear alias";case ActionKind::CustomFragment:return L"Custom fragment";case ActionKind::HideObjective:return L"Hide objective";case ActionKind::CompleteAllObjectives:return L"Complete all objectives";case ActionKind::FailAllObjectives:return L"Fail all objectives";case ActionKind::CompleteQuest:return L"Complete quest";case ActionKind::StopQuest:return L"Stop quest";}return L"Unknown"; }

inline std::string ToUtf8(std::wstring_view value) {
    std::string out;
    for(std::size_t i=0;i<value.size();++i) {
        std::uint32_t c=static_cast<std::uint32_t>(value[i]);
        if constexpr(sizeof(wchar_t)==2) {
            if(c>=0xd800&&c<=0xdbff) { if(++i==value.size())throw std::invalid_argument("Unpaired Unicode surrogate");auto low=static_cast<std::uint32_t>(value[i]);if(low<0xdc00||low>0xdfff)throw std::invalid_argument("Unpaired Unicode surrogate");c=0x10000+((c-0xd800)<<10)+(low-0xdc00); }
            else if(c>=0xdc00&&c<=0xdfff)throw std::invalid_argument("Unpaired Unicode surrogate");
        }
        if(c>0x10ffff||(c>=0xd800&&c<=0xdfff))throw std::invalid_argument("Invalid Unicode scalar");
        if(c<0x80)out+=static_cast<char>(c);
        else if(c<0x800){out+=static_cast<char>(0xc0|(c>>6));out+=static_cast<char>(0x80|(c&63));}
        else if(c<0x10000){out+=static_cast<char>(0xe0|(c>>12));out+=static_cast<char>(0x80|((c>>6)&63));out+=static_cast<char>(0x80|(c&63));}
        else {out+=static_cast<char>(0xf0|(c>>18));out+=static_cast<char>(0x80|((c>>12)&63));out+=static_cast<char>(0x80|((c>>6)&63));out+=static_cast<char>(0x80|(c&63));}
    }
    return out;
}
inline std::optional<std::wstring> FromUtf8(std::string_view value) {
    std::wstring out;
    for(std::size_t i=0;i<value.size();) {
        auto first=static_cast<unsigned char>(value[i++]);std::uint32_t c{};int extra{};
        if(first<0x80)c=first;
        else if(first>=0xc2&&first<=0xdf){c=first&31;extra=1;}
        else if(first>=0xe0&&first<=0xef){c=first&15;extra=2;}
        else if(first>=0xf0&&first<=0xf4){c=first&7;extra=3;}
        else return std::nullopt;
        if(value.size()-i<static_cast<std::size_t>(extra))return std::nullopt;
        for(int n=0;n<extra;++n){auto b=static_cast<unsigned char>(value[i++]);if((b&0xc0)!=0x80)return std::nullopt;c=(c<<6)|(b&63);}
        if((extra==1&&c<0x80)||(extra==2&&c<0x800)||(extra==3&&c<0x10000)||c>0x10ffff||(c>=0xd800&&c<=0xdfff))return std::nullopt;
        if constexpr(sizeof(wchar_t)==2){if(c>=0x10000){c-=0x10000;out+=static_cast<wchar_t>(0xd800+(c>>10));out+=static_cast<wchar_t>(0xdc00+(c&1023));}else out+=static_cast<wchar_t>(c);}
        else out+=static_cast<wchar_t>(c);
    }
    return out;
}
namespace Detail {
inline bool Identifier(std::wstring_view s) {
    if(!CKWTQuest::ValidQuestId(s)||!((s[0]>=L'a'&&s[0]<=L'z')||(s[0]>=L'A'&&s[0]<=L'Z')||s[0]==L'_'))return false;
    std::wstring lower(s);for(auto& c:lower)if(c>=L'A'&&c<=L'Z')c+=L'a'-L'A';
    for(auto word:{L"if",L"else",L"elseif",L"endif",L"while",L"endwhile",L"return",L"function",L"endfunction",L"event",L"endevent",L"property",L"auto",L"const",L"native",L"global",L"self",L"parent",L"none",L"true",L"false",L"bool",L"int",L"float",L"string",L"var",L"scriptname",L"extends",L"as",L"new",L"state",L"endstate",L"import"})if(lower==word)return false;
    return true;
}
inline bool Text(std::wstring_view s,std::size_t maximum,bool multiline=false) {
    if(s.size()>maximum)return false;
    try { (void)ToUtf8(s); }catch(...){return false;}
    for(wchar_t c:s)if(c==0||((c<32||(c>=127&&c<=159)||c==0x2028||c==0x2029)&&!(multiline&&(c==L'\n'||c==L'\r'||c==L'\t'))))return false;
    return true;
}
inline bool Structural(const Document& d) {
    if(!CKWTQuest::ValidQuestId(d.questEditorId)||d.nodes.size()>MaxNodes||d.edges.size()>MaxEdges||!d.nextId)return false;
    std::set<std::uint32_t> ids;
    for(const auto& n:d.nodes) {
        if(!n.id||n.id>=d.nextId||!ids.insert(n.id).second||static_cast<unsigned>(n.kind)>7||static_cast<unsigned>(n.action)>=ActionKindCount||
            !std::isfinite(n.x)||!std::isfinite(n.y)||std::abs(n.x)>1000000||std::abs(n.y)>1000000||
            !Text(n.title,256)||!Text(n.text,65536,true)||!Text(n.binding,99))return false;
        if(n.reference&&(!CKWTQuest::Valid(*n.reference)||n.reference->kind!=CKWTQuest::CardKind::Reference))return false;
    }
    for(const auto& e:d.edges)if(!e.from||!e.to||static_cast<unsigned>(e.kind)>3||!Text(e.label,256))return false;
    return true;
}
inline bool Executable(NodeKind k){return k==NodeKind::Action||k==NodeKind::Condition;}
inline bool Flow(EdgeKind k){return k!=EdgeKind::Data;}
inline void Issue(std::vector<Diagnostic>& out,Severity s,std::uint32_t id,std::wstring message){out.push_back({s,id,std::move(message)});}
inline std::optional<NodeKind> TargetKind(ActionKind k){switch(k){case ActionKind::SetStage:return NodeKind::Stage;case ActionKind::ShowObjective:case ActionKind::HideObjective:case ActionKind::CompleteObjective:case ActionKind::FailObjective:return NodeKind::Objective;case ActionKind::StartScene:case ActionKind::StopScene:return NodeKind::Scene;case ActionKind::ForceAliasTo:case ActionKind::ClearAlias:return NodeKind::Alias;default:return std::nullopt;}}
// The single typed-action code generator. Callers validate targets first;
// property uses are reported in emission order (fragment preview, coverage).
using PropertyUse=std::function<void(std::wstring type,std::wstring name,bool nativeAlias)>;
inline std::wstring ActionStatement(const Node& n,const Node* target,const PropertyUse& use){
    const auto objective=[&](std::wstring_view call,std::wstring_view value){return std::wstring(call)+L"("+std::to_wstring(target->index)+L", "+std::wstring(value)+L")";};
    switch(n.action){
    case ActionKind::SetStage:return L"SetStage("+std::to_wstring(target->index)+L")";
    case ActionKind::ShowObjective:return objective(L"SetObjectiveDisplayed",L"true");
    case ActionKind::HideObjective:return objective(L"SetObjectiveDisplayed",L"false");
    case ActionKind::CompleteObjective:return objective(L"SetObjectiveCompleted",L"true");
    case ActionKind::FailObjective:return objective(L"SetObjectiveFailed",L"true");
    case ActionKind::StartScene:case ActionKind::StopScene:use(L"Scene",target->binding,false);return target->binding+(n.action==ActionKind::StartScene?L".Start()":L".Stop()");
    case ActionKind::ForceAliasTo:use(L"ReferenceAlias",L"Alias_"+target->binding,true);use(L"ObjectReference",n.binding,false);return L"Alias_"+target->binding+L".ForceRefTo("+n.binding+L")";
    case ActionKind::ClearAlias:use(L"ReferenceAlias",L"Alias_"+target->binding,true);return L"Alias_"+target->binding+L".Clear()";
    case ActionKind::CompleteAllObjectives:return L"CompleteAllObjectives()";
    case ActionKind::FailAllObjectives:return L"FailAllObjectives()";
    case ActionKind::CompleteQuest:return L"CompleteQuest()";
    case ActionKind::StopQuest:return L"Stop()";
    case ActionKind::CustomFragment:return n.text;
    }
    return {};
}
inline bool Expression(std::wstring_view s){if(s.empty()||s.size()>4096)return false;int level=0;bool quoted=false,escape=false;for(wchar_t c:s){if(c==L'\r'||c==L'\n'||c==L';')return false;if(escape){escape=false;continue;}if(c==L'\\'&&quoted){escape=true;continue;}if(c==L'"'){quoted=!quoted;continue;}if(!quoted){if(c==L'(')++level;if(c==L')'&&--level<0)return false;}}return level==0&&!quoted&&!escape;}
}
inline Node& AddNode(Document& d,NodeKind kind,double x,double y) {
    if(d.nodes.size()>=MaxNodes||!d.nextId||d.nextId==UINT32_MAX||!std::isfinite(x)||!std::isfinite(y)||std::abs(x)>1000000||std::abs(y)>1000000)throw std::length_error("Graph node or coordinate limit");
    Node n;n.id=d.nextId++;n.kind=kind;n.title=Name(kind);n.x=x;n.y=y;
    if(kind==NodeKind::Stage||kind==NodeKind::Objective||kind==NodeKind::Alias){std::set<unsigned> used;for(const auto& old:d.nodes)if(old.kind==kind)used.insert(old.index);unsigned index=kind==NodeKind::Stage?10:0;while(used.contains(index)&&index<65535)index+=kind==NodeKind::Stage?10:1;if(index>=65535)throw std::length_error("No free native index");n.index=static_cast<std::uint16_t>(index);}
    if(kind==NodeKind::Alias)n.binding=L"Alias"+std::to_wstring(n.index);
    if(kind==NodeKind::Scene)n.binding=L"Scene"+std::to_wstring(n.id);
    if(kind==NodeKind::Stage)n.entry=std::none_of(d.nodes.begin(),d.nodes.end(),[](const auto& v){return v.entry;});
    d.nodes.push_back(std::move(n));return d.nodes.back();
}
inline bool AddEdge(Document& d,std::uint32_t from,std::uint32_t to,EdgeKind kind,std::wstring label){
    if(d.edges.size()>=MaxEdges||!d.Find(from)||!d.Find(to)||static_cast<unsigned>(kind)>3||!Detail::Text(label,256))return false;
    Edge edge{from,to,kind,std::move(label)};if(std::any_of(d.edges.begin(),d.edges.end(),[&](const Edge& e){return e.from==from&&e.to==to&&e.kind==kind;}))return false;
    d.edges.push_back(std::move(edge));return true;
}
inline void RemoveNodes(Document& d,const std::vector<std::uint32_t>& ids){std::set<std::uint32_t> remove(ids.begin(),ids.end());std::erase_if(d.nodes,[&](const Node& n){return remove.contains(n.id);});std::erase_if(d.edges,[&](const Edge& e){return remove.contains(e.from)||remove.contains(e.to);});for(auto& n:d.nodes)if(remove.contains(n.target))n.target=0;}
inline std::vector<Diagnostic> Validate(const Document& d){
    std::vector<Diagnostic> out;
    if(!Detail::Structural(d)){Detail::Issue(out,Severity::Error,0,L"Malformed graph, unsupported Unicode or exceeded document limits.");return out;}
    std::map<std::pair<NodeKind,unsigned>,std::uint32_t> indexes;std::map<std::wstring,std::uint32_t> aliases;
    auto error=[&](auto id,auto text){Detail::Issue(out,Severity::Error,id,text);};
    auto warning=[&](auto id,auto text){Detail::Issue(out,Severity::Warning,id,text);};
    for(const auto& n:d.nodes){
        if(n.kind==NodeKind::Stage||n.kind==NodeKind::Objective||n.kind==NodeKind::Alias){if(!indexes.emplace(std::make_pair(n.kind,n.index),n.id).second)error(n.id,L"Duplicate native index within this node kind.");}
        if(n.kind==NodeKind::Stage&&n.index==65535)error(n.id,L"Stage65535 is CK's None sentinel; choose an actual stage.");
        if(n.kind==NodeKind::Alias){if(!CKWTQuest::ValidQuestId(n.binding))error(n.id,L"Alias binding must be its native alias name (identifier).");else {auto lower=n.binding;for(auto& c:lower)if(c>=L'A'&&c<=L'Z')c+=L'a'-L'A';if(!aliases.emplace(lower,n.id).second)error(n.id,L"Duplicate alias name.");}if(!n.reference)warning(n.id,L"No forced-reference card; configure this alias's native fill method in CK.");}
        if(n.kind==NodeKind::Scene&&!Detail::Identifier(n.binding))error(n.id,L"Name the native Scene property using a valid Papyrus identifier.");
        if(n.kind==NodeKind::Dialogue&&n.text.empty())warning(n.id,L"Dialogue has no response text; author responses and voice settings in its native editor.");
        if(n.kind==NodeKind::Condition&&!Detail::Expression(n.text))error(n.id,L"Enter a single balanced Papyrus Boolean expression for this condition.");
        if(n.kind==NodeKind::Action){
            if(auto expected=Detail::TargetKind(n.action)){auto target=d.Find(n.target);if(!target||target->kind!=*expected)error(n.id,L"Action target is missing or has the wrong node type.");}
            if(n.action==ActionKind::ForceAliasTo){if(!Detail::Identifier(n.binding))error(n.id,L"Name an ObjectReference property for Force alias; reference display labels are not script identifiers.");if(!n.reference)warning(n.id,L"Bind the ObjectReference property in CK; no reference card is attached.");}
            if(n.action==ActionKind::CustomFragment&&n.text.empty())error(n.id,L"Custom fragment is empty.");
        }
    }
    for(const auto& e:d.edges){auto a=d.Find(e.from),b=d.Find(e.to);if(!a||!b){error(e.from,L"Link points to a missing node.");continue;}if((e.kind==EdgeKind::True||e.kind==EdgeKind::False)&&a->kind!=NodeKind::Condition)error(e.from,L"True/False links must start at a condition.");if(e.kind==EdgeKind::Flow&&a->kind==NodeKind::Condition)error(e.from,L"A condition needs True/False outputs, not an unconditional Flow output.");}
    // Only executable subgraph cycles are invalid: native quest-stage loops are legitimate.
    std::map<std::uint32_t,unsigned> degrees;std::map<std::uint32_t,std::vector<std::uint32_t>> outgoing;
    for(const auto& n:d.nodes)if(Detail::Executable(n.kind))degrees[n.id]=0;
    for(const auto& e:d.edges)if(Detail::Flow(e.kind)&&degrees.contains(e.from)&&degrees.contains(e.to)){++degrees[e.to];outgoing[e.from].push_back(e.to);}
    std::vector<std::uint32_t> ready;for(auto [id,degree]:degrees)if(!degree)ready.push_back(id);
    std::size_t processed=0;while(!ready.empty()){auto id=ready.back();ready.pop_back();++processed;for(auto to:outgoing[id])if(--degrees[to]==0)ready.push_back(to);}
    if(processed<degrees.size())for(auto [id,degree]:degrees)if(degree){error(id,L"Action/condition cycle cannot be emitted as a finite fragment; use an explicit Set stage action.");break;}
    std::set<std::uint32_t> reached;std::vector<std::uint32_t> pending;for(const auto& n:d.nodes)if(n.entry)pending.push_back(n.id);
    while(!pending.empty()){auto id=pending.back();pending.pop_back();if(!reached.insert(id).second)continue;for(const auto& e:d.edges)if(e.from==id&&Detail::Flow(e.kind))pending.push_back(e.to);}
    if(!d.nodes.empty()&&reached.empty())warning(0,L"No graph entry is marked. This diagram cannot describe a reachable explicit flow.");
    for(const auto& n:d.nodes)if(n.kind!=NodeKind::Note&&n.kind!=NodeKind::Alias&&n.kind!=NodeKind::Objective&&!reached.contains(n.id))warning(n.id,L"Not reached by this diagram's explicit flow; this does not prove CK/Papyrus cannot reach it.");
    return out;
}
inline bool HasErrors(const std::vector<Diagnostic>& d){return std::any_of(d.begin(),d.end(),[](const auto& v){return v.severity==Severity::Error;});}

namespace Detail {
struct Writer {
    std::string data="CKWT Quest Graph 1\n";
    template<class T>void Number(T value){char text[64];auto result=std::to_chars(text,text+sizeof(text),value);if(result.ec!=std::errc{})throw std::invalid_argument("Cannot encode graph number");data.append(text,result.ptr);data+='\n';}
    void String(std::wstring_view text){auto bytes=ToUtf8(text);data+=std::to_string(bytes.size());data+=':';data+=bytes;data+='\n';if(data.size()>MaxPayloadBytes)throw std::length_error("Graph exceeds8MiB");}
};
struct Reader {
    std::string_view rest;
    template<class T>bool Number(T& value){auto pos=rest.find('\n');if(pos==std::string_view::npos||pos==0||pos>63)return false;auto token=rest.substr(0,pos);auto result=std::from_chars(token.data(),token.data()+token.size(),value);if(result.ec!=std::errc{}||result.ptr!=token.data()+token.size())return false;rest.remove_prefix(pos+1);return true;}
    bool String(std::wstring& value,std::size_t max=65536){auto pos=rest.find(':');if(pos==std::string_view::npos||!pos||pos>8)return false;std::size_t n{};auto result=std::from_chars(rest.data(),rest.data()+pos,n);if(result.ec!=std::errc{}||result.ptr!=rest.data()+pos||n>max*4)return false;rest.remove_prefix(pos+1);if(rest.size()<=n||rest[n]!='\n')return false;auto decoded=FromUtf8(rest.substr(0,n));if(!decoded||decoded->size()>max)return false;value=std::move(*decoded);rest.remove_prefix(n+1);return true;}
};
}
inline std::string Encode(const Document& d){
    if(!Detail::Structural(d))throw std::invalid_argument("Unsafe graph structure");Detail::Writer w;w.String(d.questEditorId);w.Number(d.nextId);w.Number(d.nodes.size());
    for(const auto& n:d.nodes){w.Number(n.id);w.Number(static_cast<int>(n.kind));w.String(n.title);w.String(n.text);w.String(n.binding);w.Number(n.index);w.Number(n.x);w.Number(n.y);w.Number(n.entry?1:0);w.Number(n.terminal?1:0);w.Number(n.target);w.Number(static_cast<int>(n.action));w.String(n.reference?*CKWTQuest::Encode(*n.reference):L"");}
    w.Number(d.edges.size());for(const auto& e:d.edges){w.Number(e.from);w.Number(e.to);w.Number(static_cast<int>(e.kind));w.String(e.label);}if(w.data.size()>MaxPayloadBytes)throw std::length_error("Graph exceeds8MiB");return w.data;
}
inline std::optional<Document> Decode(std::string_view text,std::wstring* error){
    auto fail=[&]()->std::optional<Document>{if(error)*error=L"Unsupported or malformed quest workspace; nothing was changed.";return std::nullopt;};
    constexpr std::string_view header="CKWT Quest Graph 1\n";if(text.size()>MaxPayloadBytes||!text.starts_with(header))return fail();text.remove_prefix(header.size());Detail::Reader r{text};Document d;std::size_t count{};
    if(!r.String(d.questEditorId,99)||!r.Number(d.nextId)||!r.Number(count)||count>MaxNodes)return fail();
    for(std::size_t i=0;i<count;++i){Node n;int kind{},action{},entry{},terminal{};std::wstring ref;
        if(!r.Number(n.id)||!r.Number(kind)||kind<0||kind>7||!r.String(n.title,256)||!r.String(n.text)||!r.String(n.binding,99)||!r.Number(n.index)||!r.Number(n.x)||!r.Number(n.y)||!r.Number(entry)||entry<0||entry>1||!r.Number(terminal)||terminal<0||terminal>1||!r.Number(n.target)||!r.Number(action)||action<0||action>=static_cast<int>(ActionKindCount)||!r.String(ref,CKWTQuest::MaxPayloadCharacters))return fail();
        n.kind=static_cast<NodeKind>(kind);n.action=static_cast<ActionKind>(action);n.entry=entry!=0;n.terminal=terminal!=0;if(!ref.empty()){n.reference=CKWTQuest::Decode(ref);if(!n.reference)return fail();}d.nodes.push_back(std::move(n));}
    if(!r.Number(count)||count>MaxEdges)return fail();for(std::size_t i=0;i<count;++i){Edge e;int kind{};if(!r.Number(e.from)||!r.Number(e.to)||!r.Number(kind)||kind<0||kind>3||!r.String(e.label,256))return fail();e.kind=static_cast<EdgeKind>(kind);d.edges.push_back(std::move(e));}
    if(!r.rest.empty()||!Detail::Structural(d))return fail();return d;
}
inline std::string CopySelection(const Document& d,const std::vector<std::uint32_t>& ids){Document subset;subset.questEditorId=d.questEditorId;subset.nextId=d.nextId;std::set<std::uint32_t> keep(ids.begin(),ids.end());for(auto n:d.nodes)if(keep.contains(n.id)){if(!keep.contains(n.target))n.target=0;subset.nodes.push_back(std::move(n));}for(const auto& e:d.edges)if(keep.contains(e.from)&&keep.contains(e.to))subset.edges.push_back(e);return Encode(subset);}
inline std::vector<std::uint32_t> PasteSelection(Document& d,std::string_view text,double dx,double dy,std::wstring* error){
    auto source=Decode(text,error);if(!source||source->nodes.empty()||!Detail::Structural(d))return {};auto next=d;std::map<std::uint32_t,std::uint32_t> remap;std::vector<std::uint32_t> result;
    try {for(const auto& n:source->nodes){bool collision=std::any_of(next.nodes.begin(),next.nodes.end(),[&](const Node& old){return old.kind==n.kind&&old.index==n.index;});auto& created=AddNode(next,n.kind);auto id=created.id;auto index=created.index;created=n;created.id=id;if(collision&&(n.kind==NodeKind::Stage||n.kind==NodeKind::Objective||n.kind==NodeKind::Alias))created.index=index;created.x+=dx;created.y+=dy;created.entry=n.entry&&d.nodes.empty();remap[n.id]=id;result.push_back(id);}
        for(auto id:result){auto& n=*next.Find(id);n.target=remap.contains(n.target)?remap[n.target]:0;if(n.kind==NodeKind::Alias){std::wstring base=n.binding;unsigned suffix=2;auto duplicate=[&](){return std::any_of(next.nodes.begin(),next.nodes.end(),[&](const auto& other){return other.id!=n.id&&other.kind==NodeKind::Alias&&other.binding==n.binding;});};while(duplicate())n.binding=base+L"_"+std::to_wstring(suffix++);}}
        for(auto e:source->edges){e.from=remap.at(e.from);e.to=remap.at(e.to);if(!AddEdge(next,e.from,e.to,e.kind,e.label))throw std::length_error("Paste link limit");}
        if(!Detail::Structural(next))throw std::invalid_argument("Paste coordinate limit");d=std::move(next);return result;
    }catch(const std::exception&){if(error)*error=L"Paste exceeds workspace limits or contains invalid links; nothing was changed.";return {};}
}
inline bool History::Commit(Document next){if(!Detail::Structural(next))throw std::invalid_argument("Unsafe graph transaction");if(next==current)return false;if(!Detail::Structural(current)){Reset(std::move(next));return true;}undo.push_back(current);if(undo.size()>64)undo.erase(undo.begin());redo.clear();current=std::move(next);return true;}
inline bool History::Undo(){if(undo.empty())return false;redo.push_back(std::move(current));current=std::move(undo.back());undo.pop_back();return true;}
inline bool History::Redo(){if(redo.empty())return false;undo.push_back(std::move(current));current=std::move(redo.back());redo.pop_back();return true;}
inline void History::Reset(Document next){if(!Detail::Structural(next))throw std::invalid_argument("Unsafe graph document");current=std::move(next);undo.clear();redo.clear();}

// Emission for a document whose Validate() result has no errors. Callers that
// emit several fragments from one snapshot (build checklist) validate once.
namespace Detail {
inline FragmentResult EmitFragment(const Document& d,std::uint32_t sourceNode,std::vector<Diagnostic> diagnostics){
    FragmentResult result;result.diagnostics=std::move(diagnostics);
    auto source=d.Find(sourceNode);if(!source){Detail::Issue(result.diagnostics,Severity::Error,sourceNode,L"Select a fragment source node.");return result;}
    std::wstring body;std::set<std::wstring> requirements;std::set<std::uint32_t> stack;bool failed=false;
    std::vector<SourceLine> bodyMap;
    std::uint32_t bodyLine=1;
    const auto lower=[](std::wstring value){for(auto& c:value)if(c>=L'A'&&c<=L'Z')c+=L'a'-L'A';return value;};
    const auto require=[&](std::wstring type,std::wstring name,std::uint32_t node,bool nativeAlias=false){
        const auto key=lower(name);
        auto found=std::find_if(result.properties.begin(),result.properties.end(),[&](const auto& p){return lower(p.name)==key;});
        if(found==result.properties.end()){result.properties.push_back({std::move(type),std::move(name),{node},nativeAlias});return;}
        if(lower(found->type)!=lower(type)) {
            Detail::Issue(result.diagnostics,Severity::Error,node,L"Property name '"+name+L"' conflicts case-insensitively between "+found->type+L" and "+type+L".");
            for(auto usage:found->nodes)Detail::Issue(result.diagnostics,Severity::Error,usage,L"Conflicting generated property type for '"+found->name+L"'.");
            failed=true;return;
        }
        if(std::find(found->nodes.begin(),found->nodes.end(),node)==found->nodes.end())found->nodes.push_back(node);
        found->nativeAlias=found->nativeAlias||nativeAlias;
    };
    auto indent=[](int depth){return std::wstring(static_cast<std::size_t>(depth)*4,L' ');};
    auto line=[&](int depth,const std::wstring& text,std::uint32_t node){
        if(body.size()+text.size()+static_cast<std::size_t>(depth)*4+2>65536){failed=true;return;}
        const auto emitted=indent(depth)+text+L"\r\n";
        bodyMap.push_back({bodyLine,node});
        for(std::size_t i=0;i<emitted.size();++i)if(emitted[i]==L'\r'||emitted[i]==L'\n'){
            if(emitted[i]==L'\r'&&i+1<emitted.size()&&emitted[i+1]==L'\n')++i;
            ++bodyLine;if(i+1<emitted.size())bodyMap.push_back({bodyLine,node});
        }
        body+=emitted;
    };
    std::function<void(const Node&,int)> emit;
    std::function<void(const Node&,EdgeKind,int)> outputs=[&](const Node& node,EdgeKind kind,int depth){for(const auto& e:d.edges){if(failed)break;if(e.from==node.id&&e.kind==kind){auto target=d.Find(e.to);if(target&&Detail::Executable(target->kind))emit(*target,depth);}}};
    emit=[&](const Node& n,int depth){if(failed||depth>128||stack.size()>=128||!stack.insert(n.id).second){failed=true;return;}
        if(n.kind==NodeKind::Condition){result.manualDependencyNodes.push_back(n.id);line(depth,L"If "+n.text,n.id);outputs(n,EdgeKind::True,depth+1);if(std::any_of(d.edges.begin(),d.edges.end(),[&](const Edge& e){return e.from==n.id&&e.kind==EdgeKind::False;})){line(depth,L"Else",n.id);outputs(n,EdgeKind::False,depth+1);}line(depth,L"EndIf",n.id);}
        else if(n.kind==NodeKind::Action){
            if(n.action==ActionKind::CustomFragment)result.manualDependencyNodes.push_back(n.id);
            const auto code=Detail::ActionStatement(n,d.Find(n.target),[&](std::wstring type,std::wstring name,bool nativeAlias){
                requirements.insert(type+L" Property "+name+L" Auto"+(nativeAlias?L" ; CK-generated quest alias":L""));require(std::move(type),std::move(name),n.id,nativeAlias);});
            line(depth,code,n.id);outputs(n,EdgeKind::Flow,depth);
        }
        stack.erase(n.id);
    };
    if(Detail::Executable(source->kind))emit(*source,0);else outputs(*source,EdgeKind::Flow,0);
    if(failed||body.size()>65536){if(!HasErrors(result.diagnostics))Detail::Issue(result.diagnostics,Severity::Error,sourceNode,L"Fragment expansion exceeds safe depth/size; simplify the explicit action flow.");return result;}
    if(body.empty()){Detail::Issue(result.diagnostics,Severity::Warning,sourceNode,L"No explicit actions are attached. Stage/scene links alone do not execute a native quest transition.");return result;}
    result.code=L"; Quest-context fragment for "+d.questEditorId+L". Review and compile in CK.\r\n";
    result.sourceMap.push_back({1,sourceNode});
    std::uint32_t prefixLines=1;
    for(const auto& property:requirements){result.code+=L"; Requires "+property+L"\r\n";result.sourceMap.push_back({++prefixLines,sourceNode});}
    for(auto mapped:bodyMap){mapped.line+=prefixLines;result.sourceMap.push_back(mapped);}
    std::sort(result.manualDependencyNodes.begin(),result.manualDependencyNodes.end());
    result.manualDependencyNodes.erase(std::unique(result.manualDependencyNodes.begin(),result.manualDependencyNodes.end()),result.manualDependencyNodes.end());
    result.code+=body;result.ok=true;return result;
}
}
inline FragmentResult CompileFragment(const Document& d,std::uint32_t sourceNode){
    auto diagnostics=Validate(d);
    if(HasErrors(diagnostics)){FragmentResult result;result.diagnostics=std::move(diagnostics);return result;}
    return Detail::EmitFragment(d,sourceNode,std::move(diagnostics));
}
inline Document EmptyTemplate(std::wstring questEditorId){Document d;d.questEditorId=std::move(questEditorId);if(!Detail::Structural(d))throw std::invalid_argument("Quest Editor ID required");return d;}
inline Document StationJourneyTemplate(std::wstring questEditorId){
    auto d=EmptyTemplate(std::move(questEditorId));auto add=[&](NodeKind kind,std::wstring title,double x,double y){auto& n=AddNode(d,kind,x,y);n.title=std::move(title);return n.id;};
    auto intro=add(NodeKind::Stage,L"Speak to the attendant",20,30);d.Find(intro)->index=10;
    auto board=add(NodeKind::Stage,L"Board the train",330,30);d.Find(board)->index=20;
    auto arrival=add(NodeKind::Stage,L"Reach the destination",640,30);d.Find(arrival)->index=30;d.Find(arrival)->terminal=true;
    auto objective=add(NodeKind::Objective,L"Travel to the next station",20,230);d.Find(objective)->index=10;
    auto attendant=add(NodeKind::Alias,L"Attendant",20,430);d.Find(attendant)->binding=L"Attendant";
    auto scene=add(NodeKind::Scene,L"Ticket conversation",330,230);d.Find(scene)->binding=L"IntroScene";
    auto speech=add(NodeKind::Dialogue,L"Attendant response",640,230);d.Find(speech)->text=L"The next train is ready. Board when you are ready to depart.";
    auto show=add(NodeKind::Action,L"Show travel objective",20,130);d.Find(show)->action=ActionKind::ShowObjective;d.Find(show)->target=objective;
    auto start=add(NodeKind::Action,L"Start ticket scene",330,130);d.Find(start)->action=ActionKind::StartScene;d.Find(start)->target=scene;
    auto complete=add(NodeKind::Action,L"Complete travel objective",640,130);d.Find(complete)->action=ActionKind::CompleteObjective;d.Find(complete)->target=objective;
    AddEdge(d,intro,show);AddEdge(d,board,start);AddEdge(d,arrival,complete);AddEdge(d,intro,board,EdgeKind::Flow,L"Native dialogue end sets stage20");AddEdge(d,board,arrival,EdgeKind::Flow,L"Native arrival event sets stage30");AddEdge(d,scene,speech);AddEdge(d,attendant,scene,EdgeKind::Data,L"Native scene actor alias");
    auto note=add(NodeKind::Note,L"Native integration",20,560);d.Find(note)->text=L"This template creates an authoring plan, not an autonomous runtime. Create native stages/objectives/aliases/scene and attach generated snippets in CK. Native dialogue end must set stage20; train arrival must set stage30. Link these real events rather than treating diagram flow as execution.";
    return d;
}
} // namespace CKWTQuestGraph
