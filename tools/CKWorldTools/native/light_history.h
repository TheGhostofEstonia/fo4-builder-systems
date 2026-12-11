// Separate CK World Tools lighting history, never advertised as CK's built-in undo.
#pragma once
#include "lighting_bridge.h"
#include <memory>
#include <utility>

namespace CKWTLighting {
struct LightEngineAPI {
    virtual ~LightEngineAPI()=default;
    virtual bool valid(void*) const=0;
    virtual std::uint32_t id(void*) const=0;
    virtual void* lookup(std::uint32_t) const=0;
    virtual void* original(HWND) const=0;
    virtual void* clone(void*)=0;
    virtual void destroy(void*)=0;
    virtual bool equal(void*,void*) const=0;
    virtual bool writable(void*)=0;
    virtual void copy(void*,void*)=0;
    virtual void refresh(void*)=0;
};
class LightHistory {
    struct Entry {std::uint32_t id{};void* identity{};void* before{};void* after{};};
    LightEngineAPI& engine;
    std::vector<Entry> undo,redo;
    std::uint64_t commits=0;
    std::uint64_t revision=0;
    void release(Entry& entry){if(entry.before)engine.destroy(entry.before);if(entry.after)engine.destroy(entry.after);entry={};}
    void clear(std::vector<Entry>& entries){for(auto& entry:entries)release(entry);entries.clear();}
public:
    explicit LightHistory(LightEngineAPI& value):engine(value){}
    // Clear is explicitly called on CK's UI thread before data/file commands or
    // editor shutdown. No native engine call is made by a static C++ destructor.
    void Clear(){if(!undo.empty()||!redo.empty())++revision;clear(undo);clear(redo);}
    std::size_t UndoCount() const{return undo.size();}
    std::size_t RedoCount() const{return redo.size();}
    std::uint64_t Commits() const{return commits;}
    std::uint64_t Revision() const{return revision;}
    std::uint32_t NextId(bool forward) const{const auto& entries=forward?redo:undo;return entries.empty()?0:entries.back().id;}
    void* Begin(void* form){return engine.valid(form)&&engine.lookup(engine.id(form))==form?engine.clone(form):nullptr;}
    bool Finish(void* form,void* before){
        if(!before)return false;
        if(!engine.valid(form)||engine.lookup(engine.id(form))!=form||engine.equal(form,before)){engine.destroy(before);return false;}
        void* after=engine.clone(form);if(!after){engine.destroy(before);return false;}
        clear(redo);undo.push_back({engine.id(form),form,before,after});
        if(undo.size()>32){release(undo.front());undo.erase(undo.begin());}++commits;++revision;return true;
    }
    Status Move(bool forward){
        auto& source=forward?redo:undo;auto& target=forward?undo:redo;
        if(source.empty())return Status::NoUndo;
        auto& entry=source.back();void* form=engine.lookup(entry.id);
        // Fresh lookup plus pointer identity prevents dereferencing a stale form.
        if(form!=entry.identity||!engine.valid(form))return Status::StaleValue;
        void* expected=forward?entry.before:entry.after;void* desired=forward?entry.after:entry.before;
        if(!engine.equal(form,expected))return Status::StaleValue;
        if(!engine.writable(form))return Status::NativeRejected;
        engine.copy(form,desired);engine.refresh(form);
        if(!engine.equal(form,desired)){
            engine.copy(form,expected);engine.refresh(form);
            return engine.equal(form,expected)?Status::NativeRejected:Status::RollbackFailed;
        }
        target.push_back(entry);source.pop_back();++revision;return Status::Ok;
    }
};
}
