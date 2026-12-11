#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "light_runtime.h"
#include <cassert>
#include <cstdio>

using namespace CKWTLighting;
struct Model {std::uint32_t id=42;int value=7;};
struct Engine final:LightEngineAPI {
    Model form;void* resolved=&form;int clones=0,copies=0,refreshes=0;bool permit=true;
    bool valid(void* p)const override{return p!=nullptr;}
    std::uint32_t id(void* p)const override{return static_cast<Model*>(p)->id;}
    void* lookup(std::uint32_t value)const override{return value==42?resolved:nullptr;}
    void* original(HWND)const override{return resolved;}
    void* clone(void* p)override{++clones;return new Model(*static_cast<Model*>(p));}
    void destroy(void* p)override{--clones;delete static_cast<Model*>(p);}
    bool equal(void* a,void* b)const override{return static_cast<Model*>(a)->value==static_cast<Model*>(b)->value;}
    bool writable(void*)override{return permit;}
    void copy(void* a,void* b)override{++copies;static_cast<Model*>(a)->value=static_cast<Model*>(b)->value;}
    void refresh(void*)override{++refreshes;}
};
int main(){
    Engine engine;LightHistory history(engine);
    void* before=history.Begin(&engine.form);engine.form.value=9;
    assert(history.Finish(&engine.form,before));assert(engine.clones==2&&history.UndoCount()==1);
    assert(history.Move(false)==Status::Ok&&engine.form.value==7&&history.RedoCount()==1);
    assert(history.Move(true)==Status::Ok&&engine.form.value==9);
    engine.form.value=10;assert(history.Move(false)==Status::StaleValue&&engine.form.value==10);
    engine.form.value=9;engine.permit=false;assert(history.Move(false)==Status::NativeRejected&&engine.form.value==9);
    engine.permit=true;Model replacement{42,9};engine.resolved=&replacement;
    assert(history.Move(false)==Status::StaleValue&&replacement.value==9);engine.resolved=&engine.form;
    assert(history.Move(false)==Status::Ok);
    before=history.Begin(&engine.form);engine.form.value=11;assert(history.Finish(&engine.form,before));
    assert(history.RedoCount()==0&&engine.clones==2); // new commits release the old redo clones
    history.Clear();assert(engine.clones==0);
    before=history.Begin(&engine.form);assert(!history.Finish(&engine.form,before));assert(engine.clones==0);
    for(int i=0;i<40;++i){before=history.Begin(&engine.form);++engine.form.value;assert(history.Finish(&engine.form,before));}
    assert(history.UndoCount()==32&&engine.clones==64);history.Clear();assert(engine.clones==0);
    CurrentCKLightEngine native;assert(!native.Initialize()); // wrong executable: never call CK addresses
    puts("PASS: custom lighting history undo/redo, native-adapter ordering, stale/lifetime/checkout guards, bounded clone ownership.");
    puts("NOT TESTED: CK native clone allocator/destructor, dirty-state updates or render refresh.");
}
