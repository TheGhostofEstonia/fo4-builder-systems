// Shared, read-only identity check for exact native CK contracts.
#pragma once
#include <windows.h>
#include <bcrypt.h>
#include <array>
#include <cwchar>

namespace CKWTNative {
inline bool ExactCKFile() {
    wchar_t path[32768]{}; GetModuleFileNameW(nullptr, path, 32768);
    const wchar_t* name = wcsrchr(path, L'\\');
    if (!name || _wcsicmp(name + 1, L"CreationKit.exe")) return false;
    HANDLE file = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) return false;
    BCRYPT_ALG_HANDLE algorithm{}; BCRYPT_HASH_HANDLE hash{}; std::array<unsigned char, 32> digest{};
    bool ok = BCryptOpenAlgorithmProvider(&algorithm, BCRYPT_SHA256_ALGORITHM, nullptr, 0) >= 0;
    if (ok) ok = BCryptCreateHash(algorithm, &hash, nullptr, 0, nullptr, 0, 0) >= 0;
    std::array<unsigned char, 65536> block{}; DWORD count{};
    while (ok) {
        if (!ReadFile(file, block.data(), static_cast<DWORD>(block.size()), &count, nullptr)) { ok = false; break; }
        if (!count) break;
        ok = BCryptHashData(hash, block.data(), count, 0) >= 0;
    }
    if (ok) ok = BCryptFinishHash(hash, digest.data(), static_cast<ULONG>(digest.size()), 0) >= 0;
    if (hash) BCryptDestroyHash(hash);
    if (algorithm) BCryptCloseAlgorithmProvider(algorithm, 0);
    CloseHandle(file);
    constexpr std::array<unsigned char, 32> expected = {
        0x22,0x2f,0xd0,0xaa,0xd9,0x49,0xe7,0x67,0x21,0xd8,0x5c,0x92,0x2a,0xe5,0x08,0xad,
        0xa6,0x81,0x6b,0xa2,0xf3,0xe1,0xfc,0x11,0x64,0x7c,0x72,0x39,0xc2,0x4c,0x2e,0x13};
    return ok && digest == expected;
}
} // namespace CKWTNative
