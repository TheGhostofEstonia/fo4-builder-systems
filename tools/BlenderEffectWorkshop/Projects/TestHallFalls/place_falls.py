"""Place the spillway, spray impact and receiving pool in the southeast bay."""
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent))
from install_fixture import install

placements = [
    ('UPTTestSpillwayRef', 0, (1400,-1200,259), .5),
    ('UPTTestSpillwayFoamRef', 0x1b8d78, (1400,-1237,3), .16),
    ('UPTTestSpillwayWallRef', 0x87238, (1400,-1059,242), 1),
    ('UPTTestSpillwayPoolRef', 0x22d25f, (1404,-1251,2), .075),
]
vanilla = {
    0x1b8d78: 'FXWaterfallSplashOval',
    0x87238: 'BldgShellConcreteBasementWall01',
    0x22d25f: 'UNIQUE_WaterParsonsStatePuddle',
}

if __name__ == '__main__':
    install(here, 'UPTFX_TestHallFalls.esp', 'Test hall waterfall', placements, vanilla)
