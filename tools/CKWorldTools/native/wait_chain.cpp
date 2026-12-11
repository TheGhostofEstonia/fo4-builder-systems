#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wct.h>
#include <cstdio>
#include <cstdlib>
int wmain(int argc,wchar_t** argv) {
    if(argc!=2)return 2;DWORD thread=wcstoul(argv[1],nullptr,10);
    auto session=OpenThreadWaitChainSession(0,nullptr);if(!session){printf("Open session error %lu\n",GetLastError());return 1;}
    WAITCHAIN_NODE_INFO nodes[WCT_MAX_NODE_COUNT]{};DWORD count=WCT_MAX_NODE_COUNT;BOOL cycle{};
    if(!GetThreadWaitChain(session,0,WCTP_GETINFO_ALL_FLAGS,thread,&count,nodes,&cycle)){printf("Wait chain error %lu\n",GetLastError());CloseThreadWaitChainSession(session);return 1;}
    printf("cycle=%d nodes=%lu\n",cycle,count);
    for(DWORD i=0;i<count;++i){auto& n=nodes[i];printf("type=%u status=%u ",n.ObjectType,n.ObjectStatus);
        if(n.ObjectType==WctThreadType)printf("pid=%lu tid=%lu wait_ms=%lu switches=%lu\n",n.ThreadObject.ProcessId,n.ThreadObject.ThreadId,n.ThreadObject.WaitTime,n.ThreadObject.ContextSwitches);
        else wprintf(L"object=%ls\n",n.LockObject.ObjectName);
    }
    CloseThreadWaitChainSession(session);return 0;
}
