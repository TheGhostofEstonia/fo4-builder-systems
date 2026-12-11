// Editor-only stock archive selection. No game archive or receipt is modified.
#pragma once
#include <windows.h>
#include <bcrypt.h>
#include <array>
#include <cstring>
#include <filesystem>
#include <memory>
#include <mutex>
#include <string>
#include <vector>
#include "archive_manifest.h"

namespace CKWTArchives {
class File {
    HANDLE handle=INVALID_HANDLE_VALUE;
public:
    File()=default;File(const File&)=delete;File& operator=(const File&)=delete;
    ~File(){if(handle!=INVALID_HANDLE_VALUE)CloseHandle(handle);}
    bool Open(const std::filesystem::path& path,bool directory=false){
        if(handle!=INVALID_HANDLE_VALUE)return false;
        handle=CreateFileW(path.c_str(),directory?FILE_LIST_DIRECTORY:GENERIC_READ,
            directory?(FILE_SHARE_READ|FILE_SHARE_WRITE):FILE_SHARE_READ,nullptr,OPEN_EXISTING,
            directory?FILE_FLAG_BACKUP_SEMANTICS:FILE_FLAG_SEQUENTIAL_SCAN,nullptr);
        if(handle==INVALID_HANDLE_VALUE)return false;
        // Reject a reparse/alias escape. The held file handle denies writers and
        // deletion/replacement; held directory handles deny directory renames.
        std::wstring actual(32768,L'\0');const auto count=GetFinalPathNameByHandleW(handle,actual.data(),static_cast<DWORD>(actual.size()),FILE_NAME_NORMALIZED|VOLUME_NAME_DOS);
        if(!count||count>=actual.size())return false;actual.resize(count);
        if(actual.rfind(L"\\\\?\\",0)==0)actual.erase(0,4);
        auto expected=path.lexically_normal();expected.make_preferred();
        return !_wcsicmp(actual.c_str(),expected.c_str());
    }
    bool Hash(std::string& result){
        LARGE_INTEGER zero{};if(handle==INVALID_HANDLE_VALUE||!SetFilePointerEx(handle,zero,nullptr,FILE_BEGIN))return false;
        BCRYPT_ALG_HANDLE algorithm{};BCRYPT_HASH_HANDLE hash{};std::array<unsigned char,32> digest{};
        bool ok=BCryptOpenAlgorithmProvider(&algorithm,BCRYPT_SHA256_ALGORITHM,nullptr,0)>=0;
        if(ok)ok=BCryptCreateHash(algorithm,&hash,nullptr,0,nullptr,0,0)>=0;
        std::array<unsigned char,65536> block{};DWORD count{};
        while(ok){if(!ReadFile(handle,block.data(),static_cast<DWORD>(block.size()),&count,nullptr)){ok=false;break;}
            if(!count)break;ok=BCryptHashData(hash,block.data(),count,0)>=0;}
        if(ok)ok=BCryptFinishHash(hash,digest.data(),static_cast<ULONG>(digest.size()),0)>=0;
        if(hash)BCryptDestroyHash(hash);if(algorithm)BCryptCloseAlgorithmProvider(algorithm,0);
        if(ok){const char* hex="0123456789abcdef";result.clear();for(auto byte:digest){result+=hex[byte>>4];result+=hex[byte&15];}}return ok;
    }
};
enum class Decision {Pass,Redirect,Refuse};
struct Resolution {Decision decision=Decision::Pass;const char* target=nullptr;std::wstring error;};
class Store {
    struct State {bool checked=false,valid=false;std::string alias;std::vector<std::unique_ptr<File>> held;};
    const ManifestEntry* manifest;const std::size_t count;
    std::filesystem::path root;std::vector<std::unique_ptr<File>> directories;
    std::vector<State> states;std::mutex mutex;bool initialized=false;
    std::size_t validated=0,failures=0;
    bool HoldDirectory(const std::filesystem::path& path){
        auto file=std::make_unique<File>();if(!file->Open(path,true))return false;directories.push_back(std::move(file));return true;}
    bool CheckFile(State& state,const std::filesystem::path& path,const char* expected,const char* alternative=nullptr){
        auto file=std::make_unique<File>();std::string actual;
        if(!file->Open(path)||!file->Hash(actual)||(actual!=expected&&(!alternative||actual!=alternative)))return false;
        state.held.push_back(std::move(file));return true;
    }
    bool Validate(std::size_t index){
        auto& state=states[index];if(state.checked)return state.valid;state.checked=true;
        const auto& entry=manifest[index];const std::wstring name=entry.name;
        const auto receipt=root/L"CERemake"/L"repacked-v3"/(name+L".json");
        state.valid=CheckFile(state,receipt,entry.receipt)&&
            CheckFile(state,root/L"Data"/name,entry.active,entry.stock)&&
            CheckFile(state,root/L"CERemake"/L"backup"/name,entry.stock);
        if(state.valid)++validated;else{++failures;state.held.clear();}return state.valid;
    }
public:
    explicit Store(const ManifestEntry* entries=Manifest.data(),std::size_t size=Manifest.size()):manifest(entries),count(size),states(size){}
    bool Initialize(const std::wstring& game){
        std::lock_guard lock(mutex);if(initialized)return true;if(!count||count>18)return false;
        root=std::filesystem::path(game).lexically_normal();
        // Remove a trailing separator so final-handle paths compare exactly.
        if(root.filename().empty())root=root.parent_path();
        for(const auto& path:{root,root/L"Data",root/L"CERemake",root/L"CERemake"/L"backup",root/L"CERemake"/L"repacked-v3"})
            if(!HoldDirectory(path)){directories.clear();return false;}
        for(std::size_t i=0;i<count;++i){std::wstring alias=L"..\\CERemake\\backup\\"+std::wstring(manifest[i].name);
            for(wchar_t c:alias){if(c>127)return false;states[i].alias+=static_cast<char>(c);}}
        initialized=true;return true;
    }
    Resolution Resolve(const char* filename){
        if(!filename)return {};const auto length=strnlen_s(filename,4096);if(!length||length==4096)return {};
        std::wstring wide;wide.reserve(length);for(std::size_t i=0;i<length;++i){const auto c=static_cast<unsigned char>(filename[i]);if(c>=128)return {};wide+=wchar_t(c);}
        std::lock_guard lock(mutex);if(!initialized)return {};
        auto requested=(root/L"Data"/wide).lexically_normal();requested.make_preferred();
        for(std::size_t i=0;i<count;++i){auto expected=root/L"Data"/manifest[i].name;expected.make_preferred();
            if(_wcsicmp(requested.c_str(),expected.c_str()))continue;
            if(!Validate(i))return {Decision::Refuse,nullptr,L"Stock editor archive validation failed: "+std::wstring(manifest[i].name)+L". Active archive, stock backup or repack receipt changed or could not be locked. This archive was not loaded. Close CK without saving this trial and preserve native.log."};
            return {Decision::Redirect,states[i].alias.c_str(),{}};
        }return {}; // Already redirected aliases and unrelated archives pass unchanged.
    }
    std::pair<std::size_t,std::size_t> Counts(){std::lock_guard lock(mutex);return {validated,failures};}
};
}
