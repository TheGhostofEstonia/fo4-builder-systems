"""Project-scoped Codex tools for the native Fallout 4 Creation Kit editor."""
import tempfile
from pathlib import Path
from uuid import uuid4

from quest_assistant import BOOLEAN, MCPServer, STRING, _tool


INSTRUCTIONS = (
    "Use these tools for the Fallout 4 Creation Kit. Start with ck_editor_status. "
    "Use exact EditorIDs to frame a placed reference, then inspect the captured image. "
    "These operations use CK's native panes and do not start the general desktop accessibility helper."
)
TOOLS = [
    _tool("ck_editor_status", "Identify the running editor, loaded plugin, and editor panes.", {}, [], True),
    _tool("ck_frame_reference", "Frame an existing placed reference in the active plugin and interior cell.",
          {"plugin": STRING, "cell": STRING, "reference": STRING}, ["plugin", "cell", "reference"]),
    _tool("ck_capture_view", "Save a CK Render Window PNG. Supply the expected cell when known. "
          "For a dark cell, inspection_light temporarily enables Bright Light and disables Fog, then restores both.",
          {"cell": STRING, "inspection_light": BOOLEAN}, []),
]
TOOLS[1]["annotations"]["destructiveHint"] = False
TOOLS[2]["annotations"]["destructiveHint"] = False


class EditorService:
    def call(self, name, args):
        import editor_view
        if name == "ck_editor_status":
            return editor_view.status()
        if name == "ck_frame_reference":
            return editor_view.frame(args["plugin"], args["cell"], args["reference"])
        if name == "ck_capture_view":
            directory = Path(tempfile.gettempdir()) / "CKWorldTools" / "editor-captures"
            directory.mkdir(parents=True, exist_ok=True)
            return editor_view.capture(directory / (uuid4().hex + ".png"), cell=args.get("cell"),
                                       inspection_light=args.get("inspection_light", False))
        raise ValueError(f"Unknown editor tool {name}")


if __name__ == "__main__":
    MCPServer(EditorService(), tools=TOOLS, name="ck-editor", instructions=INSTRUCTIONS).serve()
