#include <F4SE/F4SE.h>
#include <RE/Fallout.h>
#include <DearModdingUI/Client.h>
#include <DearModdingUI/UI.h>
#include <Windows.h>
#include <algorithm>
#include "scenery.h"
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <mutex>
#include <optional>


namespace {
using Clock=std::chrono::steady_clock;
constexpr auto plugin="000UPTFINAL.esp";
constexpr float tau=6.28318530718f;
constexpr unsigned count=32;
constexpr unsigned atlasWidth=256;
constexpr unsigned atlasBytes=atlasWidth*atlasWidth*4;
dmui::Client hud("upt.moongarden","Moon Garden",{1,0});
std::optional<DMUI_PageHandle> page;
std::optional<dmui::ImageResource> atlas;
std::mutex hudMutex;
std::atomic<bool> visible=false;
std::atomic<unsigned> frameCount=0,sprites=0;
std::atomic<int> contentW=0,contentH=0;
std::atomic<unsigned> atlasStatus=0;
bool ready=false,demand=false,wasInGarden=false;
bool runningScenery=false;
RE::TESObjectCELL* activeGarden=nullptr;
int lastW=0,lastH=0;
unsigned traceSamples=0;
Clock::time_point nextTick{},nextTrace{};
const auto animationOrigin=Clock::now();
std::ofstream logFile;
bool upload();

float noise(unsigned seed) {
    std::uint32_t x=seed+0x9E3779B9u;
    x^=x>>16;x*=0x85ebca6bu;x^=x>>13;x*=0xc2b2ae35u;x^=x>>16;
    return float(x>>8)*(1.f/16777216.f);
}
void draw() {
    if(!visible.load(std::memory_order_relaxed))return;
    std::unique_lock lock(hudMutex,std::try_to_lock);
    if(!lock)return;
    if(!atlas){
        // The image API belongs to Dear Modding UI's active render thread.
        static Clock::time_point nextUpload{};
        const auto now=Clock::now();
        if(now<nextUpload)return;
        nextUpload=now+std::chrono::seconds(2);
        if(!upload())return;
    }
    auto corner=dmui::ui::GetCursorScreenPos();
    auto region=dmui::ui::GetContentRegionAvail();
    contentW=int(region.x);contentH=int(region.y);
    if(region.x<40 || region.y<40)return;
    const float t=std::chrono::duration<float>(Clock::now()-animationOrigin).count();
    const float s=std::clamp(region.y/1080.f,.48f,3.8f);
    unsigned drawn=0;
    for(unsigned i=0;i<count;++i){
        const auto key=i*11;
        const float depth=noise(key+1),speed=.011f+.019f*depth;
        const float fall=std::fmod(noise(key+2)+t*speed,1.f);
        const float flutter=t*(.39f+.32f*depth)+noise(key+3)*tau;
        const float x=std::fmod(noise(key+4)+t*(.0007f+.0017f*depth)+.023f*std::sin(flutter)+1.f,1.f);
        const float y=fall*1.10f-.05f;
        const float size=(9.f+18.f*depth)*s;
        const float w=size*(.35f+.65f*std::abs(std::cos(flutter*.8f)));
        const unsigned f=unsigned(std::floor(16.f*(.5f+.5f*std::sin(flutter*.72f+noise(key+5)*tau))))%16;
        const float shimmer=.66f+.18f*std::sin(flutter*1.4f);
        const float edge=std::clamp(std::min(fall,1.f-fall)*20.f,0.f,1.f);
        DMUI_ImageDrawOptions opt{};
        opt.structSize=sizeof(opt);opt.size={w,size};
        opt.uv0={(f%4)*.25f,(f/4)*.25f};opt.uv1={opt.uv0.x+.25f,opt.uv0.y+.25f};
        opt.tint={1.f,.85f+.14f*depth,1.f,(.53f+.38f*depth)*shimmer*edge};
        dmui::ui::SetCursorScreenPos({corner.x+x*region.x-w*.5f,corner.y+y*region.y-size*.5f});
        drawn+=hud.DrawImage(atlas->Handle(),opt)?1:0;
    }
    dmui::ui::SetCursorScreenPos(corner);
    ++frameCount;sprites=drawn;
}

void connect() {
    std::scoped_lock lock(hudMutex);
    if(!hud.Connect()){logFile<<"DMUI connect "<<hud.LastResult()<<std::endl;return;}
    page=hud.AddPage({.id="upt.moongarden.petals",.displayName="Moon Garden petals",.kind=DMUI_PAGE_KIND_OVERLAY},draw);
    logFile<<"DMUI page "<<bool(page)<<" result "<<hud.LastResult()<<std::endl;
}

bool upload() {
    if(atlas)return true;
    HMODULE module=nullptr;
    if(!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                           reinterpret_cast<LPCWSTR>(&upload),&module))return false;
    auto source=FindResourceW(module,MAKEINTRESOURCEW(101),MAKEINTRESOURCEW(10));
    if(!source || SizeofResource(module,source)!=atlasBytes)return false;
    const void* pixels=LockResource(LoadResource(module,source));
    if(!pixels)return false;
    DMUI_ImageDescriptor desc{sizeof(desc),atlasWidth,atlasWidth,DMUI_PIXEL_FORMAT_RGBA8_UNORM,0,
                               atlasWidth*4,atlasBytes,pixels};
    atlas=hud.CreateImage(desc);
    atlasStatus=hud.LastResult();
    return !!atlas;
}
struct ClientArea{int w,h;};
BOOL CALLBACK inspectWindow(HWND wnd,LPARAM data){
    DWORD pid=0;GetWindowThreadProcessId(wnd,&pid);
    if(pid!=GetCurrentProcessId() || !IsWindowVisible(wnd) || GetWindow(wnd,GW_OWNER))return TRUE;
    RECT r{};if(!GetClientRect(wnd,&r))return TRUE;
    auto& area=*reinterpret_cast<ClientArea*>(data);
    if(r.right>0 && r.bottom>0 && r.right*r.bottom>area.w*area.h)area={r.right,r.bottom};
    return TRUE;
}
void updateHud(bool on) {
    visible=on;
    if(!page || (!on && !demand))return;
    std::scoped_lock lock(hudMutex);
    if(on) {
        ClientArea area{};EnumWindows(inspectWindow,reinterpret_cast<LPARAM>(&area));
        if(area.w<80 || area.h<80)return;
        if(lastW!=area.w || lastH!=area.h){
            DMUI_ManagedOverlayOptions o{};o.structSize=sizeof(o);o.anchor=DMUI_OVERLAY_ANCHOR_TOP_LEFT;
            o.minimumSize=o.maximumSize={float(area.w),float(area.h)};o.opacity=1;o.contentScale=1;
            if(!hud.ConfigureOverlay(*page,o)){logFile<<"DMUI layout "<<hud.LastResult()<<std::endl;return;}
            lastW=area.w;lastH=area.h;
        }
    }
    if(on!=demand && (on?hud.RequestFrame(*page):hud.ReleaseFrame(*page)))demand=on;
}
float rotateHand(RE::TESObjectREFR* ref,float yaw){
    if(!ref || !ref->Get3D())return -1.f;
    ref->SetAngleOnReference({0,0,yaw});
    ref->Update3DPosition(false);
    auto root=ref->Get3D();
    if(!root)return -1.f;
    // Both meshes are authored pointing north. Map local +Y to the clockwise bearing,
    // compensating for any scene parent rotation while preserving translation and scale.
    const float s=std::sin(yaw),c=std::cos(yaw);
    // The displayed NIF uses the stored basis columns. With the local mesh pointing
    // +Y, a positive reference heading requires this transposed camera-space yaw.
    const RE::NiMatrix3 desired{c,-s,0,0, s,c,0,0, 0,0,1,0};
    root->local.rotate=root->parent?root->parent->world.rotate.Transpose()*desired:desired;
    RE::NiUpdateData update{};root->Update(update);
    auto tip=root->world.rotate.Transpose()*RE::NiPoint3{0,1,0};
    float angle=std::atan2(tip.x,tip.y)*360.f/tau;
    return angle<0?angle+360.f:angle;
}
void tick(){
    auto now=Clock::now();
    if(!ready || (now<nextTick && !wasInGarden))return;
    auto player=RE::PlayerCharacter::GetSingleton();
    auto data=RE::TESDataHandler::GetSingleton();
    if(now<nextTick){
        if(runningScenery && player && player->GetParentCell()==activeGarden && activeGarden)
            scenery::advance(*activeGarden,player->GetPosition(),now);
        return;
    }
    nextTick=now+std::chrono::milliseconds(400);
    auto garden=data?data->LookupForm<RE::TESObjectCELL>(0x3712,plugin):nullptr;
    bool inside=garden && player && player->GetParentCell()==garden && player->Get3D();
    activeGarden=inside?garden:nullptr;
    if(inside!=wasInGarden){scenery::reset();logFile<<"garden "<<inside<<std::endl;wasInGarden=inside;nextTrace={};traceSamples=0;}
    if(!inside){updateHud(false);return;}
    SYSTEMTIME wall{};GetLocalTime(&wall);
    float second=wall.wSecond+wall.wMilliseconds*.001f;
    float m=(wall.wMinute+second/60.f)/60.f,h=(wall.wHour%12+m)/12.f;
    auto minute=data->LookupForm<RE::TESObjectREFR>(0x3714,plugin);
    auto hour=data->LookupForm<RE::TESObjectREFR>(0x3715,plugin);
    const float drawnMinute=rotateHand(minute,m*tau),drawnHour=rotateHand(hour,h*tau);
    auto ui=RE::UI::GetSingleton();
    bool play=ui && ui->GetMenuOpen(RE::BSFixedString("HUDMenu")) && !ui->menuMode &&
        !ui->GetMenuOpen(RE::BSFixedString("Console")) && !ui->GetMenuOpen(RE::BSFixedString("LoadingMenu"));
    runningScenery=ui && !ui->menuMode && !ui->GetMenuOpen(RE::BSFixedString("LoadingMenu"));
    if(runningScenery)scenery::advance(*garden,player->GetPosition(),now);else scenery::pause();
    updateHud(play);
    if(traceSamples<3 && now>=nextTrace) {
        logFile<<"local "<<wall.wHour<<':'<<wall.wMinute<<':'<<wall.wSecond<<" degrees "<<m*360.f<<' '<<h*360.f
               <<" worldDegrees "<<drawnMinute<<' '<<drawnHour<<" loaded "<<bool(minute && minute->Get3D())<<' '<<bool(hour && hour->Get3D())<<" play "<<play
               <<" atlasResult "<<atlasStatus.load()<<" region "<<contentW.load()<<'x'<<contentH.load()
               <<" frames "<<frameCount.load()<<" sprites "<<sprites.load()
               <<" treeTracks "<<scenery::controllerCount(0x379d)<<" riverTracks "<<scenery::controllerCount(0x37ae)<<std::endl;
        nextTrace=now+std::chrono::seconds(10);
        ++traceSamples;
    }
}
void message(F4SE::MessagingInterface::Message* msg){
    switch(msg->type){
    case F4SE::MessagingInterface::kPostPostLoad: connect();break;
    case F4SE::MessagingInterface::kPreLoadGame:ready=false;wasInGarden=false;runningScenery=false;activeGarden=nullptr;scenery::reset();updateHud(false);break;
    case F4SE::MessagingInterface::kGameDataReady:
    case F4SE::MessagingInterface::kPostLoadGame:
    case F4SE::MessagingInterface::kNewGame:ready=true;nextTick={};break;
    }
}
}
F4SE_PLUGIN_VERSION=[]() noexcept {
    F4SE::PluginVersionData d{};d.PluginVersion({1,3,2,0});d.PluginName("MoonGardenRuntime");d.AuthorName("UPT");
    d.UsesAddressLibraryAE(true);d.IsLayoutDependentAE(true);d.CompatibleVersions({REL::Version{1,11,240,0}});return d;
}();
F4SE_PLUGIN_LOAD(const F4SE::LoadInterface* f4se){
    if(f4se->IsEditor() || f4se->RuntimeVersion()!=REL::Version{1,11,240,0})return false;
    F4SE::Init(f4se,F4SE::InitInfo{.hook=false});
    logFile.open("Data/F4SE/Plugins/MoonGardenRuntime.log",std::ios::trunc);
    logFile<<"Moon Garden native runtime 1.2.0"<<std::endl;
    if(!F4SE::GetMessagingInterface()->RegisterListener(message))return false;
    F4SE::GetTaskInterface()->AddTaskPermanent(tick);
    return true;
}
