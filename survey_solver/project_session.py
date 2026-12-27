"""Reopen, inspect, and continue a versioned Survey Solver project offline."""

import argparse
import json
from pathlib import Path

from .__main__ import _finite_float, _unique_object
from .cad_topology_bridge import capture_identity
from .project_state import (
    change_measurement, compare_candidates, confirmed_candidate, last_confirmed_id,
    load, record_measurement, restore_last_confirmed, save, solve_current,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("show", help="Read the current input, candidate, and drawing associations")
    verify = commands.add_parser("verify-capture", help="Check a reopened CAD topology selection")
    verify.add_argument("drawing", type=Path)
    verify.add_argument("capture", type=Path)
    commands.add_parser("solve", help="Recompute the current revision")
    commands.add_parser("compare", help="Show changes since the latest confirmation")
    commands.add_parser("restore-confirmed", help="Recompute the last approved input as a new revision")
    correct = commands.add_parser("correct", help="Correct one reading and recompute")
    correct.add_argument("measurement", help="Stable measurement ID")
    correct.add_argument("millimetres", help="Positive JSON number in millimetres")
    record = commands.add_parser("record", help="Append one field observation and recompute")
    record.add_argument("observation", type=Path, help="JSON file containing the original field observation")
    args = parser.parse_args()
    try:
        state = load(args.snapshot)
        if args.action == "compare":
            previous = last_confirmed_id(state)
            current = state["current_candidate"]
            changes = compare_candidates(state, previous, current)
            print(json.dumps({"previous": previous, "current": current, "changes": changes}, allow_nan=False))
            return 0
        if args.action == "verify-capture":
            source = state["sketch_ref"]
            identity = state["entity_map"].get("source_capture_sha256")
            if not source or Path(source).resolve() != args.drawing.resolve():
                raise ValueError("Source drawing does not match the saved project")
            if not identity or identity != capture_identity(args.capture):
                raise ValueError("Observed CAD geometry does not match the saved selection")
        elif args.action != "show":
            version = state["version"]
            if args.action == "restore-confirmed":
                state = restore_last_confirmed(state)
            elif args.action == "correct":
                value = json.loads(args.millimetres, parse_float=_finite_float, parse_constant=_finite_float)
                state = change_measurement(state, args.measurement, "correct", value_mm=value)
            elif args.action == "record":
                observation = json.loads(args.observation.read_text(encoding="utf-8-sig"),
                                         parse_float=_finite_float, parse_constant=_finite_float,
                                         object_pairs_hook=_unique_object)
                state = record_measurement(state, observation)
            state = solve_current(state)
            save(args.snapshot, state, expected_version=version)
        candidate = state["candidates"].get(state["current_candidate"])
        print(json.dumps({
            "version": state["version"],
            "project": state["revisions"][state["current_revision"]],
            "source_drawing": state["sketch_ref"],
            "entity_map": state["entity_map"],
            "confirmed": confirmed_candidate(state) is not None,
            "candidate": candidate["result"] if candidate else None,
        }, ensure_ascii=True, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
