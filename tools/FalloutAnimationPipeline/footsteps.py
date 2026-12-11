"""Detect foot contacts in a decoded FO4 clip and turn them into footstep annotations.

A contact starts when a foot bone drops into the lowest band of its height range
after having been lifted clear of it. Heights are model-space Z (FO4 is Z-up) from
forward kinematics over the skeleton profile's reference pose plus the clip's tracks.
Extracted root motion is not applied, so a treadmill walk and a travelling walk give
the same heights.

Vanilla naming: humans use FootLeft/FootRight with SyncLeft/SyncRight on the same
frame; dogs use FootFront/FootBack. Defaults below follow that; pass your own map
for other creatures.
"""
from __future__ import annotations

# Foot bone -> (events written at each contact, contact band), per skeleton profile.
# The band is the fraction of the bone's vertical range above its minimum that counts
# as planted. Vanilla human FootLeft/FootRight fire when the toe settles (foot flat),
# so humans use the toe with a tight band; vanilla dog events match ankle contact.
HUMAN = {"LLeg_Toe1": (["FootLeft", "SyncLeft"], 0.03), "RLeg_Toe1": (["FootRight", "SyncRight"], 0.03)}
DEFAULT_FEET = {
    "human_third": HUMAN,
    "power_armor": HUMAN,
    "dogmeat": {"Dogmeat_Front_LLegAnkle": (["FootFront"], 0.2), "Dogmeat_Front_RLegAnkle": (["FootFront"], 0.2),
                "Dogmeat_Rear_LLegAnkle": (["FootBack"], 0.2), "Dogmeat_Rear_RLegAnkle": (["FootBack"], 0.2)},
}
LIFT_BAND = 0.5      # a new contact needs the bone above min + 50% of its range first
LOW_PERCENTILE = 0.1   # planted height reference (stance is most of a gait cycle)
HIGH_PERCENTILE = 0.95
MIN_RANGE = 2.0      # game units; a foot that never lifts this far makes no steps


# ---------------------------------------------------------------------------
# Quaternion and transform helpers (x, y, z, w order, as PyNifly decodes)
# ---------------------------------------------------------------------------

def quat_multiply(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def quat_rotate(q, v):
    """Rotate vector v by unit quaternion q."""
    x, y, z, w = q
    tx = 2 * (y * v[2] - z * v[1])
    ty = 2 * (z * v[0] - x * v[2])
    tz = 2 * (x * v[1] - y * v[0])
    return (v[0] + w * tx + y * tz - z * ty,
            v[1] + w * ty + z * tx - x * tz,
            v[2] + w * tz + x * ty - y * tx)


def compose(parent, local):
    """World transform of a child: parent (t, q, s) applied to local (t, q, s)."""
    pt, pq, ps = parent
    lt, lq, ls = local
    scaled = (lt[0] * ps[0], lt[1] * ps[1], lt[2] * ps[2])
    moved = quat_rotate(pq, scaled)
    return ((pt[0] + moved[0], pt[1] + moved[1], pt[2] + moved[2]),
            quat_multiply(pq, lq),
            (ps[0] * ls[0], ps[1] * ls[1], ps[2] * ls[2]))


# ---------------------------------------------------------------------------
# Forward kinematics
# ---------------------------------------------------------------------------

def foot_heights(animation, profile, feet):
    """{bone: [model-space Z per frame]} for the requested foot bones."""
    bones, parents = profile["bones"], profile["parents"]
    rest = [(tuple(p["translation"]), tuple(p["rotation"]), tuple(p["scale"])) for p in profile["reference_pose"]]
    track_of = {}
    for track, bone in enumerate(animation.track_to_bone_indices or range(len(animation.tracks))):
        track_of[bone] = track
    missing = [name for name in feet if name not in bones]
    if missing:
        raise ValueError("Foot bones not in the skeleton profile: " + ", ".join(missing))

    # Only the chains from the root to each foot are needed.
    chain = set()
    for name in feet:
        index = bones.index(name)
        while index >= 0:
            chain.add(index)
            index = parents[index]
    order = sorted(chain)  # profiles list parents before children

    heights = {name: [] for name in feet}
    for frame in range(animation.num_frames):
        world = {}
        for index in order:
            track = track_of.get(index)
            if track is None:
                local = rest[index]
            else:
                data = animation.tracks[track]
                local = (tuple(data.translations[frame]), tuple(data.rotations[frame]), tuple(data.scales[frame]))
            parent = parents[index]
            world[index] = local if parent < 0 else compose(world[parent], local)
        for name in feet:
            heights[name].append(world[bones.index(name)][0][2])
    return heights


# ---------------------------------------------------------------------------
# Contact detection
# ---------------------------------------------------------------------------

def contacts(heights, band=0.2, loop=False):
    """Frame indices where the bone lands: drops into the contact band after lifting."""
    samples = heights[:-1] if loop else heights  # a loop's last frame repeats its first
    # Percentiles instead of min/max: blend-in/out poses at clip ends can dip a foot
    # below its planted height and would otherwise shift every threshold.
    ordered = sorted(samples)
    low = ordered[int(LOW_PERCENTILE * (len(ordered) - 1))]
    high = ordered[int(HIGH_PERCENTILE * (len(ordered) - 1))]
    if high - low < MIN_RANGE:
        return []
    contact = low + band * (high - low)
    lifted_level = low + LIFT_BAND * (high - low)
    # In a loop, the state before frame 0 is the state at the end of the cycle.
    lifted = samples[-1] > contact if loop else samples[0] > contact
    result = []
    for frame, height in enumerate(samples):
        if height >= lifted_level:
            lifted = True
        elif height <= contact and lifted:
            result.append(frame)
            lifted = False
    return result


def detect(animation, profile, profile_name=None, feet=None, loop=False):
    """Footstep events [{'time', 'text'}] for a decoded animation and skeleton profile."""
    feet = feet or DEFAULT_FEET.get(profile_name or profile.get("id", ""))
    if not feet:
        raise ValueError(f"No default foot bones for profile {profile_name!r}; pass a feet map")
    heights = foot_heights(animation, profile, list(feet))
    events = []
    for bone, (names, band) in feet.items():
        for frame in contacts(heights[bone], band, loop):
            time = round(frame * animation.frame_duration, 6)
            events.extend(dict(time=time, text=name) for name in names)
    return sorted(events, key=lambda e: (e["time"], e["text"]))
