---
name: blender-mcp-socket
description: Driving the running Blender directly through the Blender Lab MCP add-on socket when no Blender MCP tools are exposed in the session
metadata:
  node_type: memory
  type: reference
  originSessionId: 1101af06-95fc-45a5-bea3-42f5ff1a4ffb
  modified: 2026-11-30T19:37:27.900Z
---

The Blender Lab "mcp" extension (`%APPDATA%/Blender Foundation/Blender/5.2/extensions/lab_blender_org/mcp`) listens on `localhost:9876` inside the user's live Blender. Sessions here may get its server instructions without any Blender tools, and ToolSearch finds nothing. In that case talk to the socket directly:

- Send `{"type":"execute","code":<python>,"strict_json":<bool>}` followed by a `\0` byte. The reply is JSON plus `\0`: `{"status":"ok","result":{...}}` or `{"status":"error","message":traceback}`. The code must set a `result` dict.
- A tiny client (`bl.py`: read a .py file, send it, print the reply) run with `C:\Python314\python.exe -I` works well. Keep the scripts in the scratchpad.
- A weak sandbox blocks `sys.exit`, `wm.quit_blender` and `wm.read_factory_settings`. Render inspection views from a throwaway scene (link the collection, Workbench, temp camera, then remove it all) so the user's scene settings stay untouched.

Related: [[er2-train-generator]], [[fo4-tools-environment]]
