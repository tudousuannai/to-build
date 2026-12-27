"""Run the offline solver for an isolated CAD preview job."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile

from .dxf import WALL_LAYER
from .solver import invalid


def _publish(path: Path, content: str, encoding: str) -> None:
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(content.encode(encoding))
    try:
        if os.name == "nt":
            temporary.rename(path)
        else:
            os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _solve_job(project: Path, preview: Path) -> tuple[dict, int]:
    result = subprocess.run(
        [sys.executable, "-m", "survey_solver", str(project), "--preview-dxf", str(preview)],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=120, check=False,
    )
    if result.returncode not in (0, 2):
        raise ValueError(f"Solver exited with code {result.returncode}")
    return json.loads(result.stdout), result.returncode


def _preview_rows(preview: Path) -> list[str]:
    import ezdxf

    rows = []
    for entity in ezdxf.readfile(preview).modelspace():
        if entity.dxftype() == "LINE" and entity.dxf.layer == WALL_LAYER:
            start, end = entity.dxf.start, entity.dxf.end
            values = (start.x, start.y, end.x, end.y)
            rows.append("LINE\t" + "\t".join(format(value, ".17g") for value in values))
    return rows


def run_job(directory: Path, *, source_drawing: Path | None = None) -> int:
    directory = directory.resolve(strict=True)
    project = directory / "project.json"
    preview = directory / "preview.dxf"
    rows_file = directory / "preview.tsv"
    response = directory / "response.json"
    lock = directory / "job.lock"
    with lock.open("x", encoding="ascii"):
        pass
    try:
        if any(os.path.lexists(path) for path in (preview, rows_file, response)):
            raise FileExistsError("CAD job already has output files")
        project_hash = None
        preview_hash = None
        try:
            source_bytes = project.read_bytes()
            candidate, code = _solve_job(project, preview)
            if source_bytes != project.read_bytes():
                raise ValueError("The input project changed during the solve")
            project_hash = sha256(source_bytes).hexdigest()
            preview_name = preview.name if candidate.get("dxf", {}).get("validation") == "passed" else None
            rows = _preview_rows(preview) if preview_name else []
            if preview_name:
                preview_hash = sha256(preview.read_bytes()).hexdigest()
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            candidate = invalid(str(error), code="cad_bridge_failure")
            preview_name, rows, code = None, [], 2
        sketch_ref = str(source_drawing.resolve()) if source_drawing is not None else None
        payload = json.dumps({"candidate": candidate, "preview": preview_name, "source_drawing": sketch_ref,
                              "project_sha256": project_hash, "preview_sha256": preview_hash},
                             allow_nan=False)
        _publish(rows_file, "\n".join([f"STATUS\t{candidate['status']}", *rows]) + "\n", "ascii")
        _publish(response, payload + "\n", "utf-8")
        return code
    finally:
        lock.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job_dir", type=Path)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    try:
        return run_job(args.job_dir, source_drawing=args.source)
    except OSError as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
