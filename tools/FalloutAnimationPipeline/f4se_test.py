"""Launch F4SE with the shared creation-identity/descendant lifetime tracker."""
import os,subprocess
from pathlib import Path
from owned_process import Process as OwnedProcess
from dialog_guard import NoAnswerer

class Process(OwnedProcess):
    launch_method='f4se_loader.exe; game tracked by proven process ancestry'
    def __init__(self,args,**kwargs):
        import test_session
        if os.name!='nt':raise OSError('F4SE tests require Windows')
        game=Path(kwargs['cwd']).resolve();loader=game/'f4se_loader.exe'
        if test_session.running_games():raise RuntimeError('Close Fallout 4 before the F4SE test')
        if not loader.is_file():raise ValueError('F4SE loader is missing')
        process=subprocess.Popen([str(loader)],**kwargs)
        self.loader=process;self.game=game
        super().__init__(process,game/'Fallout4.exe')
        # Startup prompts (e.g. a plugin DLL asking Yes/No) would take keyboard focus
        # from the scripted input. Answer No for the proven launch tree only.
        # Live processes only: an exited PID can be reused by an unrelated program.
        self.dialog_guard=NoAnswerer(lambda:[pid for pid,p in list(self.known.items()) if p.poll() is None])
        self.dialog_guard.start()
    def lifecycle_info(self):
        return dict(super().lifecycle_info(),answered_dialogs=list(self.dialog_guard.dialogs))
    def close(self):
        self.dialog_guard.stop();super().close()
