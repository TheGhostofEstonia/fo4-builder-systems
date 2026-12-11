"""Install the workshop campfire near the test hall arrival marker."""
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent))
from install_fixture import install

install(here, 'UPTFX_TestHall.esp', 'Test hall split-log fire', [
    ('UPTTestSplitLogFireRef', 0, (300,-280,25), 1),
    ('UPTTestSplitLogBedRef', 0x60d53, (300,-280,0), 1),
    ('UPTTestSplitLogLightRef', 0x8adfa, (300,-280,46), 1),
], {0x60d53:'CampFireMed01_Off', 0x8adfa:'defaultLightFire01NSFlicker'})
