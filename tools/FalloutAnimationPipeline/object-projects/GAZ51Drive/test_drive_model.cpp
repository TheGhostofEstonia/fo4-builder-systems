// Offline checks for drive_model.h. Built and run by build.cmd before the plugin.
#include "drive_model.h"
#include <cstdio>
#include <cstdlib>
#include <random>

using namespace drive_model;
static int failures = 0, checks = 0;
#define CHECK(condition) do { ++checks; if (!(condition)) { ++failures; std::printf("FAILED line %d: %s\n", __LINE__, #condition); } } while (0)

constexpr float dt = 1.f / 60.f;
constexpr Tuning tuning{};

struct Run { float seconds{}; float metres{}; };
// Hold the controls until the speed reaches `until` (or the time runs out).
static Run hold(Motion& m, Controls c, float grade, float seconds, float until = 1e9f) {
    Run r;
    while (r.seconds < seconds && m.speed < until) {
        longitudinal(m, c, grade, dt);
        r.metres += m.speed * dt;
        r.seconds += dt;
    }
    return r;
}

int main() {
    // Level ground reproduces the original controller step for step, for any input.
    {
        std::mt19937 random(51);
        Motion m;
        float legacy = 0;
        bool same = true;
        for (int i = 0; i < 20000; ++i) {
            Controls c{int(random() % 3) - 1, 0, random() % 7 == 0};
            const float step = std::uniform_real_distribution<float>(.005f, .06f)(random);
            const float target = c.brake ? 0.f : c.throttle > 0 ? 70.f / 3.6f : c.throttle < 0 ? -3.f : 0.f;
            legacy = approach(legacy, target, step * (c.brake ? 11.f : c.throttle ? 2.8f : 1.2f));
            longitudinal(m, c, 0.f, step);
            same = same && m.speed == legacy;
        }
        CHECK(same);
    }
    // Level acceleration still reaches the governor inside the road test's 72 m window.
    {
        Motion m;
        const Run r = hold(m, {1}, 0.f, 30.f, tuning.topSpeed);
        CHECK(std::abs(r.seconds - tuning.topSpeed / tuning.drive) < 2 * dt);
        CHECK(r.metres > 60.f && r.metres < 72.f);
        hold(m, {1}, 0.f, 5.f);
        CHECK(m.speed == tuning.topSpeed);
    }
    // A 10 % grade slows the climb but the truck still reaches its governed speed.
    {
        const float grade = .0995f;
        Motion m;
        const Run r = hold(m, {1}, grade, 60.f, tuning.topSpeed);
        const float expected = tuning.topSpeed / (tuning.drive - gravity * grade);
        CHECK(std::abs(r.seconds - expected) < .1f);
        CHECK(r.seconds > 1.5f * tuning.topSpeed / tuning.drive);
    }
    // A slope steeper than the motor's capacity stalls the climb and rolls it back.
    {
        const float grade = .33f;  // about 19 degrees
        Motion m{10.f};
        // Net deceleration is g*grade - drive = 0.44 m/s^2: stalled after about 23 s.
        hold(m, {1}, grade, 20.f);
        CHECK(m.speed > 0.f && m.speed < 2.f);
        hold(m, {1}, grade, 10.f);
        CHECK(m.speed < -1.f);
    }
    // The brake holds the truck at rest on that slope.
    {
        Motion m{};
        hold(m, {0, 0, true}, .33f, 5.f);
        CHECK(m.speed == 0.f);
        Motion rolling{-4.f};
        hold(rolling, {0, 0, true}, .33f, 2.f);
        CHECK(rolling.speed == 0.f);
    }
    // Off throttle, engine drag holds on a gentle slope; a steep one rolls the truck away.
    {
        Motion gentle{};
        hold(gentle, {}, .1f, 5.f);
        CHECK(gentle.speed == 0.f);
        Motion steep{};
        hold(steep, {}, .2f, 3.f);
        CHECK(steep.speed < -1.5f);
        hold(steep, {}, .2f, 120.f);
        CHECK(steep.speed == -tuning.topSpeed);
    }
    // Downhill under throttle the governor never lets the truck exceed its top speed.
    {
        Motion m{};
        float fastest = 0;
        for (int i = 0; i < 1200; ++i) { longitudinal(m, {1}, -.1f, dt); fastest = std::max(fastest, m.speed); }
        CHECK(fastest == tuning.topSpeed);
    }
    // Reverse is limited to walking pace on level ground.
    {
        Motion m{};
        hold(m, {-1}, 0.f, 5.f);
        CHECK(m.speed == -tuning.reverseSpeed);
    }
    // Steering reaches full lock at the configured rate and returns to centre.
    {
        Motion m{};
        float t = 0;
        while (m.steer < tuning.steerLock && t < 2.f) { steering(m, {0, 1}, dt); t += dt; }
        CHECK(std::abs(t - tuning.steerLock / tuning.steerRate) < 2 * dt);
        for (int i = 0; i < 60; ++i) steering(m, {}, dt);
        CHECK(m.steer == 0.f);
    }
    // Yaw: kinematic at walking pace, grip-limited at speed, zero at rest.
    {
        const Yaw slow = yaw(5.f, tuning.steerLock);
        CHECK(!slow.sliding && std::abs(slow.rate - 5.f * std::tan(tuning.steerLock) / tuning.wheelbase) < 1e-6f);
        const Yaw fast = yaw(tuning.topSpeed, tuning.steerLock);
        CHECK(fast.sliding && std::abs(fast.rate * tuning.topSpeed - tuning.lateralGrip) < 1e-4f);
        const Yaw right = yaw(tuning.topSpeed, -tuning.steerLock);
        CHECK(right.sliding && right.rate == -fast.rate);
        const Yaw reverse = yaw(-tuning.reverseSpeed, tuning.steerLock);
        CHECK(!reverse.sliding && reverse.rate < 0.f);
        CHECK(yaw(0.f, tuning.steerLock).rate == 0.f);
        // The drive test's turn (about 5.6 m/s after two seconds of throttle) stays kinematic.
        CHECK(!yaw(5.6f, tuning.steerLock).sliding);
    }
    std::printf("drive_model: %d/%d checks passed\n", checks - failures, checks);
    return failures ? EXIT_FAILURE : EXIT_SUCCESS;
}
