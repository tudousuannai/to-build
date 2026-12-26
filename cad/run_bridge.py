"""Launch the checkout's offline CAD bridge from an external CAD process."""

import runpy
import sys
from pathlib import Path


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    runpy.run_module("survey_solver.cad_bridge", run_name="__main__", alter_sys=True)
