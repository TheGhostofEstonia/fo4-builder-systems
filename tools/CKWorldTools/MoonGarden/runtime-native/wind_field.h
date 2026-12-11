#pragma once
#include <algorithm>
#include <cmath>

namespace gardenWind {
// Authored gust-petal paths travel along this same east-northeast unit vector.
constexpr float east=0.8411785f,north=0.5407576f;
struct Sample {
    int event;
    float gust;
    float strength;
    float burstSeconds;
};
inline float ease(float x){
    x=std::clamp(x,0.f,1.f);
    return x*x*(3.f-2.f*x);
}
inline Sample at(float seconds){
    // Vary the calm intervals, while keeping a predictable testable first arrival.
    constexpr float spacing[]{35.f,42.f,31.f,38.f};
    constexpr float total=146.f;
    int event=0;
    float age=seconds-7.f;
    if(age>=0){
        const int group=int(age/total);
        age-=float(group)*total;event=group*4+1;
        for(const auto gap:spacing){if(age<gap)break;age-=gap;++event;}
    }
    const float gust=ease(age/4.f)*(1.f-ease((age-4.f)/5.5f));
    const float breeze=.24f+.125f*std::sin(seconds*.83f-.3f)+.065f*std::sin(seconds*1.41f+.8f);
    const float peak=.96f+.035f*std::sin(seconds*1.12f);
    const float burst=(age>=1.2f && age<23.2f)?age-1.2f:-1.f;
    return {event,gust,breeze+(peak-breeze)*gust,burst};
}
}
