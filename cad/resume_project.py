"""Prepare a validated, data-only CAD session from a local project snapshot."""

import argparse
from decimal import Decimal
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cad.confirm_review import _entity_map
from survey_solver.cad_topology_bridge import _capture_identity, _read_selection
from survey_solver.project_state import confirmed_candidate, load


POINTS = tuple(f"P{index}" for index in range(1, 9))


def _number(value) -> str:
    if type(value) not in (int, float):
        raise ValueError("Invalid rectangle coordinate or measurement")
    return format(Decimal(str(value)), "f")


def _measurement(row: dict, status: str, previous: str | None = None, points=POINTS) -> list:
    axis, first, last = (row[key] for key in ("axis", "from", "to"))
    kind = row.get("kind", "clear")
    confidence = row.get("confidence", "normal")
    if (axis not in ("x", "y") or first not in points or last not in points or first == last
            or kind not in ("clear", "span", "thickness", "offset", "opening_width", "opening_depth")
            or confidence not in ("normal", "high", "low", "locked")
            or status not in ("active", "disable", "delete")):
        raise ValueError("Invalid CAD measurement")
    if not row["value_mm"] > 0:
        raise ValueError("Invalid CAD measurement magnitude")
    return [axis, first, last, _number(row["value_mm"]), kind, confidence,
            None if status == "active" else status, previous]


def _literal(value) -> str:
    if value is None:
        return "nil"
    if isinstance(value, list):
        return "(" + " ".join(map(_literal, value)) + ")"
    if type(value) is int:
        return str(value)
    return json.dumps(value, ensure_ascii=True)


def build_resume(state: dict, drawing: Path) -> str:
    if not state.get("sketch_ref") or drawing.resolve() != Path(state["sketch_ref"]).resolve():
        raise ValueError("Source drawing does not match the saved project")
    project = state["revisions"][state["current_revision"]]
    if project.get("units") != "mm":
        raise ValueError("Expected millimetre units")
    handles = _entity_map(project)
    if handles != state["entity_map"]:
        raise ValueError("Saved entity handles are inconsistent")
    layout = "layout" in project
    if layout:
        capture = handles.get("source_capture", "").splitlines()
        if not capture or _capture_identity(capture) != handles.get("source_capture_sha256"):
            raise ValueError("Missing or inconsistent original CAD capture")
        _read_selection(capture)
        groups = []
        for line in capture[1:]:
            if line.startswith("ENTITY\t"):
                groups.append([line.split("\t")[1]])
            groups[-1].append(line)
        names = tuple(project["sketch"])
        metadata = {key: project[key] for key in ("datum", "layout", "cad_topology")}
        binding = ["layout", groups]
    else:
        if not project.get("rectangle") or set(handles) != {"inner", "outer"}:
            raise ValueError("Saved rectangle entity handles are missing or inconsistent")
        names = POINTS
        binding = [handles["inner"], handles["outer"]]
    points = [[name, *map(_number, project["sketch"][name])] for name in names]
    if any(len(point) != 3 for point in points):
        raise ValueError("Saved sketch must use planar coordinates")
    active = project["measurements"]
    records = project.get("measurement_records", active)
    statuses = project.get("measurement_status", {})
    ids = [row["id"] for row in records]
    if ids != [f"M{index}" for index in range(1, len(records) + 1)]:
        raise ValueError("CAD measurement IDs must be consecutive and in their original order")
    if not statuses.keys() <= set(ids) or any(status not in ("disable", "delete") for status in statuses.values()):
        raise ValueError("Invalid CAD measurement status")
    if "measurement_records" in project and [row for row in records if row["id"] not in statuses] != active:
        raise ValueError("Saved active measurements do not match the record catalog")

    history, prior_confidence = [], {}
    for entry in project.get("measurement_history", []):
        before, after = entry["before"], entry["after"]
        identifier, operation = before["id"], entry["operation"]
        if (identifier not in ids or identifier != after["id"]
                or operation not in ("correct", "confidence", "disable", "delete", "restore")):
            raise ValueError("Invalid CAD measurement history")
        prior = prior_confidence.get(identifier)
        if after.get("confidence") == "locked":
            locked_from = before.get("confidence", "normal")
            if locked_from != "locked":
                prior_confidence[identifier] = locked_from
        else:
            prior_confidence.pop(identifier, None)
        history.append([int(identifier[1:]), operation,
                        _measurement(before, entry["before_status"], prior, names),
                        _measurement(after, entry["after_status"], prior_confidence.get(identifier), names)])
    rows = [_measurement(row, statuses.get(row["id"], "active"), prior_confidence.get(row["id"]), names)
            for row in records]
    config = json.dumps(project.get("config", {}), ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    confirmation = state["confirmation"] if confirmed_candidate(state) is not None else None
    datum = project["datum"]
    if layout:
        extra = json.dumps(metadata, ensure_ascii=True, allow_nan=False, separators=(",", ":"))[1:-1]
        return _literal([*binding, points, rows, history, config, confirmation, extra]) + "\n"
    if datum.get("point") != "P1":
        raise ValueError("CAD rectangle sessions require P1 as the datum")
    coordinates = [_number(datum[axis]) for axis in ("x", "y")]
    return _literal([*binding, points, rows, history, config, confirmation, coordinates]) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("drawing", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        payload = build_resume(load(args.state), args.drawing)
        temporary = args.output.with_suffix(".tmp")
        with temporary.open("x", encoding="ascii") as stream:
            stream.write(payload)
        temporary.replace(args.output)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"Cannot reopen project: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
