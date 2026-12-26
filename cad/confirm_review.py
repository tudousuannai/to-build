"""Bind explicit review confirmation to the unchanged job input and candidate."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from survey_solver.__main__ import _finite_float, _unique_object
from survey_solver.project_state import confirm, new_state, save, solve_current


def confirm_job(job: Path) -> None:
    source = (job / "project.json").read_bytes()
    response = json.loads((job / "response.json").read_text(encoding="utf-8"))
    if response.get("project_sha256") != sha256(source).hexdigest():
        raise ValueError("Job input changed or lacks a recorded fingerprint. Run a new solve")
    recorded = dict(response["candidate"])
    preview = recorded.pop("dxf", {})
    if (preview.get("validation") != "passed" or response.get("preview") != "preview.dxf"
            or not (job / "preview.dxf").is_file()):
        raise ValueError("Confirmation requires a validated preview")
    if response.get("preview_sha256") != sha256((job / "preview.dxf").read_bytes()).hexdigest():
        raise ValueError("The reviewed preview has changed. Run a new solve")
    project = json.loads(source.decode("utf-8-sig"), parse_float=_finite_float,
                         parse_constant=_finite_float, object_pairs_hook=_unique_object)
    state = solve_current(new_state(project))
    identifier = state["current_candidate"]
    if recorded != state["candidates"][identifier]["result"]:
        raise ValueError("Saved candidate does not match the current input")
    save(job / "confirmed-state.json", confirm(state, identifier))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    args = parser.parse_args()
    try:
        confirm_job(args.job)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
