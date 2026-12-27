"""Launch the checkout's offline CAD bridge from an external CAD process."""

import os
import runpy
import sys
from pathlib import Path

from review_report import publish_review


if __name__ == "__main__":
    repository = Path(__file__).resolve().parents[1]
    fresh_job = None
    if len(sys.argv) >= 2 and not sys.argv[1].startswith("-"):
        job = Path(sys.argv[1]).resolve()
        sys.argv[1] = str(job)
        if not (job / "response.json").exists():
            fresh_job = job
    os.chdir(repository)
    sys.path.insert(0, str(repository))
    try:
        runpy.run_module("survey_solver.cad_bridge", run_name="__main__", alter_sys=True)
    except SystemExit:
        if fresh_job is not None and (fresh_job / "response.json").is_file():
            try:
                publish_review(fresh_job)
            except (OSError, ValueError, KeyError) as error:
                print(f"CAD review summary unavailable: {error}", file=sys.stderr)
        raise
