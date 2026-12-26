"""Versioned local project snapshots and candidate confirmation."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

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


def solve_current(state: dict) -> dict:
    revision = state["current_revision"]
    candidate = solve(deepcopy(state["revisions"][revision]))
    result = _event(state, "solve", revision=revision)
    entry = {"revision": revision, "result": candidate}
    candidate_id = _identity(entry)
    result["candidates"][candidate_id] = entry
    result["current_candidate"] = candidate_id
    if candidate_id != state["current_candidate"]:
        result["confirmation"] = None
    result["history"][-1]["candidate"] = candidate_id
    return result


def _reviewable(state: dict, candidate_id: str) -> dict:
    entry = state["candidates"].get(candidate_id)
    if (not entry or state["current_candidate"] != candidate_id or
            entry["revision"] != state["current_revision"] or _identity(entry) != candidate_id or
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
    lock = path.with_name(path.name + ".lock")
    with lock.open("x", encoding="ascii"):
        pass
    temporary = None
    try:
        if expected_version is None:
            if os.path.lexists(path):
                raise FileExistsError(path)
        elif load(path)["version"] != expected_version or state["version"] <= expected_version:
            raise ValueError("Project state changed or the replacement version is not newer")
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
        lock.unlink()
