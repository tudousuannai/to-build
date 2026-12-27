"""Versioned local project snapshots and candidate confirmation."""

from copy import deepcopy
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .model import Project
from .solver import solve


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _identity(value) -> str:
    return sha256(_json(value).encode("ascii")).hexdigest()


def _event(state: dict, kind: str, **details) -> dict:
    result = deepcopy(state)
    result["version"] += 1
    result["history"].append({"version": result["version"], "kind": kind, **details})
    return result


def new_state(project: dict, *, sketch_ref: str | None = None, entity_map: dict | None = None) -> dict:
    seed = {"format_version": 1, "version": 0, "current_revision": None, "revisions": {},
            "current_candidate": None, "candidates": {}, "confirmation": None, "history": [],
            "sketch_ref": sketch_ref, "entity_map": deepcopy(entity_map or {})}
    return revise(seed, project)


def revise(state: dict, project: dict) -> dict:
    if not isinstance(project, dict):
        raise ValueError("Project input must be an object")
    result = _event(state, "revise")
    revision = f"{result['version']}-{_identity(project)}"
    result["revisions"][revision] = deepcopy(project)
    result["current_revision"] = revision
    result["current_candidate"] = result["confirmation"] = None
    result["history"][-1]["revision"] = revision
    return result


def _active_measurements(records: list, statuses: dict) -> list:
    return [row for row in records if row["id"] not in statuses]


def _cad_measurement_records(project: dict) -> list:
    records = project["measurement_records"]
    statuses = project.get("measurement_status", {})
    if not isinstance(records, list) or not isinstance(statuses, dict):
        raise ValueError("Invalid CAD measurement catalog or status map")
    ids = [row.get("id") for row in records if isinstance(row, dict)]
    if len(ids) != len(records) or any(not isinstance(item, str) or not item for item in ids):
        raise ValueError("Invalid CAD measurement ID")
    if len(set(ids)) != len(ids) or not statuses.keys() <= set(ids):
        raise ValueError("Duplicate CAD measurement ID or status for an unknown measurement")
    if any(status not in ("disable", "delete") for status in statuses.values()):
        raise ValueError("Invalid CAD measurement status")
    if _active_measurements(records, statuses) != project.get("measurements"):
        raise ValueError("CAD measurement catalog does not match the active measurements")
    return records


def solve_current(state: dict) -> dict:
    revision = state["current_revision"]
    project = deepcopy(state["revisions"][revision])
    statuses = project.get("measurement_status", {})
    if "measurement_records" in project:
        _cad_measurement_records(project)
    elif statuses:
        project["measurements"] = [
            row for row in project["measurements"] if row.get("id") not in statuses
        ]
    candidate = solve(project)
    result = _event(state, "solve", revision=revision)
    entry = {"revision": revision, "result": candidate}
    candidate_id = _identity(entry)
    result["candidates"][candidate_id] = entry
    result["current_candidate"] = candidate_id
    if candidate_id != state["current_candidate"]:
        result["confirmation"] = None
    result["history"][-1]["candidate"] = candidate_id
    return result


def change_measurement(
    state: dict, identifier: str, operation: str, *, value_mm: int | float | None = None,
    confidence: str | None = None,
) -> dict:
    """Revise a measurement without destroying its original revision."""
    project = deepcopy(state["revisions"][state["current_revision"]])
    catalog = "measurement_records" in project
    records = _cad_measurement_records(project) if catalog else project.get("measurements", [])
    rows = [row for row in records if row.get("id") == identifier]
    if len(rows) != 1:
        raise ValueError("Measurement ID must identify one observation")
    row = rows[0]
    statuses = project.setdefault("measurement_status", {})
    if operation == "correct":
        if type(value_mm) not in (int, float) or not value_mm > 0:
            raise ValueError("Measurement correction requires a positive numeric value")
        _json(value_mm)
        row["value_mm"] = value_mm
    elif operation == "confidence":
        if confidence not in ("normal", "high", "low", "locked"):
            raise ValueError("Unsupported measurement confidence")
        row["confidence"] = confidence
    elif operation in ("disable", "delete"):
        statuses[identifier] = operation
    elif operation == "restore" and identifier in statuses:
        del statuses[identifier]
    else:
        raise ValueError("Unsupported measurement operation or state")
    if catalog:
        project["measurements"] = _active_measurements(records, statuses)
    result = revise(state, project)
    result["history"][-1].update(kind="measurement", operation=operation, measurement=identifier)
    return result


def record_measurement(state: dict, observation: dict) -> dict:
    """Append one field observation while retaining all saved input revisions."""
    project = deepcopy(state["revisions"][state["current_revision"]])
    active = project["measurements"]
    catalog = _cad_measurement_records(project) if "measurement_records" in project else active
    identifier = observation.get("id") if isinstance(observation, dict) else None
    if not isinstance(identifier, str) or not identifier or any(row["id"] == identifier for row in catalog):
        raise ValueError("Specify a new stable measurement ID")
    if "cad_rectangle_handles" in project and identifier != f"M{len(catalog) + 1}":
        raise ValueError("A CAD rectangle requires the next consecutive measurement ID")
    catalog.append(observation)
    if catalog is not active:
        active.append(observation)
    Project.parse(project)
    result = revise(state, project)
    result["history"][-1].update(kind="measurement", operation="record", measurement=identifier)
    return result


def _reviewable(state: dict, candidate_id: str) -> dict:
    entry = state["candidates"].get(candidate_id)
    revision = state["current_revision"]
    if (not entry or state["current_candidate"] != candidate_id or
            entry["revision"] != revision or _identity(entry) != candidate_id or
            revision.split("-", 1)[1] != _identity(state["revisions"][revision]) or
            not entry["result"].get("review_ready") or entry["result"].get("status") != "candidate"):
        raise ValueError("Only the current review-ready candidate can be confirmed")
    return entry["result"]


def confirm(state: dict, candidate_id: str) -> dict:
    _reviewable(state, candidate_id)
    result = _event(state, "confirm", candidate=candidate_id)
    result["confirmation"] = candidate_id
    return result


def confirmed_candidate(state: dict) -> dict | None:
    candidate_id = state["confirmation"]
    if candidate_id is None:
        return None
    try:
        return deepcopy(_reviewable(state, candidate_id))
    except ValueError:
        return None


def restore(state: dict, revision_id: str) -> dict:
    if revision_id not in state["revisions"]:
        raise ValueError("Unknown project revision")
    result = revise(state, state["revisions"][revision_id])
    result["history"][-1].update(kind="restore", source_revision=revision_id)
    return result


def last_confirmed_id(state: dict) -> str:
    for event in reversed(state["history"]):
        if event["kind"] == "confirm":
            identifier = event.get("candidate")
            if identifier not in state["candidates"]:
                raise ValueError("Confirmed candidate is missing from history")
            return identifier
    raise ValueError("No confirmed version to restore")


def restore_last_confirmed(state: dict) -> dict:
    """Start a new revision using the most recently explicitly confirmed input."""
    return restore(state, state["candidates"][last_confirmed_id(state)]["revision"])


def compare_candidates(state: dict, previous: str, current: str) -> dict:
    """Report changed stable geometry and measurement IDs across two snapshots."""
    try:
        before, after = (state["candidates"][item]["result"] for item in (previous, current))
    except KeyError as error:
        raise ValueError("Candidate snapshot is missing") from error
    changes = {}
    for category in ("points", "walls", "openings", "measurements"):
        old, new = (_comparison_entries(candidate, category) for candidate in (before, after))
        changes[category] = {
            identifier: {"before": old.get(identifier), "after": new.get(identifier)}
            for identifier in sorted(old.keys() | new.keys())
            if old.get(identifier) != new.get(identifier)
        }
    return deepcopy(changes)


def _comparison_entries(candidate: dict, category: str) -> dict:
    entries = candidate.get(category, {})
    if category == "measurements":
        return {item["id"]: item for item in entries}
    if category not in ("walls", "openings"):
        return entries
    fields = ("inner", "outer") if category == "walls" else ("corners",)
    points = candidate.get("points", {})
    return {
        identifier: {**item, "coordinates": {
            point: points.get(point) for field in fields for point in item[field]
        }}
        for identifier, item in entries.items()
    }


def load(path: Path) -> dict:
    state = json.loads(Path(path).read_text(encoding="utf-8"))
    _validate(state)
    return state


def _validate(state: dict) -> None:
    try:
        if state["format_version"] != 1 or type(state["version"]) is not int or state["version"] < 1:
            raise ValueError("Unsupported project state version")
        revisions = state["revisions"]
        if state["current_revision"] not in revisions:
            raise ValueError("Current revision is missing")
        for revision, data in revisions.items():
            if revision.split("-", 1)[1] != _identity(data):
                raise ValueError("Project revision identity mismatch")
        candidates = state["candidates"]
        for identifier, entry in candidates.items():
            if identifier != _identity(entry) or entry["revision"] not in revisions:
                raise ValueError("Candidate identity or revision mismatch")
        current = state["current_candidate"]
        if current is not None and candidates[current]["revision"] != state["current_revision"]:
            raise ValueError("Current candidate does not match the project revision")
        if state["confirmation"] is not None:
            _reviewable(state, state["confirmation"])
        history = state["history"]
        if [item["version"] for item in history] != list(range(1, state["version"] + 1)):
            raise ValueError("Project history does not match the state version")
        if not isinstance(state["entity_map"], dict):
            raise ValueError("Entity mapping must be an object")
        if state["sketch_ref"] is not None and not isinstance(state["sketch_ref"], str):
            raise ValueError("Sketch reference must be text")
    except (KeyError, TypeError, AttributeError, IndexError) as error:
        raise ValueError("Malformed project snapshot") from error


def save(path: Path, state: dict, *, expected_version: int | None = None) -> None:
    """Create a snapshot or replace an existing snapshot at the expected version."""
    path = Path(path)
    _validate(state)
    with _state_lock(path):
        _save_locked(path, state, expected_version)


@contextmanager
def _state_lock(path: Path):
    # Keep one stable lock file so competing writers always lock the same inode.
    # The OS releases the lock if a writer is interrupted.
    with path.with_name(path.name + ".lock").open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _save_locked(path: Path, state: dict, expected_version: int | None) -> None:
    temporary = None
    try:
        if expected_version is None:
            if os.path.lexists(path):
                raise FileExistsError(path)
        else:
            previous = load(path)
            if previous["version"] != expected_version or state["version"] <= expected_version:
                raise ValueError("Project state changed or the replacement version is not newer")
            if (state["history"][:expected_version] != previous["history"] or
                    any(state["revisions"].get(key) != value for key, value in previous["revisions"].items()) or
                    any(state["candidates"].get(key) != value for key, value in previous["candidates"].items())):
                raise ValueError("Replacement must preserve the saved project history")
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write((_json(state) + "\n").encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        if expected_version is not None:
            temporary.replace(path)
        elif os.name == "nt":
            temporary.rename(path)
        else:
            os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
