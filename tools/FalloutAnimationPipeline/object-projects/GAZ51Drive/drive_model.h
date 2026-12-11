#pragma once
// GAZ-51 drive dynamics: motor speed, steering and yaw from driver input and the
// chassis attitude. Pure functions without game types, so vehicle.cpp and
// test_drive_model.cpp share one implementation.
//
// Havok owns contacts and free fall, but the controller sets the chassis velocity
// directly while the wheels have traction. Gravity along a slope and tyre grip in
// a turn therefore have to enter here, or the truck would climb any slope at full
// speed and turn at full lock at any speed.
#include <algorithm>
#include <cmath>

namespace drive_model {

constexpr float gravity = 9.81f;

struct Tuning {
    float topSpeed = 70.f / 3.6f;   // governor, m/s
    float reverseSpeed = 3.f;       // m/s
    float drive = 2.8f;             // level-ground acceleration under throttle, m/s^2
    float brake = 11.f;             // service brake, m/s^2
    float coast = 1.2f;             // engine drag and rolling resistance off throttle, m/s^2
    float steerLock = .49f;         // road-wheel angle, rad
    float steerRate = 1.6f;         // rad/s
    float wheelbase = 3.3f;         // m
    float lateralGrip = 6.5f;       // lateral acceleration before the tyres slide, m/s^2
};

struct Controls {
    int throttle{};  // +1 forward, -1 reverse
    int turn{};      // +1 left, -1 right
    bool brake{};
};

struct Motion {
    float speed{};   // along the heading, m/s
    float steer{};   // rad
};

struct Yaw {
    float rate{};    // rad/s
    bool sliding{};  // the kinematic rate exceeded tyre grip
};

inline float approach(float x, float target, float step) {
    return x + std::clamp(target - x, -step, step);
}

// grade: sine of the nose-up chassis pitch along the heading. Gravity acts first;
// the motor, brake or engine drag then pull toward the commanded speed within
// their capacity. On level ground this matches the original controller exactly.
// A slope steeper than a capacity overcomes it: a laden climb stalls and rolls
// back, the coasting truck holds on a gentle slope and rolls on a steep one, and
// the brake holds on anything the tyres can stand on.
inline void longitudinal(Motion& m, const Controls& c, float grade, float dt, const Tuning& t = {}) {
    const float target = c.brake ? 0.f : c.throttle > 0 ? t.topSpeed : c.throttle < 0 ? -t.reverseSpeed : 0.f;
    const float capacity = c.brake ? t.brake : c.throttle ? t.drive : t.coast;
    const float rolled = m.speed - gravity * std::clamp(grade, -1.f, 1.f) * dt;
    m.speed = std::clamp(approach(rolled, target, capacity * dt), -t.topSpeed, t.topSpeed);
}

inline void steering(Motion& m, const Controls& c, float dt, const Tuning& t = {}) {
    m.steer = approach(m.steer, float(c.turn) * t.steerLock, dt * t.steerRate);
}

// Bicycle-model yaw rate, limited so that speed * yaw rate (the lateral
// acceleration) cannot exceed tyre grip. At speed full lock understeers.
inline Yaw yaw(float speed, float steer, const Tuning& t = {}) {
    const float kinematic = speed * std::tan(steer) / t.wheelbase;
    const float limit = t.lateralGrip / std::max(std::abs(speed), .1f);
    return {std::clamp(kinematic, -limit, limit), std::abs(kinematic) > limit};
}

}  // namespace drive_model
