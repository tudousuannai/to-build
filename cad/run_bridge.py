"""Launch the checkout's offline CAD bridge from an external CAD process."""

import os
import runpy
import sys
from pathlib import Path


if __name__ == "__main__":
    repository = Path(__file__).resolve().parents[1]
    if len(sys.argv) == 2 and not sys.argv[1].startswith("-"):
        sys.argv[1] = str(Path(sys.argv[1]).resolve())
    os.chdir(repository)
    sys.path.insert(0, str(repository))
    runpy.run_module("survey_solver.cad_bridge", run_name="__main__", alter_sys=True)
