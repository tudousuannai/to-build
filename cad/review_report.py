"""Project a bridge response into a read-only CAD review table."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def _field(value):
    if value is None:
        return "-"
    return str(value).replace("\t", " ").replace("\r", " ").replace("\n", " ")


def _category(row):
    if row.get("decision") == "auto_proposed" and row.get("severity") == "normal":
        return "GREEN"
    if row.get("decision") == "medium_eligible" and row.get("severity") == "medium":
        return "YELLOW"
    if row.get("decision") == "unresolved":
        return "GRAY"
    return "RED"


def publish_review(job: Path):
    with (job / "response.json").open(encoding="utf-8") as stream:
        candidate = json.load(stream)["candidate"]
    rows = [("STATUS", candidate["status"])]
    for row in candidate.get("measurements", []):
        rows.append(("READING", _category(row), row["id"], row.get("from"), row.get("to"),
                     row.get("value_mm"), row.get("candidate_mm"), row.get("residual_mm"),
                     row.get("decision"), row.get("reason")))
    for item in candidate.get("diagnostics", []):
        category = "GRAY" if item.get("code") == "missing_measurements" else "RED"
        rows.append(("ISSUE", category, item.get("code"), item.get("message")))
    with NamedTemporaryFile(dir=job, delete=False) as stream:
        temporary = Path(stream.name)
        text = "".join("\t".join(map(_field, row)) + "\n" for row in rows)
        stream.write(text.encode("ascii", errors="backslashreplace"))
    destination = job / "review.tsv"
    try:
        if os.name == "nt":
            temporary.rename(destination)
        else:
            os.link(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
