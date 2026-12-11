// Record only the selected Fallout process. Packet QPC timestamps share a clock
// with Python perf_counter and determine the sample position in the video timeline.
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <audioclientactivationparams.h>
#include <wrl.h>
#include <wrl/implements.h>
#include <filesystem>
#include <fstream>
#include <vector>
#include <cstdio>
#include <cmath>
#include <algorithm>
#include <cstdint>
#include <stdexcept>
using namespace Microsoft::WRL;
struct Handle {
    HANDLE value=CreateEventW(nullptr,FALSE,FALSE,nullptr);
    ~Handle(){if(value)CloseHandle(value);}
};
void check(HRESULT hr) { if(FAILED(hr))throw hr; }
struct Completion final : RuntimeClass<RuntimeClassFlags<ClassicCom>, IActivateAudioInterfaceCompletionHandler, FtmBase> {
    Handle event;
    ComPtr<IAudioClient> client;
    HRESULT status=E_PENDING;
    STDMETHOD(ActivateCompleted)(IActivateAudioInterfaceAsyncOperation* op) override {
        ComPtr<IUnknown> obj;
        HRESULT result=E_FAIL;
        status=op->GetActivateResult(&result,&obj);
        if(SUCCEEDED(status))status=result;
        if(SUCCEEDED(status))status=obj.As(&client);
        SetEvent(event.value);
        return S_OK;
    }
};
double now(){
    LARGE_INTEGER tick,freq;QueryPerformanceCounter(&tick);QueryPerformanceFrequency(&freq);
    return double(tick.QuadPart)/double(freq.QuadPart);
}
int wmain(int argc,wchar_t**argv){
    if(argc!=5)return 2;
    try{
        const DWORD pid=std::stoul(argv[1]);
        const double start=std::stod(argv[2]),duration=std::stod(argv[3]);
        if(!pid || !(duration>0 && duration<=300) || std::abs(start-now())>30)return 2;
        check(CoInitializeEx(nullptr,COINIT_MULTITHREADED));
        AUDIOCLIENT_ACTIVATION_PARAMS settings{};
        settings.ActivationType=AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK;
        settings.ProcessLoopbackParams.TargetProcessId=pid;
        settings.ProcessLoopbackParams.ProcessLoopbackMode=PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE;
        PROPVARIANT arg{};arg.vt=VT_BLOB;arg.blob.cbSize=sizeof(settings);arg.blob.pBlobData=reinterpret_cast<BYTE*>(&settings);
        auto complete=Make<Completion>();
        ComPtr<IActivateAudioInterfaceAsyncOperation> op;
        check(ActivateAudioInterfaceAsync(VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK,__uuidof(IAudioClient),&arg,complete.Get(),&op));
        if(WaitForSingleObject(complete->event.value,8000)!=WAIT_OBJECT_0)return 3;
        check(complete->status);
        WAVEFORMATEX fmt{WAVE_FORMAT_PCM,2,48000,192000,4,16,0};
        auto client=complete->client;
        Handle wake;
        check(client->Initialize(AUDCLNT_SHAREMODE_SHARED,AUDCLNT_STREAMFLAGS_LOOPBACK|AUDCLNT_STREAMFLAGS_EVENTCALLBACK|AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM,0,0,&fmt,nullptr));
        check(client->SetEventHandle(wake.value));
        ComPtr<IAudioCaptureClient> cap;check(client->GetService(IID_PPV_ARGS(&cap)));
        const auto frames=static_cast<int64_t>(std::llround(duration*48000));
        std::vector<int16_t> pcm(frames*2);
        unsigned packets=0,badTimestamps=0;
        check(client->Start());
        while(now()<start+duration+.08){
            WaitForSingleObject(wake.value,40);
            UINT32 size=0;check(cap->GetNextPacketSize(&size));
            while(size){
                UINT32 n;BYTE* data;DWORD flags;UINT64 dev,qpc;
                check(cap->GetBuffer(&data,&n,&flags,&dev,&qpc));
                if(flags&AUDCLNT_BUFFERFLAGS_TIMESTAMP_ERROR)++badTimestamps;
                auto offset=static_cast<int64_t>(std::llround((double(qpc)*1e-7-start)*48000));
                auto first=std::max<int64_t>(0,-offset),last=std::min<int64_t>(n,frames-offset);
                if(last>first && !(flags&AUDCLNT_BUFFERFLAGS_SILENT)){
                    memcpy(pcm.data()+2*(offset+first),data+4*first,4*(last-first));++packets;
                }
                check(cap->ReleaseBuffer(n));check(cap->GetNextPacketSize(&size));
            }
        }
        check(client->Stop());
        std::ofstream out(std::filesystem::path(argv[4]),std::ios::binary);
        auto word=[&](uint32_t x){out.write(reinterpret_cast<char*>(&x),4);};
        auto bytes=static_cast<uint32_t>(4*frames);
        out.write("RIFF",4);word(36+bytes);out.write("WAVEfmt ",8);word(16);
        out.write(reinterpret_cast<char*>(&fmt),16);out.write("data",4);word(bytes);
        out.write(reinterpret_cast<const char*>(pcm.data()),bytes);
        std::printf("process=%lu audioPackets=%u flaggedTimestamps=%u\n",pid,packets,badTimestamps);
        return out && packets ? 0 : 4;
    } catch(HRESULT hr){std::fprintf(stderr,"WASAPI HRESULT %08lx\n",hr);return 1;}
      catch(const std::exception& e){std::fprintf(stderr,"%s\n",e.what());return 2;}
}

