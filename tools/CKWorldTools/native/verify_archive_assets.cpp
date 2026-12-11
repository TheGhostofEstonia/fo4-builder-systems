// Read-only offline validation. Does not load the bridge or touch any CK process.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "archive_guard.h"
#include <cstdio>
int wmain(int argc,wchar_t** argv){
    if(argc!=3||wcscmp(argv[1],L"--verify-dlc")){fputws(L"usage: verify_archive_assets --verify-dlc <game folder>\n",stderr);return 2;}
    CKWTArchives::Store store;if(!store.Initialize(argv[2])){fputws(L"Directory identity/lease validation failed.\n",stderr);return 1;}
    for(const auto& entry:CKWTArchives::Manifest){
        if(wcsncmp(entry.name,L"DLC",3))continue;
        std::string name;for(const auto* p=entry.name;*p;++p)name+=static_cast<char>(*p);
        const auto result=store.Resolve(name.c_str());
        if(result.decision!=CKWTArchives::Decision::Redirect){fwprintf(stderr,L"REFUSED: %ls\n",entry.name);return 1;}
        wprintf(L"VERIFIED: %ls -> %hs\n",entry.name,result.target);
    }
    const auto counts=store.Counts();wprintf(L"Validated %zu DLC archive triples; refused %zu. No CK launch/hook or filesystem mutation.\n",counts.first,counts.second);
    return counts.first==6&&counts.second==0?0:1;
}
