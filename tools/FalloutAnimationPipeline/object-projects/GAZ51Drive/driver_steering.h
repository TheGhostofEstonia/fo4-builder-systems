#pragma once
#include "driver_poses.h"
#include <vector>

// The animation graph still owns the chair and legs. Sample just the driver bones
// in truck space so looking around does not turn the driver's hands off the rim.
struct SteeringRig {
    struct Joint {
        RE::NiPointer<RE::NiAVObject> node;
        int sample;
    };
    struct Pivot {
        RE::NiPointer<RE::NiAVObject> node;
        RE::NiPoint3 position;
    };
    Pivot adjusted[2]{};
    RE::NiPointer<RE::NiAVObject> root;
    std::vector<Joint> joints;
    std::vector<RE::NiPointer<RE::NiAVObject>> branches;

    void bind(RE::NiAVObject* skeleton) {
        for(auto& pivot:adjusted){
            if(pivot.node)pivot.node->local.translate=pivot.position;
            pivot={};
        }
        root = skeleton;
        joints.clear();
        branches.clear();
        if (!skeleton) return;
        // Include skeleton-specific offset nodes between animated bones.
        for (int i=0; i<static_cast<int>(std::size(driver_pose::bones)); ++i) {
            auto* bone=skeleton->GetObjectByName(RE::BSFixedString(driver_pose::bones[i]));
            if (!bone || !bone->parent) continue;
            bool inherited=false;
            for(auto* ancestor=bone->parent;ancestor;ancestor=ancestor->parent)
                if(std::any_of(branches.begin(),branches.end(),[ancestor](const auto& b){return b.get()==ancestor;})){inherited=true;break;}
            if(!inherited)branches.emplace_back(bone);
            std::vector<RE::NiAVObject*> path;
            for (auto* p=bone; p && p!=skeleton; p=p->parent) {
                auto known=std::find_if(joints.begin(),joints.end(),[p](const Joint& j){return j.node.get()==p;});
                if (known!=joints.end()) {
                    if (p==bone) known->sample=i;
                    break;
                }
                path.push_back(p);
            }
            for (auto it=path.rbegin(); it!=path.rend(); ++it)
                joints.push_back({*it,*it==bone?i:-1});
        }
    }

    void apply(RE::NiAVObject* skeleton,const RE::NiMatrix3& truckRotation,const RE::NiPoint3& origin,float fraction,bool cameraRig) {
        if (root.get()!=skeleton) bind(skeleton);
        constexpr auto last=std::size(driver_pose::samples)-1;
        const float t=(std::clamp(fraction,-1.f,1.f)+1.f)*.5f*last;
        const auto lo=static_cast<unsigned>(t), hi=std::min<unsigned>(lo+1,last);
        const float blend=t-lo;
        // Human profile faces +Y, whereas the GAZ faces its local -Y.
        const RE::NiMatrix3 actorToWorld=truckRotation*RE::NiMatrix3{{-1,0,0,0},{0,-1,0,0},{0,0,1,0}};
        RE::NiUpdateData update{};
        for (const auto& [bone,index]:joints) {
            if(!bone->parent){bind(nullptr);return;}
            if (index>=0) {
                // The first-person arms have a camera-relative origin. Place their shoulder
                // pivots in the cab before applying the same authored rotations as third person.
                const std::string_view name=driver_pose::bones[index];
                if(cameraRig && (name=="LArm_UpperArm" || name=="RArm_UpperArm")){
                    const int side=name.front()=='L'?0:1;
                    if(!adjusted[side].node)adjusted[side]={bone,bone->local.translate};
                    const auto& p=driver_pose::shoulders[side];
                    const auto& parent=bone->parent->world;
                    const auto target=origin+truckRotation*RE::NiPoint3{p[0]*69.99125f,p[1]*69.99125f,p[2]*69.99125f};
                    if(parent.scale>.001f)bone->local.translate=(parent.rotate*(target-parent.translate))*(1.f/parent.scale);
                }
                const auto& a=driver_pose::samples[lo][index];
                const auto& b=driver_pose::samples[hi][index];
                const float sign=a[0]*b[0]+a[1]*b[1]+a[2]*b[2]+a[3]*b[3]<0?-1.f:1.f;
                float q[4],norm=0;
                for(int k=0;k<4;++k){q[k]=a[k]*(1-blend)+b[k]*sign*blend;norm+=q[k]*q[k];}
                const float w=q[0],x=q[1],y=q[2],z=q[3],s=2.f/norm;
                RE::NiMatrix3 pose{
                    {1-s*(y*y+z*z),s*(x*y-z*w),s*(x*z+y*w),0},
                    {s*(x*y+z*w),1-s*(x*x+z*z),s*(y*z-x*w),0},
                    {s*(x*z-y*w),s*(y*z+x*w),1-s*(x*x+y*y),0}};
                bone->local.rotate=(bone->parent->world.rotate*actorToWorld*pose).Transpose();
            }
            bone->UpdateWorldData(&update);
        }
        // Refresh attachments and twist helpers outside the authored bone list as well.
        for(const auto& branch:branches)branch->Update(update);
    }
};
