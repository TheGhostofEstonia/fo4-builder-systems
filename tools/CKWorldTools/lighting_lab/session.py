"""Guard file publication against a live game or editor."""
import subprocess

from test_session import running_games


def require_closed():
    editor = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq CreationKit.exe', '/NH'],
        capture_output=True, text=True, check=True,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if running_games() or 'creationkit.exe' in editor.stdout.lower():
        raise RuntimeError('Close Fallout 4 and Creation Kit before publishing')
