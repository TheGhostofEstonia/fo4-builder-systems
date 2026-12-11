// Quest buildout: a line outline becomes draft graph nodes, and a graph becomes
// one native build checklist. Pure data; Creation Kit still owns every record.
#pragma once
#include "quest_graph_editing.h"

namespace CKWTQuestBuildout {
namespace G=CKWTQuestGraph;
inline constexpr std::size_t MaxOutlineCharacters=256*1024,MaxOutlineLines=4096,MaxIssues=100,MaxChecklistCharacters=2*1024*1024;
struct Issue {std::size_t line{};std::wstring message;};
struct OutlineResult {
    bool ok{};
    G::Document document;               // the input graph plus outline additions
    std::vector<std::uint32_t> created; // fresh node IDs in outline order
    std::size_t reused{};               // existing nodes the outline referred to
    std::vector<Issue> issues;          // any issue refuses the whole outline
    std::wstring layoutNote;
};

inline constexpr wchar_t OutlineSyntax[]=
    L"One directive per line. Indentation is optional, keywords are case-insensitive and ';' or '#' starts a comment line.\r\n"
    L"  stage <index> [title]            create or reuse a stage; following lines attach to it\r\n"
    L"  end                              mark the current stage terminal\r\n"
    L"  objective <index> [title]        declare an objective (title = display text)\r\n"
    L"  show | complete | fail | hide <index> [title]   objective action\r\n"
    L"  complete all | fail all | complete quest | stop quest\r\n"
    L"  setstage <index>                 SetStage; the stage must be declared here or exist in the graph\r\n"
    L"  next <index>                     planning link only; replaces this outline's implicit next-stage link\r\n"
    L"  start scene <Property> [title]   or: stop scene <Property>\r\n"
    L"  alias <Name> [title]             declare a quest alias\r\n"
    L"  force <Alias> <RefProperty>      Alias_<Alias>.ForceRefTo(<RefProperty>)\r\n"
    L"  clear <Alias>\r\n"
    L"  if <Boolean expression>  /  elseif <expression>  /  else  /  endif\r\n"
    L"  papyrus <one line of source>     custom fragment line\r\n"
    L"Existing stages, objectives, aliases and scenes are reused by index or name, and identical actions are not duplicated, so an extended outline can be applied again. One endif closes an entire if/elseif/else chain. Each stage gets planning links to its SetStage targets and explicit next targets. Without next, a nonterminal stage also links to the next declared stage. Repeat next for multiple targets; use it outside conditions and declare or import each target stage. Planning links never execute anything; existing graph links are preserved.";

inline constexpr wchar_t OutlineExample[]=
    L"; Example quest. Edit it, then choose Check and Apply to graph.\r\n"
    L"alias Informant Informant\r\n"
    L"stage 10 Meet the informant\r\n"
    L"  show 10 Talk to the informant\r\n"
    L"  start scene MeetingScene Informant briefing\r\n"
    L"stage 20 Recover the holotape\r\n"
    L"  complete 10\r\n"
    L"  show 20 Find the holotape\r\n"
    L"stage 30 Return with the holotape\r\n"
    L"  complete 20\r\n"
    L"  if Alias_Informant.GetActorReference().IsDead()\r\n"
    L"    setstage 50\r\n"
    L"  else\r\n"
    L"    show 30 Give the holotape to the informant\r\n"
    L"  endif\r\n"
    L"stage 40 Holotape delivered\r\n"
    L"  complete 30\r\n"
    L"  complete quest\r\n"
    L"  end\r\n"
    L"stage 50 The informant is dead\r\n"
    L"  fail all\r\n"
    L"  stop quest\r\n"
    L"  end\r\n";

namespace Detail {
inline std::wstring Lower(std::wstring_view text){std::wstring out(text);for(auto& c:out)if(c>=L'A'&&c<=L'Z')c+=L'a'-L'A';return out;}
inline bool Space(wchar_t c){return c==L' '||c==L'\t';}
inline std::wstring_view Trim(std::wstring_view s){while(!s.empty()&&Space(s.front()))s.remove_prefix(1);while(!s.empty()&&(Space(s.back())||s.back()==L'\r'))s.remove_suffix(1);return s;}
inline std::wstring_view Word(std::wstring_view& rest){rest=Trim(rest);std::size_t n=0;while(n<rest.size()&&!Space(rest[n]))++n;auto word=rest.substr(0,n);rest=Trim(rest.substr(n));return word;}
inline bool Index(std::wstring_view text,unsigned& value){if(text.empty()||text.size()>5)return false;unsigned n=0;for(auto c:text){if(c<L'0'||c>L'9')return false;n=n*10+static_cast<unsigned>(c-L'0');}if(n>65535)return false;value=n;return true;}
inline std::vector<std::wstring_view> Lines(std::wstring_view text){std::vector<std::wstring_view> out;while(true){auto end=text.find(L'\n');out.push_back(text.substr(0,end));if(end==std::wstring_view::npos)return out;text.remove_prefix(end+1);}}
inline bool Comment(std::wstring_view line){return line.empty()||line.front()==L';'||line.front()==L'#';}

class Builder {
    struct Scope {std::uint32_t parent{};G::EdgeKind kind{G::EdgeKind::Flow};std::size_t line{};bool otherwise{};};
    G::Document d;OutlineResult r;std::set<std::uint32_t> fresh,reused;std::set<unsigned> declaredStages;
    std::uint32_t stage{};std::vector<Scope> scopes;std::vector<std::uint32_t> stageOrder;
    std::map<std::uint32_t,std::vector<std::uint32_t>> stageTargets,nextTargets;std::size_t line{};

    void Issue(std::wstring message,std::size_t at=0){if(r.issues.size()<MaxIssues)r.issues.push_back({at?at:line,std::move(message)});}
    void Seen(std::uint32_t id){if(!fresh.contains(id))reused.insert(id);}
    std::uint32_t Create(G::NodeKind kind){auto id=G::AddNode(d,kind).id;fresh.insert(id);r.created.push_back(id);return id;}
    void Name(std::uint32_t id,std::wstring_view title){auto* n=d.Find(id);if(!title.empty()&&fresh.contains(id)&&n->title==G::Name(n->kind))n->title=title;}
    bool Title(std::wstring_view title){if(G::Detail::Text(title,256))return true;Issue(L"Titles are limited to 256 characters on one line.");return false;}
    std::uint32_t Indexed(G::NodeKind kind,unsigned index,std::wstring_view title){
        for(const auto& n:d.nodes)if(n.kind==kind&&n.index==index){Seen(n.id);Name(n.id,title);return n.id;}
        auto id=Create(kind);d.Find(id)->index=static_cast<std::uint16_t>(index);Name(id,title);return id;
    }
    std::uint32_t Named(G::NodeKind kind,std::wstring_view name,std::wstring_view title){
        const auto key=Lower(name);
        for(const auto& n:d.nodes)if(n.kind==kind&&Lower(n.binding)==key){Seen(n.id);Name(n.id,title);return n.id;}
        auto id=Create(kind);d.Find(id)->binding=name;Name(id,title);return id;
    }
    static bool Same(const G::Node& a,const G::Node& b){return a.kind==b.kind&&(a.kind==G::NodeKind::Condition?a.text==b.text:a.action==b.action&&a.target==b.target&&a.binding==b.binding&&a.text==b.text);}
    // Attach one executable to the current stage or open condition branch. An
    // identical existing executable on that same output is reused, not repeated.
    std::uint32_t Attach(G::Node proto,std::wstring title){
        if(!stage){Issue(L"Declare a stage before its actions or conditions.");return 0;}
        const auto top=scopes.empty()?Scope{stage,G::EdgeKind::Flow,0,false}:scopes.back();
        for(const auto& e:d.edges)if(e.from==top.parent&&e.kind==top.kind)if(const auto* x=d.Find(e.to);x&&Same(*x,proto)){Seen(x->id);return x->id;}
        auto id=Create(proto.kind);auto* n=d.Find(id);n->action=proto.action;n->target=proto.target;n->binding=std::move(proto.binding);n->text=std::move(proto.text);
        if(title.size()>256){title.resize(253);title+=L"...";}n->title=std::move(title);
        if(!G::AddEdge(d,top.parent,id,top.kind))throw std::length_error("Outline link limit");
        return id;
    }
    std::uint32_t Action(G::ActionKind kind,std::uint32_t target=0,std::wstring binding={},std::wstring text={}){
        G::Node proto;proto.kind=G::NodeKind::Action;proto.action=kind;proto.target=target;proto.binding=std::move(binding);proto.text=std::move(text);
        std::wstring title(G::Name(kind));
        if(const auto* t=d.Find(target)){if(t->kind==G::NodeKind::Stage||t->kind==G::NodeKind::Objective)title+=L" "+std::to_wstring(t->index);else title+=L" "+t->binding;}
        return Attach(std::move(proto),std::move(title));
    }
    bool Done(std::wstring_view rest,std::wstring_view directive){if(rest.empty())return true;Issue(L"Unexpected text after '"+std::wstring(directive)+L"': "+std::wstring(rest));return false;}
    bool Number(std::wstring_view& rest,std::wstring_view directive,unsigned& index){if(Index(Word(rest),index))return true;Issue(L"'"+std::wstring(directive)+L"' needs a native index from 0 to 65535.");return false;}
    void CloseScopes(const wchar_t* reason){for(const auto& scope:scopes)Issue(std::wstring(L"'if' has no matching 'endif' ")+reason+L".",scope.line);scopes.clear();}

    void Objective(G::ActionKind kind,std::wstring_view rest,std::wstring_view directive){
        unsigned index{};if(!Number(rest,directive,index)||!Title(rest))return;
        if(!stage){Issue(L"Declare a stage before its actions or conditions.");return;}
        Action(kind,Indexed(G::NodeKind::Objective,index,rest));
    }
    void Directive(std::wstring_view text){
        auto rest=text;const auto keyword=Lower(Word(rest));
        if(keyword==L"stage"){
            unsigned index{};if(!Number(rest,keyword,index)||!Title(rest))return;
            if(index==65535){Issue(L"Stage 65535 is CK's None sentinel; choose an actual stage.");return;}
            CloseScopes(L"before the next stage");stage=Indexed(G::NodeKind::Stage,index,rest);
            if(std::find(stageOrder.begin(),stageOrder.end(),stage)==stageOrder.end())stageOrder.push_back(stage);return;
        }
        if(keyword==L"end"||keyword==L"terminal"){if(!Done(rest,keyword))return;if(!stage){Issue(L"'end' needs a current stage.");return;}d.Find(stage)->terminal=true;return;}
        if(keyword==L"objective"){unsigned index{};if(Number(rest,keyword,index)&&Title(rest))Indexed(G::NodeKind::Objective,index,rest);return;}
        if(keyword==L"show"){Objective(G::ActionKind::ShowObjective,rest,keyword);return;}
        if(keyword==L"hide"){Objective(G::ActionKind::HideObjective,rest,keyword);return;}
        if(keyword==L"complete"||keyword==L"fail"){
            auto peek=rest;const auto next=Lower(Word(peek));
            if(next==L"all"){if(Done(peek,keyword+L" all"))Action(keyword==L"complete"?G::ActionKind::CompleteAllObjectives:G::ActionKind::FailAllObjectives);return;}
            if(next==L"quest"&&keyword==L"complete"){if(Done(peek,L"complete quest"))Action(G::ActionKind::CompleteQuest);return;}
            Objective(keyword==L"complete"?G::ActionKind::CompleteObjective:G::ActionKind::FailObjective,rest,keyword);return;
        }
        if(keyword==L"start"||keyword==L"stop"){
            const auto next=Lower(Word(rest));
            if(keyword==L"stop"&&next==L"quest"){if(Done(rest,L"stop quest"))Action(G::ActionKind::StopQuest);return;}
            if(next!=L"scene"){Issue(keyword==L"stop"?L"Use 'stop quest' or 'stop scene <Property>'.":L"Use 'start scene <Property> [title]'.");return;}
            const auto property=Word(rest);
            if(!G::Detail::Identifier(property)){Issue(L"Scene property must be a valid Papyrus identifier, not a display label.");return;}
            if(keyword==L"stop"&&!Done(rest,L"stop scene "+std::wstring(property)))return;
            if(!Title(rest))return;
            if(!stage){Issue(L"Declare a stage before its actions or conditions.");return;}
            Action(keyword==L"start"?G::ActionKind::StartScene:G::ActionKind::StopScene,Named(G::NodeKind::Scene,property,rest));return;
        }
        if(keyword==L"setstage"||keyword==L"set"){
            if(keyword==L"set"&&Lower(Word(rest))!=L"stage"){Issue(L"Use 'setstage <index>' or 'set stage <index>'.");return;}
            unsigned index{};if(!Number(rest,L"setstage",index)||!Done(rest,L"setstage"))return;
            if(index==65535){Issue(L"Stage 65535 is CK's None sentinel; choose an actual stage.");return;}
            const bool exists=std::any_of(d.nodes.begin(),d.nodes.end(),[&](const auto& n){return n.kind==G::NodeKind::Stage&&n.index==index;});
            if(!exists&&!declaredStages.contains(index)){Issue(L"setstage "+std::to_wstring(index)+L": declare 'stage "+std::to_wstring(index)+L"' in this outline or import it from CK first.");return;}
            if(!stage){Issue(L"Declare a stage before its actions or conditions.");return;}
            const auto current=stage;const auto target=Indexed(G::NodeKind::Stage,index,{});
            if(Action(G::ActionKind::SetStage,target)){auto& targets=stageTargets[current];if(std::find(targets.begin(),targets.end(),target)==targets.end())targets.push_back(target);}
            return;
        }
        if(keyword==L"next"){
            unsigned index{};if(!Number(rest,keyword,index)||!Done(rest,keyword))return;
            if(index==65535){Issue(L"Stage 65535 is CK's None sentinel; choose an actual stage.");return;}
            if(!stage){Issue(L"'next' needs a current stage.");return;}
            if(!scopes.empty()){Issue(L"'next' is a stage planning link; use it outside if/elseif/else conditions. Use setstage for a conditional fragment transition.");return;}
            const bool exists=std::any_of(d.nodes.begin(),d.nodes.end(),[&](const auto& n){return n.kind==G::NodeKind::Stage&&n.index==index;});
            if(!exists&&!declaredStages.contains(index)){Issue(L"next "+std::to_wstring(index)+L": declare 'stage "+std::to_wstring(index)+L"' in this outline or import it from CK first.");return;}
            const auto target=Indexed(G::NodeKind::Stage,index,{});auto& targets=nextTargets[stage];
            if(std::find(targets.begin(),targets.end(),target)==targets.end())targets.push_back(target);
            return;
        }
        if(keyword==L"alias"){
            const auto name=Word(rest);
            if(!CKWTQuest::ValidQuestId(name)){Issue(L"Alias names use letters, digits and underscores (the native alias name).");return;}
            if(Title(rest))Named(G::NodeKind::Alias,name,rest);return;
        }
        if(keyword==L"force"||keyword==L"clear"){
            const auto name=Word(rest);
            if(!CKWTQuest::ValidQuestId(name)){Issue(L"Name the native alias: '"+keyword+L" <Alias>"+(keyword==L"force"?L" <RefProperty>'.":L"'."));return;}
            std::wstring property;
            if(keyword==L"force"){property=Word(rest);if(!G::Detail::Identifier(property)){Issue(L"'force' needs an ObjectReference property identifier after the alias name.");return;}}
            if(!Done(rest,keyword))return;
            if(!stage){Issue(L"Declare a stage before its actions or conditions.");return;}
            const auto alias=Named(G::NodeKind::Alias,name,{});
            Action(keyword==L"force"?G::ActionKind::ForceAliasTo:G::ActionKind::ClearAlias,alias,std::move(property));return;
        }
        if(keyword==L"papyrus"){
            if(rest.empty()||!G::Detail::Text(rest,4096)){Issue(L"'papyrus' needs one line of source (up to 4096 characters).");return;}
            Action(G::ActionKind::CustomFragment,0,{},std::wstring(rest));return;
        }
        if(keyword==L"if"){
            if(!G::Detail::Expression(rest)){Issue(L"'if' needs one balanced Papyrus Boolean expression.");return;}
            G::Node proto;proto.kind=G::NodeKind::Condition;proto.text=rest;
            if(auto id=Attach(std::move(proto),L"If "+std::wstring(rest)))scopes.push_back({id,G::EdgeKind::True,line,false});return;
        }
        if(keyword==L"elseif"){
            if(scopes.empty()||scopes.back().otherwise){Issue(L"'elseif' needs an open 'if' before its 'else'.");return;}
            if(!G::Detail::Expression(rest)){Issue(L"'elseif' needs one balanced Papyrus Boolean expression.");return;}
            // Advance this logical scope through a nested false condition. Its
            // original line is retained, and one endif closes the entire chain.
            scopes.back().kind=G::EdgeKind::False;
            G::Node proto;proto.kind=G::NodeKind::Condition;proto.text=rest;
            if(auto id=Attach(std::move(proto),L"Else if "+std::wstring(rest))){scopes.back().parent=id;scopes.back().kind=G::EdgeKind::True;}
            return;
        }
        if(keyword==L"else"){if(!Done(rest,keyword))return;if(scopes.empty()||scopes.back().otherwise){Issue(L"'else' has no open 'if'.");return;}scopes.back().kind=G::EdgeKind::False;scopes.back().otherwise=true;return;}
        if(keyword==L"endif"){if(!Done(rest,keyword))return;if(scopes.empty()){Issue(L"'endif' has no open 'if'.");return;}scopes.pop_back();return;}
        Issue(L"Unknown directive '"+keyword+L"'. See the syntax list.");
    }
    void PlanningLinks(){
        for(std::size_t i=0;i<stageOrder.size();++i){
            const auto from=stageOrder[i];const auto found=stageTargets.find(from);
            if(found!=stageTargets.end())for(auto to:found->second)if(to!=from)Link(from,to,L"SetStage("+std::to_wstring(d.Find(to)->index)+L") in this stage's fragment");
            const auto explicitNext=nextTargets.find(from);
            if(explicitNext!=nextTargets.end())for(auto to:explicitNext->second)Link(from,to,L"Native event sets stage "+std::to_wstring(d.Find(to)->index));
            else if(!d.Find(from)->terminal&&i+1<stageOrder.size())Link(from,stageOrder[i+1],L"Native event sets stage "+std::to_wstring(d.Find(stageOrder[i+1])->index));
        }
    }
    void Link(std::uint32_t from,std::uint32_t to,std::wstring label){
        if(std::any_of(d.edges.begin(),d.edges.end(),[&](const G::Edge& e){return e.from==from&&e.to==to&&e.kind==G::EdgeKind::Flow;}))return;
        if(!G::AddEdge(d,from,to,G::EdgeKind::Flow,std::move(label)))throw std::length_error("Outline link limit");
    }
    void Arrange(){
        if(r.created.empty())return;
        double maxX=0,minY=0;bool any=false;
        for(const auto& n:d.nodes)if(!fresh.contains(n.id)){maxX=any?(std::max)(maxX,n.x):n.x;minY=any?(std::min)(minY,n.y):n.y;any=true;}
        const double x=any?std::clamp(maxX+300,-900000.0,800000.0):40,y=any?std::clamp(minY,-900000.0,800000.0):40;
        for(std::size_t i=0;i<r.created.size();++i){auto* n=d.Find(r.created[i]);n->x=x+static_cast<double>(i%4)*260;n->y=y+static_cast<double>(i/4)*150;}
        auto arranged=CKWTQuestEditing::Layout(d,r.created);
        if(arranged.ok)d=std::move(arranged.document);else r.layoutNote=L"Automatic layout was skipped: "+arranged.error;
    }
public:
    explicit Builder(const G::Document& current):d(current){}
    OutlineResult Run(std::wstring_view outline){
        const auto original=d;
        try {
            if(!G::Detail::Structural(d))Issue(L"The current graph is malformed; fix it before applying an outline.",0);
            else if(outline.size()>MaxOutlineCharacters)Issue(L"The outline exceeds 256 KiB.",0);
            else {
                const auto lines=Lines(outline);
                if(lines.size()>MaxOutlineLines)Issue(L"The outline exceeds 4096 lines.",0);
                else {
                    for(auto raw:lines){auto text=Trim(raw);if(Comment(text))continue;auto rest=text;if(Lower(Word(rest))==L"stage"){unsigned index{};if(Index(Word(rest),index))declaredStages.insert(index);}}
                    for(line=1;line<=lines.size();++line){auto text=Trim(lines[line-1]);if(!Comment(text))Directive(text);}
                    line=0;CloseScopes(L"at the end of the outline");
                    if(r.issues.empty()&&r.created.empty()&&reused.empty())Issue(L"The outline has no directives.",0);
                    if(r.issues.empty()){PlanningLinks();Arrange();(void)G::Encode(d);}
                }
            }
        } catch(const std::exception&){Issue(L"The outline exceeds workspace limits (4096 nodes, 16384 links, 8 MiB).",0);}
        r.ok=r.issues.empty();
        if(r.ok){r.document=std::move(d);r.reused=reused.size();}
        else {r.document=original;r.created.clear();r.reused=0;r.layoutNote.clear();}
        return std::move(r);
    }
};
} // namespace Detail

inline OutlineResult BuildOutline(const G::Document& current,std::wstring_view outline){return Detail::Builder(current).Run(outline);}

inline std::wstring Describe(const OutlineResult& r){
    std::wstring out;
    if(!r.ok){
        out=L"Outline refused; the graph was not changed.\r\n";
        for(const auto& issue:r.issues)out+=(issue.line?L"Line "+std::to_wstring(issue.line)+L": ":std::wstring{})+issue.message+L"\r\n";
        if(r.issues.size()>=MaxIssues)out+=L"Only the first 100 problems are listed.\r\n";
        return out;
    }
    std::map<G::NodeKind,std::size_t> kinds;for(auto id:r.created)if(const auto* n=r.document.Find(id))++kinds[n->kind];
    out=L"Ready: creates "+std::to_wstring(r.created.size())+L" node(s) and reuses "+std::to_wstring(r.reused)+L" existing node(s).";
    if(!kinds.empty()){out+=L"\r\nNew:";bool first=true;for(auto [kind,count]:kinds){out+=(first?L" ":L", ")+std::to_wstring(count)+L" "+Detail::Lower(G::Name(kind));first=false;}out+=L".";}
    if(!r.layoutNote.empty())out+=L"\r\n"+r.layoutNote;
    const auto diagnostics=G::Validate(r.document);std::size_t errors{};for(const auto& d:diagnostics)errors+=d.severity==G::Severity::Error;
    out+=L"\r\nGraph after apply: "+std::to_wstring(errors)+L" validation error(s), "+std::to_wstring(diagnostics.size()-errors)+L" review item(s).";
    out+=L"\r\nApply adds one undo step. Native CK records are unchanged: use the native build checklist (Tools...) to create them.";
    return out;
}

// ---------------------------------------------------------------------------
// Native build checklist: one ordered list of what to create and paste in CK.
namespace Detail {
inline std::wstring Label(const G::Node& n){return n.title.empty()||n.title==G::Name(n.kind)?std::wstring{}:L" — "+n.title;}
inline std::wstring Abbreviate(std::wstring text,std::size_t maximum){for(auto& c:text)if(c==L'\r'||c==L'\n'||c==L'\t')c=L' ';if(text.size()>maximum){text.resize(maximum-3);text+=L"...";}return text;}
inline std::wstring Indexes(const std::set<std::uint16_t>& values){std::wstring out;for(auto v:values)out+=(out.empty()?L"":L", ")+std::to_wstring(v);return out;}
}

inline std::wstring Checklist(const G::Document& d){
    using namespace Detail;
    if(!G::Detail::Structural(d))return L"The workspace is malformed or exceeds document limits; no checklist was generated.";
    std::vector<const G::Node*> stages,objectives,aliases,scenes,dialogue;
    for(const auto& n:d.nodes)switch(n.kind){
        case G::NodeKind::Stage:stages.push_back(&n);break;case G::NodeKind::Objective:objectives.push_back(&n);break;
        case G::NodeKind::Alias:aliases.push_back(&n);break;case G::NodeKind::Scene:scenes.push_back(&n);break;
        case G::NodeKind::Dialogue:dialogue.push_back(&n);break;default:break;}
    const auto byIndex=[](const G::Node* a,const G::Node* b){return a->index!=b->index?a->index<b->index:a->id<b->id;};
    const auto byName=[](const G::Node* a,const G::Node* b){return Lower(a->binding)<Lower(b->binding);};
    std::sort(stages.begin(),stages.end(),byIndex);std::sort(objectives.begin(),objectives.end(),byIndex);
    std::sort(aliases.begin(),aliases.end(),byName);std::sort(scenes.begin(),scenes.end(),byName);

    const auto diagnostics=G::Validate(d);const bool valid=!G::HasErrors(diagnostics);
    struct Fragment {const G::Node* stage{};G::FragmentResult result;};
    std::vector<Fragment> fragments;std::vector<std::wstring> review;
    struct Property {std::wstring type,name;bool nativeAlias{};std::set<std::uint16_t> stages;};
    std::map<std::wstring,Property> properties;std::set<std::uint32_t> manual;
    if(valid)for(const auto* stage:stages){
        auto result=G::Detail::EmitFragment(d,stage->id,{});
        if(result.ok){
            for(const auto& p:result.properties){
                auto [it,added]=properties.emplace(Lower(p.name),Property{p.type,p.name,p.nativeAlias,{}});
                if(!added&&Lower(it->second.type)!=Lower(p.type))review.push_back(L"Property '"+p.name+L"' is "+it->second.type+L" in stage(s) "+Indexes(it->second.stages)+L" but "+p.type+L" in stage "+std::to_wstring(stage->index)+L". One quest fragment script cannot declare both; rename one with Tools... > Rename / renumber graph bindings.");
                it->second.stages.insert(stage->index);
            }
            manual.insert(result.manualDependencyNodes.begin(),result.manualDependencyNodes.end());
            fragments.push_back({stage,std::move(result)});
        } else if(G::HasErrors(result.diagnostics)){
            for(const auto& issue:result.diagnostics)if(issue.severity==G::Severity::Error)review.push_back(L"Stage "+std::to_wstring(stage->index)+L" fragment: "+issue.message);
        }
    }
    // Executables reachable from a stage are emitted; others never reach CK.
    std::map<std::uint32_t,std::vector<std::uint32_t>> next;for(const auto& e:d.edges)if(G::Detail::Flow(e.kind))next[e.from].push_back(e.to);
    std::set<std::uint32_t> emitted;std::vector<std::uint32_t> pending;for(const auto* s:stages)pending.push_back(s->id);
    while(!pending.empty()){auto id=pending.back();pending.pop_back();for(auto to:next[id]){const auto* n=d.Find(to);if(n&&G::Detail::Executable(n->kind)&&emitted.insert(to).second)pending.push_back(to);}}
    std::size_t orphans{};for(const auto& n:d.nodes)if(G::Detail::Executable(n.kind)&&!emitted.contains(n.id)&&++orphans<=50)review.push_back(std::wstring(G::Name(n.kind))+L" #"+std::to_wstring(n.id)+Label(n)+L" is not attached to any stage, so no fragment contains it.");
    if(orphans>50)review.push_back(L"... and "+std::to_wstring(orphans-50)+L" more unattached actions/conditions.");
    std::set<std::uint32_t> shown;for(const auto& n:d.nodes)if(n.kind==G::NodeKind::Action&&n.action==G::ActionKind::ShowObjective)shown.insert(n.target);
    for(const auto* o:objectives)if(!shown.contains(o->id))review.push_back(L"Objective "+std::to_wstring(o->index)+Label(*o)+L" is never shown by a graph action; native dialogue or scripts must display it.");
    if(!manual.empty()){std::wstring ids;for(auto id:manual)ids+=(ids.empty()?L"":L", ")+std::to_wstring(id);review.push_back(L"Conditions/custom source (nodes "+ids+L") may need properties the graph cannot infer. Declare them on the fragment script.");}

    std::set<std::uint32_t> withFragment,ending;
    for(const auto& f:fragments){withFragment.insert(f.stage->id);for(const auto& mapped:f.result.sourceMap)if(const auto* n=d.Find(mapped.node);n&&n->kind==G::NodeKind::Action&&(n->action==G::ActionKind::CompleteQuest||n->action==G::ActionKind::StopQuest))ending.insert(f.stage->id);}
    std::wstring out=L"NATIVE BUILD CHECKLIST — "+d.questEditorId+L"\r\n";
    out+=L"Generated from the authoring graph. Creation Kit owns the actual records: create or verify each item in its native editor. Regenerate after graph edits.\r\n";
    out+=L"Order of work: create sections 1-4, paste each fragment from section 6 into its stage and Compile, assign the properties in section 5, then Apply/OK and Save the plugin.\r\n";
    if(!valid)out+=L"\r\n!! The graph has validation errors. Fragments and script properties are omitted until they are fixed (see REVIEW).\r\n";

    out+=L"\r\n1. QUEST STAGES (Quest Stages tab)\r\n";
    if(stages.empty())out+=L"   No stage nodes.\r\n";
    for(const auto* s:stages){
        out+=L"   [ ] Stage "+std::to_wstring(s->index)+Label(*s)+L"\r\n";
        if(s->entry)out+=L"         graph entry: enable the stage's Run On Start flag if the quest should begin here\r\n";
        if(s->terminal)out+=ending.contains(s->id)?L"         graph terminal: its fragment completes or stops the quest\r\n":L"         graph terminal: add a log entry flagged Complete Quest or Fail Quest, or a Complete quest / Stop quest action\r\n";
        if(withFragment.contains(s->id))out+=L"         has a Papyrus fragment (section 6)\r\n";
    }
    out+=L"\r\n2. OBJECTIVES (Quest Objectives tab; the title is the display text)\r\n";
    if(objectives.empty())out+=L"   No objective nodes.\r\n";
    for(const auto* o:objectives)out+=L"   [ ] Objective "+std::to_wstring(o->index)+Label(*o)+L"\r\n";
    out+=L"\r\n3. ALIASES (Quest Aliases tab)\r\n";
    if(aliases.empty())out+=L"   No alias nodes.\r\n";
    for(const auto* a:aliases){
        out+=L"   [ ] Alias "+a->binding+Label(*a)+L"\r\n";
        out+=a->reference?L"         fill: forced reference "+a->reference->referenceDisplay+L" in "+a->reference->nativeCellDisplay+L"\r\n":L"         fill: choose a fill type in CK\r\n";
    }
    out+=L"\r\n4. SCENES (create the Scene, then assign it to the fragment property below)\r\n";
    if(scenes.empty())out+=L"   No scene nodes.\r\n";
    for(const auto* s:scenes)out+=L"   [ ] Scene for property "+s->binding+Label(*s)+L"\r\n";
    if(!dialogue.empty()){
        out+=L"\r\n4a. DIALOGUE TO AUTHOR (native dialogue editors; voice settings stay in CK)\r\n";
        for(const auto* n:dialogue)out+=L"   [ ] #"+std::to_wstring(n->id)+Label(*n)+(n->text.empty()?std::wstring{}:L": "+Abbreviate(n->text,160))+L"\r\n";
    }
    out+=L"\r\n5. FRAGMENT SCRIPT PROPERTIES (one fragment script serves every stage of the quest)\r\n";
    if(properties.empty())out+=valid?L"   No typed properties are required by graph actions.\r\n":L"   Omitted until validation errors are fixed.\r\n";
    for(const auto& [key,p]:properties)out+=L"   [ ] "+p.type+L" "+p.name+L" — stage(s) "+Indexes(p.stages)+(p.nativeAlias?L" — CK generates alias properties; verify after compiling\r\n":L" — assign in the script's Properties dialog\r\n");
    out+=L"\r\n6. STAGE FRAGMENTS (Quest Stages > select the stage > Papyrus Fragment)\r\n";
    if(fragments.empty())out+=valid?L"   No stage has explicit actions yet.\r\n":L"   Omitted until validation errors are fixed.\r\n";
    bool truncated=false;
    for(const auto& f:fragments){
        auto block=L"\r\n   --- Stage "+std::to_wstring(f.stage->index)+Label(*f.stage)+L" ---\r\n"+f.result.code;
        if(out.size()+block.size()>MaxChecklistCharacters){truncated=true;break;}
        out+=block;
    }
    if(truncated)out+=L"\r\n   [Remaining fragments omitted: the checklist reached its 2 MiB limit. Use each stage's fragment preview.]\r\n";
    out+=L"\r\n7. REVIEW BEFORE TESTING\r\n";
    std::size_t listed{};
    for(const auto& issue:diagnostics){
        if(issue.severity!=G::Severity::Error&&listed>=30)continue;
        out+=std::wstring(issue.severity==G::Severity::Error?L"   ! ":L"   - ")+(issue.node?L"#"+std::to_wstring(issue.node)+L" ":std::wstring{})+issue.message+L"\r\n";++listed;
        if(out.size()>MaxChecklistCharacters)break;
    }
    for(const auto& item:review){if(out.size()>MaxChecklistCharacters)break;out+=L"   - "+item+L"\r\n";}
    if(diagnostics.empty()&&review.empty())out+=L"   Nothing to review.\r\n";
    return out;
}
} // namespace CKWTQuestBuildout
