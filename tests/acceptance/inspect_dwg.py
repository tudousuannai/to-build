"""Inspect a local DWG copy with AutoCAD Core Console. Keep results local."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess


PROBE = """(progn (setq ss (ssget \"_X\" '((410 . \"Model\"))) i 0 counts nil) (if ss (repeat (sslength ss) (setq typ (cdr (assoc 0 (entget (ssname ss i))))) (if (assoc typ counts) (setq counts (subst (cons typ (1+ (cdr (assoc typ counts)))) (assoc typ counts) counts)) (setq counts (cons (cons typ 1) counts))) (setq i (1+ i)))) (princ (list \"SV_INSPECT\" \"ACADVER\" (getvar \"ACADVER\") \"INSUNITS\" (getvar \"INSUNITS\") \"COUNT\" i \"TYPES\" counts)) (princ))
_.QUIT
_Y
"""


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def parse_summary(output: str) -> dict:
    match = re.search(
        r"^\(SV_INSPECT ACADVER ([\d.]+) INSUNITS (\d+) COUNT (\d+) TYPES (.+)\)\s*$",
        output, re.MULTILINE,
    )
    if not match:
        raise ValueError("AutoCAD did not return a complete inspection summary")
    version, units, total, raw_types = match.groups()
    if raw_types != "nil" and not re.fullmatch(r"\(\s*(?:\([A-Z0-9_]+ \. \d+\)\s*)*\)", raw_types):
        raise ValueError("Malformed AutoCAD entity counts")
    pairs = re.findall(r"\(([A-Z0-9_]+) \. (\d+)\)", raw_types)
    counts = {name: int(count) for name, count in pairs}
    if len(counts) != len(pairs) or sum(counts.values()) != int(total):
        raise ValueError("Entity counts do not match the inspection total")
    return {"acadver": version, "insunits": int(units), "model_entities": int(total), "types": counts}


def inspect(source: Path, folder: Path, console: Path) -> dict:
    source = source.resolve(strict=True)
    console = console.resolve(strict=True)
    if not source.is_file() or source.suffix.lower() != ".dwg" or not console.is_file():
        raise ValueError("A DWG file and a Core Console executable are required")
    before = digest(source)
    folder.mkdir(parents=False, exist_ok=False)
    copy = folder / "inspection.dwg"
    shutil.copyfile(source, copy)
    script = folder / "inspect.scr"
    script.write_text(PROBE, encoding="ascii")
    command = [str(console), "/i", str(copy.resolve()), "/s", str(script.resolve())]
    process = subprocess.run(command, cwd=folder, capture_output=True, timeout=120,
                             creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    (folder / "console.log").write_bytes(process.stdout)
    (folder / "console.err").write_bytes(process.stderr)
    if digest(source) != before or digest(copy) != before:
        raise ValueError("Source or inspection copy changed during inspection")
    if process.returncode:
        raise ValueError(f"Core Console exited with code {process.returncode}")
    raw = process.stdout
    encoding = "utf-16-le" if b"\x00" in raw[:200] else "utf-8"
    summary = parse_summary(raw.decode(encoding, errors="replace"))
    report = {"source_sha256": before, "inspection_copy_unchanged": True, **summary}
    (folder / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("new_folder", type=Path)
    parser.add_argument("--console", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(inspect(args.source, args.new_folder, args.console), indent=2))
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(2, f"Inspection failed: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
