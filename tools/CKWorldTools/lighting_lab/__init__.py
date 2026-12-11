"""Lighting authoring diagnostics and an isolated Fallout 4 capture fixture."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT.parent
GAME = TOOLS.parents[1]
PIPELINE = TOOLS.parent / 'FalloutAnimationPipeline'
sys.path.insert(0, str(PIPELINE))

