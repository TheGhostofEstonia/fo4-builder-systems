"""Compose decoded local HKX transforms for independent joint-position checks."""

def multiply(a, b):
    x,y,z,w=a;u,v,t,s=b
    return (w*u+x*s+y*t-z*v, w*v-x*t+y*s+z*u, w*t+x*v-y*u+z*s, w*s-x*u-y*v-z*t)


def rotate(q, vector):
    norm=sum(v*v for v in q)
    if norm < 1e-16:
        raise ValueError("Invalid quaternion")
    inverse=(-q[0]/norm,-q[1]/norm,-q[2]/norm,q[3]/norm)
    return multiply(multiply(q,(*vector,0)),inverse)[:3]


def world_positions(animation, parents, frame):
    positions, rotations, scales=[],[],[]
    for i, track in enumerate(animation.tracks):
        t,q,s=track.translations[frame],track.rotations[frame],track.scales[frame]
        parent=parents[i]
        if parent<0:
            positions.append(list(t));rotations.append(q);scales.append(s)
        else:
            offset=rotate(rotations[parent],[a*b for a,b in zip(t,scales[parent])])
            positions.append([a+b for a,b in zip(positions[parent],offset)])
            rotations.append(multiply(rotations[parent],q))
            scales.append([a*b for a,b in zip(scales[parent],s)])
    return positions
