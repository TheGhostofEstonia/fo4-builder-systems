// One bounded Windows Graphics Capture frame from this installation's CK render pane.
// From native/build in an x64 Visual Studio developer prompt with a recent Windows 10/11 SDK:
// cl /nologo /EHsc /std:c++20 /utf-8 /O2 /DUNICODE /D_UNICODE ../viewport_capture.cpp /Fe:viewport_capture.exe /link user32.lib
#include <windows.h>
#include <dwmapi.h>
#include <d3d11.h>
#include <dxgi.h>
#include <windows.graphics.capture.interop.h>
#include <windows.graphics.directx.direct3d11.interop.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Graphics.Capture.h>
#include <winrt/Windows.Graphics.DirectX.Direct3D11.h>
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <fcntl.h>
#include <io.h>
#include <stdexcept>
#include <thread>
#include <vector>

#pragma comment(lib, "windowsapp")
#pragma comment(lib, "d3d11")
#pragma comment(lib, "dwmapi")

namespace cap = winrt::Windows::Graphics::Capture;
namespace dx = winrt::Windows::Graphics::DirectX;
namespace fs = std::filesystem;

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

void validate(HWND pane, DWORD pid) {
    DWORD actual{};
    GetWindowThreadProcessId(pane, &actual);
    check(actual == pid && IsWindowVisible(pane) && !IsIconic(GetAncestor(pane, GA_ROOT)),
          "CK render pane is hidden, minimized, closed, or has changed process");
    wchar_t title[1024]{};
    GetWindowTextW(pane, title, 1024);
    const std::wstring name(title);
    check(name == L"Render Window" || name.find(L"camera") != std::wstring::npos,
          "Expected a CK render pane");
    winrt::handle process{OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid)};
    wchar_t path[32768]{}, self[32768]{};
    DWORD length = 32768;
    check(process && QueryFullProcessImageNameW(process.get(), 0, path, &length) &&
          GetModuleFileNameW(nullptr, self, 32768), "Cannot verify editor installation");
    auto dir = fs::path(self).parent_path(); // Tools/CKWorldTools/native/build
    for (int i = 0; i < 4; ++i) dir = dir.parent_path();
    check(fs::equivalent(path, dir / L"CreationKit.exe"), "Expected the sibling Fallout 4 Creation Kit");
}

int wmain(int argc, wchar_t** argv) {
    try {
        check(argc == 3, "Usage: viewport_capture CK_PID RENDER_HWND");
        const auto pid = static_cast<DWORD>(std::stoul(argv[1]));
        auto pane = reinterpret_cast<HWND>(std::stoull(argv[2]));
        SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        validate(pane, pid);
        HWND root = GetAncestor(pane, GA_ROOT);
        check(root == pane, "Undock the CK Render Window for an isolated compositor surface");
        winrt::init_apartment(winrt::apartment_type::multi_threaded);
        check(cap::GraphicsCaptureSession::IsSupported(), "Window-targeted capture unavailable");
        winrt::com_ptr<ID3D11Device> device;
        winrt::com_ptr<ID3D11DeviceContext> context;
        winrt::check_hresult(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr,
            D3D11_CREATE_DEVICE_BGRA_SUPPORT, nullptr, 0, D3D11_SDK_VERSION, device.put(), nullptr, context.put()));
        auto dxgi = device.as<IDXGIDevice>();
        winrt::com_ptr<IInspectable> native;
        winrt::check_hresult(CreateDirect3D11DeviceFromDXGIDevice(dxgi.get(), native.put()));
        auto direct = native.as<dx::Direct3D11::IDirect3DDevice>();
        auto factory = winrt::get_activation_factory<cap::GraphicsCaptureItem, IGraphicsCaptureItemInterop>();
        cap::GraphicsCaptureItem item{nullptr};
        winrt::check_hresult(factory->CreateForWindow(root, winrt::guid_of<cap::GraphicsCaptureItem>(),
                                                      winrt::put_abi(item)));
        const auto size = item.Size();
        check(size.Width > 0 && size.Height > 0 && size.Width <= 8192 && size.Height <= 8192,
              "Unexpected capture dimensions");
        auto pool = cap::Direct3D11CaptureFramePool::CreateFreeThreaded(direct,
                     dx::DirectXPixelFormat::B8G8R8A8UIntNormalized, 1, size);
        auto session = pool.CreateCaptureSession(item);
        session.IsCursorCaptureEnabled(false);
        session.StartCapture();
        cap::Direct3D11CaptureFrame frame{nullptr};
        const auto until = std::chrono::steady_clock::now() + std::chrono::seconds(4);
        while (!frame && std::chrono::steady_clock::now() < until) {
            std::this_thread::sleep_for(std::chrono::milliseconds(15));
            frame = pool.TryGetNextFrame();
        }
        check(static_cast<bool>(frame), "No CK compositor frame within four seconds");
        check(frame.ContentSize().Width == size.Width && frame.ContentSize().Height == size.Height,
              "Window resized during capture; retry");
        auto access = frame.Surface().as<Windows::Graphics::DirectX::Direct3D11::IDirect3DDxgiInterfaceAccess>();
        winrt::com_ptr<ID3D11Texture2D> texture;
        winrt::check_hresult(access->GetInterface(IID_PPV_ARGS(texture.put())));
        RECT bounds{}, client{};
        auto matches = [&] { return bounds.right - bounds.left == size.Width &&
                                    bounds.bottom - bounds.top == size.Height; };
        if (FAILED(DwmGetWindowAttribute(root, DWMWA_EXTENDED_FRAME_BOUNDS, &bounds, sizeof(bounds))) || !matches())
            check(GetWindowRect(root, &bounds) && matches(), "Could not map capture to exact client rectangle");
        check(GetClientRect(pane, &client) != FALSE, "Could not resolve render client geometry");
        POINT origin{};
        check(ClientToScreen(pane, &origin) != FALSE, "Could not locate render client");
        const int x = origin.x - bounds.left, y = origin.y - bounds.top;
        const int width = client.right, height = client.bottom;
        check(width >= 64 && height >= 64 && x >= 0 && y >= 0 &&
              x + width <= size.Width && y + height <= size.Height, "Render client outside captured window");
        D3D11_TEXTURE2D_DESC desc{};
        texture->GetDesc(&desc);
        desc.Width = width; desc.Height = height; desc.Usage = D3D11_USAGE_STAGING;
        desc.BindFlags = 0; desc.MiscFlags = 0; desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        winrt::com_ptr<ID3D11Texture2D> staging;
        winrt::check_hresult(device->CreateTexture2D(&desc, nullptr, staging.put()));
        D3D11_BOX box{UINT(x), UINT(y), 0, UINT(x+width), UINT(y+height), 1};
        context->CopySubresourceRegion(staging.get(), 0, 0, 0, 0, texture.get(), 0, &box);
        D3D11_MAPPED_SUBRESOURCE mapped{};
        winrt::check_hresult(context->Map(staging.get(), 0, D3D11_MAP_READ, 0, &mapped));
        std::vector<unsigned char> pngRows((size_t(width)*3 + 1) * height);
        unsigned char low = 255, high = 0;
        for (int row = 0; row < height; ++row) {
            auto* p = static_cast<const unsigned char*>(mapped.pData) + row * mapped.RowPitch;
            auto* q = pngRows.data() + row * (size_t(width) * 3 + 1) + 1;
            for (int col = 0; col < width; ++col, p += 4, q += 3) {
                q[0] = p[2]; q[1] = p[1]; q[2] = p[0];
                unsigned char lum = (p[0] + 2*p[1] + p[2]) / 4;
                low = (std::min)(low, lum); high = (std::max)(high, lum);
            }
        }
        context->Unmap(staging.get(), 0);
        frame.Close(); session.Close(); pool.Close();
        validate(pane, pid);
        check(high - low > 3, "Render client is blank or uniform; no image saved");
        _setmode(_fileno(stdout), _O_BINARY);
        uint32_t header[2]{uint32_t(width), uint32_t(height)};
        check(fwrite(header, sizeof(header), 1, stdout) == 1 &&
              fwrite(pngRows.data(), 1, pngRows.size(), stdout) == pngRows.size(), "Image output failed");
        return 0;
    } catch (const winrt::hresult_error& e) {
        fprintf(stderr, "Capture error 0x%08X: %ls\n", unsigned(e.code().value), e.message().c_str());
    } catch (const std::exception& e) {
        fprintf(stderr, "%s\n", e.what());
    }
    return 1;
}
