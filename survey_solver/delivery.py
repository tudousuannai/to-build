"""Preflight independent delivery paths and project confirmation."""

import os
from pathlib import Path

from .project_state import confirmed_candidate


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
