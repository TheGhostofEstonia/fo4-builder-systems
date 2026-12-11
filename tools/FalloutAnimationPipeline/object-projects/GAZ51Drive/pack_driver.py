"""Compile the authored entry action for the Fallout 4 third-person behavior graph."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from pipeline import convert

if __name__ == '__main__':
    convert(HERE/'animation-build/GAZ51Entry.fbx',
            HERE/'Data/Meshes/Actors/Character/Animations/GAZ51Drive/GAZ51Entry.hkx',
            overwrite=True, motion='in_place', timing='exact')
