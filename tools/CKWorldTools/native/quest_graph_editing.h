// Deterministic draft editing only. These tools never write native CK records.
#pragma once
#include "quest_graph.h"
#include <queue>

namespace CKWTQuestEditing {
namespace G=CKWTQuestGraph;
inline constexpr double CardWidth=220,CardHeight=104,Gap=24;
struct Change {std::uint32_t node{};std::wstring reason,before,after;};
struct Preview {
    bool ok{};
    G::Document document;
    std::vector<Change> changes;
    std::vector<std::wstring> manualReview;
    std::wstring error;
};
enum class Kind {RenumberStage,RenumberObjective,RenameProperty,RenameAlias};
struct Request {Kind kind{};std::uint32_t node{},index{};std::wstring name;};
namespace Detail {
inline std::wstring Lower(std::wstring text){for(auto& c:text)if(c>=L'A'&&c<=L'Z')c+=L'a'-L'A';return text;}
inline std::wstring Label(const G::Node& n){auto out=std::wstring(G::Name(n.kind));if(n.kind==G::NodeKind::Stage||n.kind==G::NodeKind::Objective)out+=L" "+std::to_wstring(n.index);if(!n.title.empty())out+=L" — "+n.title;return out;}
inline bool Capture(const G::Document& source,G::Document& copy,std::wstring& error){try{auto bytes=G::Encode(source);auto decoded=G::Decode(bytes,&error);if(!decoded)return false;copy=std::move(*decoded);return true;}catch(...){error=L"The document exceeds safe workspace limits or contains unsupported text.";return false;}}
inline bool Overlap(double x,double y,const G::Node& b){return x<b.x+CardWidth+Gap&&x+CardWidth+Gap>b.x&&y<b.y+CardHeight+Gap&&y+CardHeight+Gap>b.y;}
struct Token {std::size_t begin{},end{};std::wstring lower;};
struct Tokens {bool ok=true;std::vector<Token> values;std::wstring syntax;};
inline bool Start(wchar_t c){return (c>=L'a'&&c<=L'z')||(c>=L'A'&&c<=L'Z')||c==L'_';}
inline bool Continue(wchar_t c){return Start(c)||(c>=L'0'&&c<=L'9');}
inline Tokens Lex(std::wstring_view text){
    Tokens result;result.syntax=text;
    for(std::size_t i=0;i<text.size();){
        if(text[i]==L';'){
            auto begin=i;
            if(i+1<text.size()&&text[i+1]==L'/'){auto end=text.find(L"/;",i+2);if(end==std::wstring_view::npos){result.ok=false;return result;}i=end+2;}
            else {auto end=text.find_first_of(L"\r\n",i+1);i=end==std::wstring_view::npos?text.size():end;}
            std::fill(result.syntax.begin()+static_cast<std::ptrdiff_t>(begin),result.syntax.begin()+static_cast<std::ptrdiff_t>(i),L' ');
        }else if(text[i]==L'"'){
            auto begin=i++;bool closed=false;while(i<text.size()){if(text[i]==L'\\'){if(i+1==text.size())break;i+=2;}else if(text[i++]==L'"'){closed=true;break;}}if(!closed){result.ok=false;return result;}std::fill(result.syntax.begin()+static_cast<std::ptrdiff_t>(begin),result.syntax.begin()+static_cast<std::ptrdiff_t>(i),L' ');
        }else if(Start(text[i])){auto begin=i++;while(i<text.size()&&Continue(text[i]))++i;result.values.push_back({begin,i,Lower(std::wstring(text.substr(begin,i-begin)))});}
        else ++i;
    }return result;
}
inline bool Space(std::wstring_view text){return std::all_of(text.begin(),text.end(),[](wchar_t c){return c==L' '||c==L'\t'||c==L'\r'||c==L'\n';});}
inline bool Foreign(std::wstring_view text,const Tokens& tokens,std::size_t at){
    text=tokens.syntax; // Ignore comment/string trivia when establishing qualification.
    auto previous=tokens.values[at].begin;while(previous&&Space(text.substr(previous-1,1)))--previous;
    if(!previous||text[previous-1]!=L'.')return false;
    if(!at||tokens.values[at-1].lower!=L"self"||!Space(text.substr(tokens.values[at-1].end,previous-1-tokens.values[at-1].end)))return true;
    auto start=tokens.values[at-1].begin;while(start&&Space(text.substr(start-1,1)))--start;return start&&text[start-1]==L'.';
}
inline bool Shadowed(std::wstring_view text,const Tokens& tokens,std::wstring_view oldName){
    text=tokens.syntax;
    for(std::size_t i=1;i<tokens.values.size();++i)if(tokens.values[i].lower==oldName&&!Foreign(text,tokens,i)){
        const auto& previous=tokens.values[i-1];auto gap=text.substr(previous.end,tokens.values[i].begin-previous.end);
        if(!Space(gap)&&gap!=L"[] "&&gap!=L"[]\t")continue;
        bool keyword=false;for(auto word:{L"if",L"elseif",L"while",L"return",L"not",L"and",L"or",L"as",L"new",L"else"})if(previous.lower==word)keyword=true;
        if(!keyword)return true; // A type/name, property, function or parameter declaration is ambiguous.
    }return false;
}
inline bool NamedArgument(const Tokens& tokens,std::size_t at){
    const std::wstring_view syntax=tokens.syntax;auto before=tokens.values[at].begin,after=tokens.values[at].end;
    while(before&&Space(syntax.substr(before-1,1)))--before;while(after<syntax.size()&&Space(syntax.substr(after,1)))++after;
    return before&&(syntax[before-1]==L'('||syntax[before-1]==L',')&&after<syntax.size()&&syntax[after]==L'='&&(after+1==syntax.size()||syntax[after+1]!=L'=');
}
struct Replacement {std::wstring text;bool foreign{},shadow{},namedArgument{};};
inline Replacement Replace(std::wstring_view text,const Tokens& tokens,std::wstring_view oldName,std::wstring_view newName){
    Replacement result;result.shadow=Shadowed(text,tokens,oldName);if(result.shadow){result.text=text;return result;}std::size_t previous{};
    for(std::size_t i=0;i<tokens.values.size();++i){const auto& token=tokens.values[i];if(token.lower!=oldName)continue;if(Foreign(text,tokens,i)){result.foreign=true;continue;}if(NamedArgument(tokens,i)){result.namedArgument=true;continue;}result.text.append(text.substr(previous,token.begin-previous));result.text+=newName;previous=token.end;}
    result.text.append(text.substr(previous));return result;
}
struct Property {std::wstring name,type;std::uint32_t node{};};
inline std::vector<Property> Properties(const G::Document& d){std::vector<Property> out;for(const auto& n:d.nodes){if(n.kind==G::NodeKind::Scene)out.push_back({n.binding,L"Scene",n.id});else if(n.kind==G::NodeKind::Alias)out.push_back({L"Alias_"+n.binding,L"ReferenceAlias",n.id});else if(n.kind==G::NodeKind::Action&&n.action==G::ActionKind::ForceAliasTo)out.push_back({n.binding,L"ObjectReference",n.id});}return out;}
inline bool Code(const G::Node& n){return n.kind==G::NodeKind::Condition||(n.kind==G::NodeKind::Action&&n.action==G::ActionKind::CustomFragment);}
inline bool NumericNative(const Tokens& tokens){for(const auto& token:tokens.values)for(auto name:{L"setstage",L"getstage",L"getstagedone",L"setobjectivedisplayed",L"setobjectivecompleted",L"setobjectivefailed",L"isobjectivedisplayed",L"isobjectivecompleted",L"isobjectivefailed"})if(token.lower==name)return true;return false;}
inline void ReviewCode(Preview& result,const G::Node& n,const Tokens& tokens){if(n.kind==G::NodeKind::Action&&n.action==G::ActionKind::CustomFragment)result.manualReview.push_back(Label(n)+L": arbitrary source may refer to native records, external scripts or dynamic names; review manually.");if(NumericNative(tokens))result.manualReview.push_back(Label(n)+L": raw stage/objective calls were preserved verbatim; numeric arguments and external/native dependencies require manual review.");}
inline std::wstring Clip(std::wstring_view text,std::size_t limit=4096){if(text.size()<=limit)return std::wstring(text);return std::wstring(text.substr(0,limit))+L"\r\n[preview abbreviated; full draft source is retained]";}
} // namespace Detail

inline Preview Layout(const G::Document& source,const std::vector<std::uint32_t>& selection={}){
    Preview result;if(!Detail::Capture(source,result.document,result.error))return result;
    const auto& d=result.document;const auto count=d.nodes.size();if(!count){result.error=L"The workspace has no cards to arrange.";return result;}
    std::map<std::uint32_t,std::size_t> index;for(std::size_t i=0;i<count;++i)index[d.nodes[i].id]=i;
    std::set<std::uint32_t> selected(selection.begin(),selection.end());for(auto id:selected)if(!index.contains(id)){result.error=L"The selected scope contains a card absent from this snapshot.";return result;}
    std::vector<bool> movable(count,selection.empty());for(std::size_t i=0;i<count;++i)if(selected.contains(d.nodes[i].id))movable[i]=true;
    std::vector<std::vector<std::size_t>> graph(count),reverse(count);
    auto edge=[&](std::uint32_t from,std::uint32_t to){if(!index.contains(from)||!index.contains(to))return;auto a=index.at(from),b=index.at(to);graph[a].push_back(b);};
    for(const auto& e:d.edges)edge(e.from,e.to);
    for(const auto& n:d.nodes)if(n.kind==G::NodeKind::Action&&n.target){if(n.action==G::ActionKind::SetStage)edge(n.id,n.target);else edge(n.target,n.id);}
    for(std::size_t i=0;i<count;++i){auto& row=graph[i];std::sort(row.begin(),row.end());row.erase(std::unique(row.begin(),row.end()),row.end());for(auto to:row)reverse[to].push_back(i);}
    // Iterative Kosaraju handles native stage cycles without recursive stack use.
    std::vector<bool> seen(count);std::vector<std::size_t> order;
    for(std::size_t root=0;root<count;++root)if(!seen[root]){seen[root]=true;std::vector<std::pair<std::size_t,std::size_t>> stack{{root,0}};while(!stack.empty()){auto& [at,next]=stack.back();if(next<graph[at].size()){auto to=graph[at][next++];if(!seen[to]){seen[to]=true;stack.emplace_back(to,0);}}else{order.push_back(at);stack.pop_back();}}}
    std::vector<std::size_t> component(count,count);std::size_t components{};
    for(auto it=order.rbegin();it!=order.rend();++it)if(component[*it]==count){std::vector<std::size_t> pending{*it};component[*it]=components;while(!pending.empty()){auto at=pending.back();pending.pop_back();for(auto to:reverse[at])if(component[to]==count){component[to]=components;pending.push_back(to);}}++components;}
    std::vector<std::set<std::size_t>> outgoing(components);std::vector<std::size_t> degree(components),layer(components),first(components,count),members(components);
    for(std::size_t i=0;i<count;++i){first[component[i]]=(std::min)(first[component[i]],i);++members[component[i]];for(auto to:graph[i])if(component[i]!=component[to]&&outgoing[component[i]].insert(component[to]).second)++degree[component[to]];}
    std::set<std::pair<std::size_t,std::size_t>> ready;for(std::size_t c=0;c<components;++c)if(!degree[c])ready.emplace(first[c],c);
    while(!ready.empty()){auto c=ready.begin()->second;ready.erase(ready.begin());for(auto to:outgoing[c]){layer[to]=(std::max)(layer[to],layer[c]+1);if(!--degree[to])ready.emplace(first[to],to);}}
    std::vector<std::size_t> sequence;double anchorX=1000000,anchorY=1000000;std::size_t minLayer=count,maxLayer{};
    for(std::size_t i=0;i<count;++i)if(movable[i]){sequence.push_back(i);anchorX=(std::min)(anchorX,d.nodes[i].x);anchorY=(std::min)(anchorY,d.nodes[i].y);minLayer=(std::min)(minLayer,layer[component[i]]);maxLayer=(std::max)(maxLayer,layer[component[i]]);}
    std::stable_sort(sequence.begin(),sequence.end(),[&](auto a,auto b){return layer[component[a]]<layer[component[b]];});
    anchorX=std::clamp(anchorX,-1000000.0,1000000.0-static_cast<double>(maxLayer-minLayer)*280.0);
    std::vector<G::Node> obstacles;for(std::size_t i=0;i<count;++i)if(!movable[i])obstacles.push_back(d.nodes[i]);
    std::map<std::size_t,double> nextY;
    for(auto at:sequence){auto& n=result.document.nodes[at];const auto rank=layer[component[at]];const auto x=anchorX+static_cast<double>(rank-minLayer)*280.0;auto [found,inserted]=nextY.emplace(rank,anchorY);(void)inserted;double y=found->second;bool wrapped=false,placed=false;
        for(std::size_t attempt=0;attempt<=count*2+2;++attempt){if(y>1000000){if(wrapped)break;y=-1000000;wrapped=true;}double next=y;for(const auto& obstacle:obstacles)if(Detail::Overlap(x,y,obstacle))next=(std::max)(next,obstacle.y+CardHeight+Gap);if(next==y){placed=true;break;}y=next;}
        if(!placed){result.error=L"No collision-free card position fits inside the workspace coordinate bound. Nothing was changed.";result.document=source;result.changes.clear();return result;}
        if(n.x!=x||n.y!=y){result.changes.push_back({n.id,L"Move card in dependency layout",L"("+std::to_wstring(n.x)+L", "+std::to_wstring(n.y)+L")",L"("+std::to_wstring(x)+L", "+std::to_wstring(y)+L")"});n.x=x;n.y=y;}obstacles.push_back(n);found->second=y+CardHeight+Gap;
    }
    std::size_t cycles{};for(auto n:members)if(n>1)++cycles;if(cycles)result.manualReview.push_back(std::to_wstring(cycles)+L" cyclic dependency group(s) were kept in one layer. Native stage cycles remain planning links; no execution semantics changed.");
    result.manualReview.push_back(L"Flow, branch, data and typed action-target dependencies determine layers. Card order, IDs, targets and all authored content remain unchanged.");
    if(!selection.empty())result.manualReview.push_back(L"Only selected cards move. Unselected cards remain fixed; existing overlaps between two fixed cards are outside this operation.");
    result.ok=true;return result;
}

inline Preview Refactor(const G::Document& source,const Request& request){
    Preview result;if(!Detail::Capture(source,result.document,result.error))return result;
    auto* selected=result.document.Find(request.node);if(!selected){result.error=L"Select an existing card to refactor.";return result;}
    const bool renumber=request.kind==Kind::RenumberStage||request.kind==Kind::RenumberObjective;
    const auto expected=request.kind==Kind::RenumberStage?G::NodeKind::Stage:G::NodeKind::Objective;
    if(renumber){if(selected->kind!=expected){result.error=L"The selected card has the wrong kind for this renumber operation.";return result;}if(request.index>65535||(expected==G::NodeKind::Stage&&request.index==65535)){result.error=L"Use an index from 0 to 65535; stage 65535 is CK's None sentinel and is unavailable.";return result;}for(const auto& n:source.nodes)if(n.id!=selected->id&&n.kind==expected&&n.index==request.index){result.error=L"Another card of this native kind already uses that index.";return result;}
        if(selected->index!=request.index){auto before=std::to_wstring(selected->index);selected->index=static_cast<std::uint16_t>(request.index);result.changes.push_back({selected->id,L"Renumber "+std::wstring(G::Name(expected)),before,std::to_wstring(request.index)});for(const auto& n:source.nodes)if(n.kind==G::NodeKind::Action&&n.target==selected->id)result.changes.push_back({n.id,L"Typed target ID preserved; regenerated call uses the new index",before,std::to_wstring(request.index)});}
    }else{
        std::wstring oldName,newName,type;
        if(request.kind==Kind::RenameAlias){if(selected->kind!=G::NodeKind::Alias){result.error=L"Select a native Alias card for alias renaming.";return result;}if(!CKWTQuest::ValidQuestId(request.name)){result.error=L"Use a native alias shortname of at most 99 ASCII identifier characters (generated property is Alias_Name).";return result;}oldName=L"Alias_"+selected->binding;newName=L"Alias_"+request.name;type=L"ReferenceAlias";}
        else if(request.kind==Kind::RenameProperty){if(selected->kind==G::NodeKind::Scene){oldName=selected->binding;type=L"Scene";}else if(selected->kind==G::NodeKind::Action&&selected->action==G::ActionKind::ForceAliasTo){oldName=selected->binding;type=L"ObjectReference";}else{result.error=L"Select a Scene card or Force alias action to rename its typed Papyrus property.";return result;}newName=request.name;}
        else {result.error=L"Unsupported refactor operation.";return result;}
        if(request.kind!=Kind::RenameAlias&&(!G::Detail::Identifier(newName)||!G::Detail::Identifier(oldName))){result.error=L"Property names must be valid Papyrus identifiers, at most 99 characters, and cannot be language keywords.";return result;}
        const auto oldKey=Detail::Lower(oldName),newKey=Detail::Lower(newName);auto properties=Detail::Properties(source);
        for(const auto& p:properties){auto key=Detail::Lower(p.name);if(key==oldKey&&p.type!=type){result.error=L"The old identifier is shared by incompatible property types. Resolve that ambiguity first.";return result;}if(key==newKey&&key!=oldKey){result.error=L"The new identifier already belongs to another property (names are case-insensitive).";return result;}}
        for(const auto& n:source.nodes)if(Detail::Code(n)){auto tokens=Detail::Lex(n.text);if(!tokens.ok){result.error=L"Unterminated comment or string in "+Detail::Label(n)+L". Repair it before token-aware renaming.";return result;}for(std::size_t i=1;i<tokens.values.size();++i)if(tokens.values[i-1].lower==L"property"&&tokens.values[i].lower==newKey&&newKey!=oldKey){result.error=L"The new identifier is declared by custom Papyrus source. Review that dependency before renaming.";return result;}}
        for(auto& n:result.document.nodes){if(request.kind==Kind::RenameAlias&&n.id==request.node){auto before=n.binding;n.binding=request.name;if(before!=n.binding)result.changes.push_back({n.id,L"Rename native alias shortname; generated property uses Alias_ prefix",before,n.binding});}
            if(request.kind==Kind::RenameProperty&&((n.kind==G::NodeKind::Scene&&type==L"Scene")||(n.kind==G::NodeKind::Action&&n.action==G::ActionKind::ForceAliasTo&&type==L"ObjectReference"))&&Detail::Lower(n.binding)==oldKey){auto before=n.binding;n.binding=newName;if(before!=n.binding)result.changes.push_back({n.id,L"Rename typed "+type+L" property",before,n.binding});}
            if(Detail::Code(n)){auto tokens=Detail::Lex(n.text);auto replacement=Detail::Replace(n.text,tokens,oldKey,newName);if(replacement.foreign)result.manualReview.push_back(Detail::Label(n)+L": qualified foreign member uses were preserved; their ownership cannot be proven.");if(replacement.namedArgument)result.manualReview.push_back(Detail::Label(n)+L": matching named-argument labels were preserved; callee parameter names are not this graph's properties.");if(replacement.shadow)result.manualReview.push_back(Detail::Label(n)+L": a declaration may shadow the property identifier; this entire source field was preserved for manual review.");if(replacement.text!=n.text){result.changes.push_back({n.id,L"Replace exact known/self Papyrus identifier tokens outside comments/strings",n.text,replacement.text});n.text=std::move(replacement.text);}}
        }
        result.manualReview.push_back(L"Property/alias changes affect this graph draft and generated fragments only. Rename/bind matching native CK aliases or script properties separately; external files and compiled scripts are not changed.");
    }
    for(const auto& n:source.nodes)if(Detail::Code(n)){auto tokens=Detail::Lex(n.text);Detail::ReviewCode(result,n,tokens);}
    if(renumber)result.manualReview.push_back(L"Native CK Stage/Objective records are not renumbered. Typed graph targets retain their IDs; regenerate affected fragments. Raw numbers in custom source, notes, dialogue, external scripts and native conditions were not rewritten.");
    try{(void)G::Encode(result.document);}catch(...){result.error=L"The refactor would exceed safe text/workspace limits. Nothing was changed.";return result;}
    // Drafts may already have unrelated errors; refuse only newly introduced ones.
    auto before=G::Validate(source),after=G::Validate(result.document);for(const auto& issue:after)if(issue.severity==G::Severity::Error&&!std::any_of(before.begin(),before.end(),[&](const auto& old){return old.severity==issue.severity&&old.node==issue.node&&old.message==issue.message;})){result.error=L"Refactor would introduce a validation error: "+issue.message;return result;}
    result.ok=true;return result;
}

inline std::wstring Describe(const Preview& preview){
    std::wstring out=L"GRAPH DRAFT PREVIEW — native CK records and external scripts are not changed.\r\n\r\n";
    if(!preview.ok)return out+L"Refused: "+preview.error;
    out+=std::to_wstring(preview.changes.size())+L" affected card/change entries. Apply creates one graph undo transaction.\r\n\r\n";
    for(const auto& change:preview.changes){auto* n=preview.document.Find(change.node);out+=(n?Detail::Label(*n):L"Graph")+L" — "+change.reason+L"\r\nBefore: "+Detail::Clip(change.before)+L"\r\nAfter: "+Detail::Clip(change.after)+L"\r\n\r\n";if(out.size()>512*1024){out+=L"[remaining entries omitted from display; complete proposed document remains available]\r\n";break;}}
    out+=L"MANUAL DEPENDENCY REVIEW\r\n";for(const auto& warning:preview.manualReview){out+=L"• "+warning+L"\r\n";if(out.size()>768*1024){out+=L"[remaining review entries omitted from display]\r\n";break;}}return out;
}
} // namespace CKWTQuestEditing
