"""Bind explicit review confirmation to the unchanged job input and candidate."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from survey_solver.__main__ import _finite_float, _unique_object
from survey_solver.project_state import confirm, new_state, save, solve_current


def _entity_map(project: dict) -> dict:
    if "cad_rectangle_handles" not in project:
        return project.get("cad_topology", {})
    boundaries = project["cad_rectangle_handles"]
    if not isinstance(boundaries, dict) or set(boundaries) != {"inner", "outer"}:
        raise ValueError("Invalid CAD boundary handle groups")
    handles = []
    for group in boundaries.values():
        if not isinstance(group, list) or len(group) not in (1, 4):
            raise ValueError("A CAD rectangle boundary requires one or four handles")
        for handle in group:
            if not isinstance(handle, str) or not re.fullmatch(r"[1-9A-F][0-9A-F]*", handle):
                raise ValueError("Invalid CAD entity handle")
        handles.extend(group)
    if len(handles) != len(set(handles)):
        raise ValueError("Duplicate CAD entity handle")
    return boundaries


def confirm_job(job: Path, *, source_drawing: Path | None = None) -> None:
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
    sketch_ref = str(source_drawing.resolve()) if source_drawing is not None else None
    if sketch_ref != response.get("source_drawing"):
        raise ValueError("Source drawing does not match the reviewed job. Run a new solve")
    state = solve_current(new_state(project, sketch_ref=sketch_ref, entity_map=_entity_map(project)))
    identifier = state["current_candidate"]
    if recorded != state["candidates"][identifier]["result"]:
        raise ValueError("Saved candidate does not match the current input")
    save(job / "confirmed-state.json", confirm(state, identifier))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("--source", type=Path, help="Path of the source drawing in AutoCAD")
    args = parser.parse_args()
    try:
        confirm_job(args.job, source_drawing=args.source)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
