# Working procedure

- **Before starting any task, read [AI_COLLABORATION.md](AI_COLLABORATION.md)** and follow it: who does what, steps before/during/after the work, model routing, safety on the real setup, templates. The rules in this file override it where they conflict.

# Creation Kit desktop automation rule

- **Do not start or connect the desktop computer-use helper while Creation Kit is open.** Use native CK tools or file/CLI operations instead, including for small UI fixes and verification.
- Screenshot-only desktop automation can still trigger the known CK accessibility slowdown. Do not reconnect the helper merely to inspect recovery.
- Codex may remain open for native tools and file/CLI work. Keeping the desktop helper disconnected restored smooth CK operation in user-confirmed tests.
