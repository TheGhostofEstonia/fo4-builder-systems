"""The dialog guard answers No to a real Yes/No message box of a watched process only."""
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dialog_guard import NoAnswerer

BOX = ("import ctypes,sys;"
       "sys.exit(ctypes.windll.user32.MessageBoxW(None,'Load optional DLL?','CKWT guard test',0x4|0x30))")


@unittest.skipUnless(sys.platform == 'win32', 'Windows message boxes')
class DialogGuardTests(unittest.TestCase):
    def box(self):
        process = subprocess.Popen([sys.executable, '-c', BOX])
        def cleanup():
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)
        self.addCleanup(cleanup)
        return process

    def test_answers_no_for_watched_process(self):
        process = self.box()
        guard = NoAnswerer(lambda: [process.pid], interval=.05, report=None)
        guard.start()
        try:
            self.assertEqual(process.wait(timeout=10), 7)  # IDNO
        finally:
            guard.stop()
        self.assertEqual([(d['title'], d['text'], d['answered']) for d in guard.dialogs],
                         [('CKWT guard test', 'Load optional DLL?', 'No')])

    def test_ignores_unwatched_process(self):
        process = self.box()
        guard = NoAnswerer(lambda: [process.pid + 1_000_000], interval=.05, report=None)
        guard.start()
        try:
            time.sleep(1)
            self.assertIsNone(process.poll())
            self.assertEqual(guard.dialogs, [])
        finally:
            guard.stop()


if __name__ == '__main__':
    unittest.main()
