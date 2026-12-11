// Reusable quest sections with explicit native numbering and binding ownership.
// Pure draft data: native Creation Kit records and external scripts are untouched.
#pragma once
#include "quest_graph_editing.h"

namespace CKWTQuestBlocks {
namespace G=CKWTQuestGraph;
namespace E=CKWTQuestEditing;
inline constexpr std::size_t MaxReportCharacters=2*1024*1024;
struct Options {
    unsigned firstStage=100,firstObjective=100,spacing=10;
    std::wstring prefix;
    double dx=300,dy=0;
};
struct Plan {
    bool ok{};
    G::Document document;
    std::vector<std::uint32_t> created;
    std::vector<std::wstring> changes,manualReview;
    std::wstring error;
};
namespace Detail {
inline std::wstring Lower(std::wstring text){return E::Detail::Lower(std::move(text));}
inline bool Allocate(G::Document& block,const G::Document& destination,G::NodeKind kind,unsigned first,unsigned step,unsigned maximum,Plan& plan){
    std::set<unsigned> used;for(const auto& n:destination.nodes)if(n.kind==kind)used.insert(n.index);
    std::vector<std::uint32_t> ids;for(const auto& n:block.nodes)if(n.kind==kind)ids.push_back(n.id);
    std::stable_sort(ids.begin(),ids.end(),[&](auto a,auto b){return block.Find(a)->index<block.Find(b)->index;});
    std::uint64_t candidate=first;
    for(auto id:ids){
        while(candidate<=maximum&&used.contains(static_cast<unsigned>(candidate)))candidate+=step;
        if(candidate>maximum){plan.error=L"No free "+std::wstring(G::Name(kind))+L" indices remain at the requested start and spacing.";return false;}
        auto* n=block.Find(id);auto before=n->index;n->index=static_cast<std::uint16_t>(candidate);used.insert(n->index);
        plan.changes.push_back(std::wstring(G::Name(kind))+L" "+std::to_wstring(before)+L" -> "+std::to_wstring(n->index)+L" — "+n->title);
        candidate+=step;
    }
    return true;
}
inline void Unique(std::vector<std::wstring>& values){std::set<std::wstring> seen;std::erase_if(values,[&](const auto& value){return !seen.insert(value).second;});}
} // namespace Detail

inline Plan Instantiate(const G::Document& destination,std::string_view serializedBlock,const Options& options={}){
    Plan result;result.document=destination;
    try {
        std::set<std::wstring> reviewSeen;
        const auto appendReview=[&](const std::vector<std::wstring>& values){for(const auto& value:values)if(reviewSeen.insert(value).second)result.manualReview.push_back(value);};
        (void)G::Encode(destination);
        std::wstring decodeError;auto decoded=G::Decode(serializedBlock,&decodeError);
        if(!decoded){result.error=decodeError;return result;}
        auto block=std::move(*decoded);
        if(block.nodes.empty()){result.error=L"The reusable block has no cards.";return result;}
        if(options.spacing==0||options.spacing>65535||options.firstStage>65534||options.firstObjective>65535){result.error=L"Use a positive spacing up to 65535, a starting stage from 0 to 65534 and a starting objective from 0 to 65535.";return result;}
        if(!options.prefix.empty()&&!G::Detail::Identifier(options.prefix)){result.error=L"Use a valid Papyrus identifier for the binding prefix, for example Chapter2_.";return result;}
        if(!std::isfinite(options.dx)||!std::isfinite(options.dy)){result.error=L"The block position must be finite.";return result;}
        if(destination.nodes.size()+block.nodes.size()>G::MaxNodes||destination.edges.size()+block.edges.size()>G::MaxEdges){result.error=L"The combined graph exceeds the workspace card or link limit.";return result;}

        // Resolve every typed property before insertion. Refactoring the isolated
        // block keeps unrelated destination source and bindings byte-for-byte intact.
        const auto properties=E::Detail::Properties(block),existing=E::Detail::Properties(destination);
        std::map<std::wstring,std::pair<std::wstring,std::wstring>> mappings;
        std::set<std::wstring> aliasNames;
        for(const auto& n:block.nodes)if(n.kind==G::NodeKind::Alias&&!aliasNames.insert(Detail::Lower(n.binding)).second){result.error=L"The block has duplicate alias names. Resolve their identities before making an independent instance.";return result;}
        std::map<std::wstring,std::wstring> newOwners;
        for(const auto& p:properties){
            const auto* node=block.Find(p.node);
            const bool alias=node&&node->kind==G::NodeKind::Alias;
            const auto newName=alias?L"Alias_"+options.prefix+node->binding:options.prefix+p.name;
            if((alias&&!CKWTQuest::ValidQuestId(options.prefix+node->binding))||(!alias&&!G::Detail::Identifier(newName))){result.error=L"The prefixed binding is invalid or exceeds 99 characters: "+newName;return result;}
            const auto oldKey=Detail::Lower(p.name),newKey=Detail::Lower(newName);
            auto [owner,newOwner]=newOwners.emplace(newKey,oldKey);
            if(!newOwner&&owner->second!=oldKey){result.error=L"The prefix would merge two distinct block properties: "+newName+L". Choose a different prefix.";return result;}
            auto [it,inserted]=mappings.emplace(oldKey,std::make_pair(newName,p.type));
            if(!inserted&&it->second.second!=p.type){result.error=L"The block shares a property name between incompatible types: "+p.name;return result;}
            for(const auto& current:existing)if(Detail::Lower(current.name)==newKey){result.error=L"Binding '"+newName+L"' already exists in this quest. Choose a different prefix to create an independent block.";return result;}
            if(newKey!=oldKey)for(const auto& current:properties)if(Detail::Lower(current.name)==newKey){result.error=L"The prefix would overlap another binding already inside the block: "+newName+L". Choose a different prefix.";return result;}
        }
        std::set<std::wstring> renamed;
        for(const auto& p:properties){
            const auto key=Detail::Lower(p.name);if(!renamed.insert(key).second)continue;
            const auto* n=block.Find(p.node);const bool alias=n&&n->kind==G::NodeKind::Alias;
            const auto newName=mappings.at(key).first;
            if(newName==p.name)continue;
            E::Request request;request.kind=alias?E::Kind::RenameAlias:E::Kind::RenameProperty;request.node=p.node;
            request.name=alias?options.prefix+n->binding:newName;
            auto preview=E::Refactor(block,request);
            if(!preview.ok){result.error=L"Cannot safely namespace the block: "+preview.error;return result;}
            block=std::move(preview.document);
            result.changes.push_back(p.name+L" -> "+newName);
            appendReview(preview.manualReview);
        }
        if(!Detail::Allocate(block,destination,G::NodeKind::Stage,options.firstStage,options.spacing,65534,result)||
           !Detail::Allocate(block,destination,G::NodeKind::Objective,options.firstObjective,options.spacing,65535,result)||
           !Detail::Allocate(block,destination,G::NodeKind::Alias,0,1,65535,result))return result;

        for(const auto& n:block.nodes){
            if(E::Detail::Code(n)){
                auto tokens=E::Detail::Lex(n.text);E::Preview review;E::Detail::ReviewCode(review,n,tokens);
                appendReview(review.manualReview);
            }
            if(n.kind==G::NodeKind::Action&&G::Detail::TargetKind(n.action)&&(!n.target||!block.Find(n.target)))
                result.manualReview.push_back(L"Action #"+std::to_wstring(n.id)+L" has a target outside this block. Select its intended target after insertion; generated fragments stay blocked until all missing targets are resolved.");
        }
        auto next=destination;
        auto created=G::PasteSelection(next,G::Encode(block),options.dx,options.dy,&result.error);
        if(created.empty()){if(result.error.empty())result.error=L"The block could not be inserted.";return result;}
        const bool hasEntry=std::any_of(destination.nodes.begin(),destination.nodes.end(),[](const auto& n){return n.entry;});
        for(std::size_t i=0;i<created.size();++i)next.Find(created[i])->entry=!hasEntry&&block.nodes[i].entry;
        (void)G::Encode(next);
        result.manualReview.push_back(L"Native CK records, native conditions, external scripts and raw numbers in source, notes and link labels are not remapped. Review those references and create/bind the new native records separately.");
        if(Detail::Lower(destination.questEditorId)!=Detail::Lower(block.questEditorId))result.manualReview.push_back(L"This block came from another quest. Review self/quest assumptions, reference cards, dialogue and scene ownership.");
        Detail::Unique(result.manualReview);
        result.document=std::move(next);result.created=std::move(created);result.ok=true;
    }catch(const std::exception&){result.error=L"The reusable block exceeds safe text, identifier, coordinate or workspace limits. Nothing was changed.";}
    return result;
}
inline std::wstring Describe(const Plan& plan){
    constexpr std::wstring_view notice=L"\r\n[Report truncated at 2 Mi characters. The complete graph draft is retained.]\r\n";
    std::wstring out;bool truncated=false;
    const auto append=[&](std::wstring_view part){
        if(truncated)return false;
        const auto room=MaxReportCharacters-notice.size()-out.size();
        out.append(part.substr(0,room));
        if(part.size()>room){truncated=true;return false;}return true;
    };
    if(!plan.ok){append(L"Block not inserted. The graph was not changed.\r\n\r\n");append(plan.error);}
    else {
        append(L"Ready: insert "+std::to_wstring(plan.created.size())+L" cards with fresh graph IDs. Typed action targets point to the new native indices.\r\n\r\nNumbering and bindings:\r\n");
        for(const auto& change:plan.changes)if(!append(L"  ")||!append(change)||!append(L"\r\n"))break;
        append(L"\r\nManual review:\r\n");
        for(const auto& warning:plan.manualReview)if(!append(L"  - ")||!append(warning)||!append(L"\r\n"))break;
    }
    if(truncated)out+=notice;
    return out;
}
} // namespace CKWTQuestBlocks
