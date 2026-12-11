// Sample the foreground game's client rectangle directly into a scaled DIB.
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include <mmsystem.h>
#include <wrl/client.h>
#include <cstdint>
using Microsoft::WRL::ComPtr;

#include <fcntl.h>
#include <io.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <vector>
double clockSeconds(){
    LARGE_INTEGER ticks,hz;QueryPerformanceCounter(&ticks);QueryPerformanceFrequency(&hz);
    return double(ticks.QuadPart)/hz.QuadPart;
}
// Use the adapter which owns the game's monitor on hybrid-GPU machines.
class DesktopFrame {
    ComPtr<ID3D11Device> device;
    ComPtr<ID3D11DeviceContext> context;
    ComPtr<IDXGIOutputDuplication> duplication;
    ComPtr<ID3D11Texture2D> staging;
    RECT monitor{};
public:
    bool open(HWND window){
        ComPtr<IDXGIFactory1> factory;
        if(FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&factory))))return false;
        for(UINT n=0;;++n){
            ComPtr<IDXGIAdapter1> adapter;
            if(factory->EnumAdapters1(n,&adapter)!=S_OK)break;
            for(UINT j=0;;++j){
                ComPtr<IDXGIOutput> out;
                if(adapter->EnumOutputs(j,&out)!=S_OK)break;
                DXGI_OUTPUT_DESC d{};out->GetDesc(&d);
                if(d.Monitor!=MonitorFromWindow(window,MONITOR_DEFAULTTONEAREST))continue;
                ComPtr<IDXGIOutput1> output;
                if(FAILED(out.As(&output)) || FAILED(D3D11CreateDevice(adapter.Get(),D3D_DRIVER_TYPE_UNKNOWN,nullptr,0,nullptr,0,D3D11_SDK_VERSION,&device,nullptr,&context)))return false;
                monitor=d.DesktopCoordinates;
                return SUCCEEDED(output->DuplicateOutput(device.Get(),&duplication));
            }
        }
        return false;
    }
    bool grab(POINT origin,RECT client,int w,int h,void* target){
        DXGI_OUTDUPL_FRAME_INFO frame{};ComPtr<IDXGIResource> resource;
        if(duplication->AcquireNextFrame(3,&frame,&resource)!=S_OK)return false;
        ComPtr<ID3D11Texture2D> tex;
        bool ok=SUCCEEDED(resource.As(&tex));
        if(ok && !staging){
            D3D11_TEXTURE2D_DESC desc;tex->GetDesc(&desc);
            desc.Usage=D3D11_USAGE_STAGING;desc.BindFlags=0;desc.MiscFlags=0;desc.CPUAccessFlags=D3D11_CPU_ACCESS_READ;
            ok=SUCCEEDED(device->CreateTexture2D(&desc,nullptr,&staging));
        }
        if(ok)context->CopyResource(staging.Get(),tex.Get());
        duplication->ReleaseFrame();
        if(!ok)return false;
        D3D11_MAPPED_SUBRESOURCE map{};
        if(FAILED(context->Map(staging.Get(),0,D3D11_MAP_READ,0,&map)))return false;
        int left=origin.x-monitor.left,top=origin.y-monitor.top;
        if(left<0 || top<0 || left+client.right>monitor.right-monitor.left || top+client.bottom>monitor.bottom-monitor.top){
            context->Unmap(staging.Get(),0);return false;
        }
        for(int y=0;y<h;++y){
            auto* row=reinterpret_cast<const uint32_t*>(static_cast<const BYTE*>(map.pData)+(top+y*client.bottom/h)*map.RowPitch)+left;
            auto* dst=static_cast<uint32_t*>(target)+y*w;
            for(int x=0;x<w;++x)dst[x]=row[x*client.right/w];
        }
        context->Unmap(staging.Get(),0);return true;
    }
};
int wmain(int argc,wchar_t**argv){
    if(argc!=8)return 2;
    const auto window=reinterpret_cast<HWND>(_wcstoui64(argv[1],nullptr,10));
    const auto pid=wcstoul(argv[2],nullptr,10);
    const double start=wcstod(argv[3],nullptr);
    const int seconds=_wtoi(argv[4]),fps=_wtoi(argv[5]),w=_wtoi(argv[6]),h=_wtoi(argv[7]);
    DWORD owner=0;GetWindowThreadProcessId(window,&owner);
    if(!pid || owner!=pid || seconds<=0 || seconds>300 || fps<1 || fps>60 || w<1 || w>4096 || h<1 || h>4096)return 2;
    SetProcessDPIAware();_setmode(_fileno(stdout),_O_BINARY);
    RECT client{};GetClientRect(window,&client);POINT origin{};ClientToScreen(window,&origin);
    HDC screen=GetDC(nullptr),dc=CreateCompatibleDC(screen);
    BITMAPINFO info{};auto& header=info.bmiHeader;header.biSize=sizeof(header);header.biWidth=w;header.biHeight=-h;
    header.biPlanes=1;header.biBitCount=32;header.biCompression=BI_RGB;
    void* bits=nullptr;HBITMAP dib=CreateDIBSection(screen,&info,DIB_RGB_COLORS,&bits,nullptr,0);
    if(!dib)return 3;
    auto old=SelectObject(dc,dib);SetStretchBltMode(dc,COLORONCOLOR);
    const size_t count=size_t(w)*h*4;
    DesktopFrame desktop;bool accelerated=desktop.open(window);bool haveFrame=false;
    timeBeginPeriod(1);
    int duplicate=0,total=seconds*fps,code=0;
    for(int frame=0;frame<total;){
        double wait=start+double(frame)/fps-clockSeconds();
        if(wait>.001)Sleep(static_cast<DWORD>(wait*1000));
        if(GetForegroundWindow()!=window){code=4;break;}
        bool fresh=accelerated && desktop.grab(origin,client,w,h,bits);
        if(!fresh && (!accelerated || !haveFrame)){
            if(!StretchBlt(dc,0,0,w,h,screen,origin.x,origin.y,client.right,client.bottom,SRCCOPY)){code=5;break;}
            GdiFlush();
        }
        haveFrame=true;
        int last=std::clamp(int(std::lround((clockSeconds()-start)*fps)),frame,total-1);
        duplicate+=last-frame;
        for(;frame<=last;++frame)if(std::fwrite(bits,1,count,stdout)!=count){code=6;break;}
        if(code)break;
    }
    timeEndPeriod(1);
    std::fflush(stdout);SelectObject(dc,old);DeleteObject(dib);DeleteDC(dc);ReleaseDC(nullptr,screen);
    std::fprintf(stderr,"dxgi=%d frames=%d duplicates=%d\n",accelerated,total,duplicate);
    return code;
}

