#include "quest_authoring_io.h"
#include <iostream>
namespace A=CKWTQuestAuthoring;namespace G=CKWTQuestGraph;
namespace {
using Args=std::map<std::wstring,std::wstring>;
std::wstring Need(const Args& a,const wchar_t* key){auto it=a.find(key);if(it==a.end()||it->second.empty())throw std::runtime_error("Missing required option: "+G::ToUtf8(key));return it->second;}
unsigned Number(const Args& a,const wchar_t* key,unsigned fallback){auto it=a.find(key);if(it==a.end())return fallback;std::uint64_t n=0;if(it->second.empty())throw std::runtime_error("Empty number");for(auto c:it->second){if(c<L'0'||c>L'9'||n>65535)throw std::runtime_error("Expected number from 0 to 65535");n=n*10+static_cast<unsigned>(c-L'0');}if(n>65535)throw std::runtime_error("Number exceeds 65535");return static_cast<unsigned>(n);}
bool Flag(const Args& a,const wchar_t* key,bool fallback){auto it=a.find(key);if(it==a.end())return fallback;if(it->second==L"true")return true;if(it->second==L"false")return false;throw std::runtime_error("Boolean options require true or false");}
void Allowed(const Args& a,std::initializer_list<std::wstring_view> keys){for(const auto& [key,value]:a){(void)value;if(std::find(keys.begin(),keys.end(),key)==keys.end())throw std::runtime_error("Unknown option for command: "+G::ToUtf8(key));}}
G::Document Base(const Args& args){
    if(args.contains(L"--base")){if(args.contains(L"--quest"))throw std::runtime_error("Use --base or --quest, not both");return A::ReadGraph(Need(args,L"--base"));}
    return G::EmptyTemplate(Need(args,L"--quest"));
}
}
int wmain(int argc,wchar_t** argv){
    try{
        if(argc<2||std::wstring_view(argv[1])==L"help"||std::wstring_view(argv[1])==L"--help"){
            std::cout<<"QuestAuthor 1 - offline Quest Workshop authoring\n"
                "outline --quest ID|--base FILE --input UTF8.txt --out NEW_DIRECTORY\n"
                "sequence --quest ID|--base FILE --input UTF8.txt --out NEW_DIRECTORY [--stage 10 --objective 10 --spacing 10 --success true --failure false]\n"
                "block --base FILE --input BLOCK.ckquest --out NEW_DIRECTORY [--prefix Chapter2_ --stage 100 --objective 100 --spacing 10]\n"
                "inspect --input FILE.ckquest (JSON stdout; exit 2 for validation errors)\n"
                "export --input FILE.ckquest --out NEW_DIRECTORY\n"
                "refactor --base FILE --node ID --kind stage|objective|alias|property --value NEW_VALUE --out NEW_DIRECTORY\n"
                "annotate --base FILE --node ID --out NEW_DIRECTORY [--title TITLE --input UTF8_BODY.txt]\n"
                "card --base FILE --kind dialogue|note --title TITLE --input UTF8_BODY.txt --out NEW_DIRECTORY [--stage INDEX]\n"
                "syntax (JSON outline syntax and example)\n"
                "All outputs are new revision bundles. Native records and scripts are created/bound/compiled in CK.\n";return 0;
        }
        const std::wstring command=argv[1];Args args;
        for(int i=2;i<argc;i+=2){if(i+1>=argc||!std::wstring_view(argv[i]).starts_with(L"--")||!args.emplace(argv[i],argv[i+1]).second)throw std::runtime_error("Options must be unique --name value pairs");}
        G::Document d;std::wstring review,input;
        if(command==L"syntax"){Allowed(args,{});std::cout<<"{\"schema\":1,\"syntax\":"<<A::Json(CKWTQuestBuildout::OutlineSyntax)<<",\"example\":"<<A::Json(CKWTQuestBuildout::OutlineExample)<<"}\n";return 0;}
        if(command==L"card"){
            Allowed(args,{L"--base",L"--kind",L"--title",L"--input",L"--out",L"--stage"});d=A::ReadGraph(Need(args,L"--base"));auto kind=Need(args,L"--kind");
            if(kind!=L"dialogue"&&kind!=L"note")throw std::runtime_error("Card kind must be dialogue or note");
            std::uint32_t stage=0;if(args.contains(L"--stage")){auto index=Number(args,L"--stage",0);for(const auto& n:d.nodes)if(n.kind==G::NodeKind::Stage&&n.index==index)stage=n.id;if(!stage)throw std::runtime_error("Stage index not found");}
            auto title=Need(args,L"--title");input=A::ReadText(Need(args,L"--input"),65536);
            double right=40,top=40;for(const auto& n:d.nodes)right=std::max(right,n.x+260);if(stage)top=d.Find(stage)->y;
            auto& card=G::AddNode(d,kind==L"dialogue"?G::NodeKind::Dialogue:G::NodeKind::Note,right,top);card.title=title;card.text=input;
            if(stage&&!G::AddEdge(d,stage,card.id,G::EdgeKind::Data,L"Authoring notes / dialogue"))throw std::runtime_error("Cannot attach planning card");
            review=L"Added "+kind+L" planning card #"+std::to_wstring(card.id)+L". Native dialogue responses, conditions, voice and event bindings still need authoring in CK.";
        }else if(command==L"inspect"||command==L"export"){
            if(command==L"inspect")Allowed(args,{L"--input"});else Allowed(args,{L"--input",L"--out"});
            d=A::ReadGraph(Need(args,L"--input"));auto r=A::Analyze(d);
            if(command==L"inspect"){std::cout<<A::ReportJson(d,r);return r.valid?0:2;}
        }else if(command==L"outline"||command==L"sequence"){
            if(command==L"outline")Allowed(args,{L"--quest",L"--base",L"--input",L"--out"});
            else Allowed(args,{L"--quest",L"--base",L"--input",L"--out",L"--stage",L"--objective",L"--spacing",L"--success",L"--failure"});
            d=Base(args);input=A::ReadText(Need(args,L"--input"));CKWTQuestBuildout::OutlineResult result;
            if(command==L"outline")result=CKWTQuestBuildout::BuildOutline(d,input);
            else {CKWTQuestSequence::Options o;o.stageStart=Number(args,L"--stage",10);o.objectiveStart=Number(args,L"--objective",10);o.spacing=Number(args,L"--spacing",10);o.success=Flag(args,L"--success",true);o.failure=Flag(args,L"--failure",false);result=CKWTQuestSequence::Build(d,input,o);}
            review=CKWTQuestBuildout::Describe(result);if(!result.ok)throw std::runtime_error(G::ToUtf8(review));d=std::move(result.document);
        }else if(command==L"block"){
            Allowed(args,{L"--base",L"--input",L"--out",L"--stage",L"--objective",L"--spacing",L"--prefix"});d=A::ReadGraph(Need(args,L"--base"));
            CKWTQuestBlocks::Options o;o.firstStage=Number(args,L"--stage",100);o.firstObjective=Number(args,L"--objective",100);o.spacing=Number(args,L"--spacing",10);if(args.contains(L"--prefix"))o.prefix=args.at(L"--prefix");
            auto plan=CKWTQuestBlocks::Instantiate(d,A::Read(Need(args,L"--input")),o);review=CKWTQuestBlocks::Describe(plan);if(!plan.ok)throw std::runtime_error(G::ToUtf8(review));d=std::move(plan.document);
        }else if(command==L"refactor"||command==L"annotate"){
            Allowed(args,command==L"refactor"?std::initializer_list<std::wstring_view>{L"--base",L"--node",L"--kind",L"--value",L"--out"}:std::initializer_list<std::wstring_view>{L"--base",L"--node",L"--title",L"--input",L"--out"});
            d=A::ReadGraph(Need(args,L"--base"));auto idText=Need(args,L"--node");std::uint64_t id=0;for(auto c:idText){if(c<L'0'||c>L'9'||id>UINT32_MAX)throw std::runtime_error("Invalid node ID");id=id*10+static_cast<unsigned>(c-L'0');}if(id>UINT32_MAX||!d.Find(static_cast<std::uint32_t>(id)))throw std::runtime_error("Node ID not found");
            const auto node=static_cast<std::uint32_t>(id);
            if(command==L"annotate"){
                if(!args.contains(L"--title")&&!args.contains(L"--input"))throw std::runtime_error("Provide --title or --input");
                if(args.contains(L"--title"))d.Find(node)->title=args.at(L"--title");if(args.contains(L"--input"))d.Find(node)->text=A::ReadText(args.at(L"--input"),65536);
                (void)G::Encode(d);review=L"Updated node "+std::to_wstring(node)+L" title/text. Review generated fragments if editing a condition or custom source.";
            }else{
                CKWTQuestEditing::Request request;request.node=node;auto kind=Need(args,L"--kind");auto value=Need(args,L"--value");
                if(kind==L"stage"||kind==L"objective"){request.kind=kind==L"stage"?CKWTQuestEditing::Kind::RenumberStage:CKWTQuestEditing::Kind::RenumberObjective;request.index=Number(args,L"--value",0);}
                else if(kind==L"alias"||kind==L"property"){request.kind=kind==L"alias"?CKWTQuestEditing::Kind::RenameAlias:CKWTQuestEditing::Kind::RenameProperty;request.name=value;}
                else throw std::runtime_error("Unknown refactor kind");auto plan=CKWTQuestEditing::Refactor(d,request);review=CKWTQuestEditing::Describe(plan);if(!plan.ok)throw std::runtime_error(G::ToUtf8(review));d=std::move(plan.document);
            }
        }else throw std::runtime_error("Unknown command; run QuestAuthor help");
        auto report=A::Analyze(d);if(!report.valid){std::cout<<A::ReportJson(d,report);return 2;}
        auto out=Need(args,L"--out");A::Bundle(out,d,review,input);
        std::cout<<"{\"ok\":true,\"quest\":"<<A::Json(d.questEditorId)<<",\"workspace\":"<<A::Json((A::fs::absolute(out)/L"workspace.ckquest").wstring())<<",\"report\":"<<A::Json((A::fs::absolute(out)/L"report.json").wstring())<<"}\n";return 0;
    }catch(const std::exception& e){auto text=G::FromUtf8(e.what());std::cout<<"{\"ok\":false,\"error\":"<<A::Json(text?*text:L"Authoring operation failed")<<"}\n";return 1;}
}
