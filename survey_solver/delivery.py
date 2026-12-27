"""Preflight independent delivery paths and project confirmation."""

import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from .dxf import APP_ID, _plan, _verify, _write_drawing
from .project_state import confirmed_candidate, load, save, solve_current


def preflight_delivery(state: dict, source: Path, destination: Path) -> tuple[Path, dict]:
    """Prepare a new DWG/DXF request without writing any drawing."""
    candidate = confirmed_candidate(state)
    if candidate is None:
        raise ValueError("Delivery requires confirmation of the current review-ready candidate")
    source = Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("Source drawing must be a file")
    requested = Path(destination)
    if requested.suffix.lower() not in (".dwg", ".dxf"):
        raise ValueError("Delivery destination must have a DWG or DXF extension")
    parent = requested.parent.resolve(strict=True)
    if not parent.is_dir():
        raise ValueError("Delivery destination parent must be a directory")
    target = parent / requested.name
    if os.path.lexists(target):
        raise FileExistsError("Delivery requires a new file path")
    return target, candidate


def export_bundle(state: dict, source: Path, folder: Path) -> Path:
    """Publish checked editable geometry, project history and report together."""
    return _publish_bundle(state, source, folder)


def update_bundle(previous: Path, state: dict, source: Path, folder: Path, *, authorized=False) -> Path:
    """Replace verified solver entities in a new copy of an approved drawing."""
    if authorized is not True:
        raise PermissionError("Explicit authorization is required to update managed entities")
    import ezdxf

    previous = Path(previous)
    prior = load(previous / "project.json")
    old = confirmed_candidate(prior)
    if old is None or prior["sketch_ref"] != state["sketch_ref"] or prior["entity_map"] != state["entity_map"]:
        raise ValueError("Previous delivery is not bound to this project")
    if state["history"][:prior["version"]] != prior["history"]:
        raise ValueError("The update must descend from the delivered revision")
    if prior["confirmation"] not in state["candidates"]:
        raise ValueError("Missing delivered candidate in project history")
    drawing = ezdxf.readfile(previous / "drawing.dxf")
    _verify(drawing, *_plan(old), None, old["measurements"], allow_manual=True)
    model = drawing.modelspace()
    for entity in list(model):
        if entity.has_xdata(APP_ID):
            model.delete_entity(entity)
    return _publish_bundle(state, source, folder, existing=drawing)


def _publish_bundle(state: dict, source: Path, folder: Path, *, existing=None) -> Path:
    state = deepcopy(state)
    source = Path(source).resolve(strict=True)
    folder = Path(folder)
    if os.path.lexists(folder):
        raise FileExistsError("Delivery requires a new folder")
    if state.get("sketch_ref") and Path(state["sketch_ref"]).resolve() != source:
        raise ValueError("Source drawing does not match the reviewed project")
    folder = folder.parent.resolve(strict=True) / folder.name
    with TemporaryDirectory(dir=folder.parent, prefix=".survey-stage-") as directory:
        stage = Path(directory)
        target, candidate = preflight_delivery(state, source, stage / "drawing.dxf")
        if confirmed_candidate(solve_current(state)) != candidate:
            raise ValueError("Recalculation differs from the confirmed result")
        _write_drawing(candidate, target, preview=False, existing=existing)
        save(stage / "project.json", state)
        (stage / "project.json.lock").unlink(missing_ok=True)
        (stage / "report.json").write_text(json.dumps(candidate, ensure_ascii=False, allow_nan=False,
                                                     indent=2) + "\n", encoding="utf-8")
        if os.path.lexists(folder):
            raise FileExistsError("Delivery folder already exists")
        stage.rename(folder)
    return folder


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("new_folder", type=Path)
    parser.add_argument("--update-from", type=Path, help="Previously delivered project directory")
    parser.add_argument("--authorize-update", action="store_true", help="Approve updating managed entities in a copy")
    args = parser.parse_args()
    try:
        state = load(args.snapshot)
        if args.update_from:
            print(update_bundle(args.update_from, state, args.source, args.new_folder,
                                authorized=args.authorize_update))
        elif args.authorize_update:
            parser.error("--authorize-update requires --update-from")
        else:
            print(export_bundle(state, args.source, args.new_folder))
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
