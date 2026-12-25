"""Solve confirmed rectangular topology using only dimensions and its datum."""

from fractions import Fraction

from .constraints import Conflict, ORIGIN
from .model import AXES, InvalidProject, Project
from .weighted import Fit, fit


def invalid(message: str, *, code: str = "invalid_input", status: str = "invalid", **details) -> dict:
    return {
        "status": status,
        "review_ready": False,
        "formal_output_allowed": False,
        "diagnostics": [{"code": code, "message": message, **details}],
    }


def solve(source: object) -> dict:
    """Return an unconfirmed candidate or structured input diagnostics."""
    try:
        project = Project.parse(source)
        hard = [
            *project.geometry_equalities(),
            *(item.equation for item in project.measurements if item.locked),
        ]
        soft = [(item.equation, project.weights[item.confidence])
                for item in project.measurements if not item.locked]
        result = fit(project.coordinates(), hard, soft)
        if isinstance(result, Conflict):
            failure = invalid(
                "Locked measurements conflict with other locks or confirmed geometry.",
                code="hard_constraint_conflict",
                status="infeasible",
                records=list(result.records),
            )
            return {**failure, "units": "mm", "datum": project.datum,
                    "measurements": _measurement_report(project, None)}
        offsets = {coord: result.coordinate(coord) for coord in project.coordinates()}
        missing = [f"{point}.{axis}" for (point, axis), value in sorted(offsets.items())
                   if (point, axis) != ORIGIN and value is None]
        if missing:
            return invalid(
                "Measurements do not determine the entire rectangle.",
                code="missing_measurements",
                coordinates=missing,
            )
        points, walls = _geometry(project, offsets)
        report = _measurement_report(project, result)
        sse = float(result.weighted_sse)
    except (InvalidProject, OverflowError) as error:
        return invalid(str(error))

    return {
        "status": "candidate",
        "units": "mm",
        "datum": project.datum,
        "points": points,
        "walls": walls,
        "measurements": report,
        "weighted_sse_mm2": sse,
        "effective_weights": {level: float(weight) for level, weight in project.weights.items()},
        "review_ready": all(row["severity"] == "normal" for row in report),
        "formal_output_allowed": False,
        "diagnostics": [],
    }


def _measurement_report(project: Project, result: Fit | None) -> list[dict]:
    report = []
    for item in project.measurements:
        equation = item.equation
        candidate = result.difference(equation.start, equation.end) if result else None
        row = {
            **item.source,
            "source": item.source,
            "confidence": item.confidence,
            "weight": None if item.locked else float(project.weights[item.confidence]),
        }
        if candidate is None:
            row.update(candidate_mm=None, residual_mm=None, absolute_residual_mm=None,
                       severity="unresolved")
        else:
            residual = candidate - equation.value
            magnitude = abs(residual)
            row.update(candidate_mm=float(candidate), residual_mm=float(residual),
                       absolute_residual_mm=float(magnitude), severity=_severity(magnitude))
        report.append(row)
    return report


def _severity(magnitude: Fraction) -> str:
    if magnitude <= 30:
        return "normal"
    if magnitude < 100:
        return "medium"
    return "severe"


def _geometry(project: Project, offsets: dict) -> tuple[dict, dict]:
    rectangle = project.rectangle
    points = {
        point: [_coordinate_number(offsets[point, axis]) for axis in AXES]
        for point in sorted(rectangle.inner + rectangle.outer)
    }
    rectangle_corners = []
    for ring in (rectangle.inner, rectangle.outer):
        sw, _, ne, _ = (points[point] for point in ring)
        if not (sw[0] < ne[0] and sw[1] < ne[1]):
            raise InvalidProject("Both rectangle boundaries must have positive width and height")
        rectangle_corners.append((sw, ne))
    (inner_sw, inner_ne), (outer_sw, outer_ne) = rectangle_corners
    for axis in range(2):
        if not outer_sw[axis] < inner_sw[axis] < inner_ne[axis] < outer_ne[axis]:
            raise InvalidProject("Outer boundary must surround all four inner wall faces")

    walls = {}
    for index, wall in enumerate(rectangle.walls):
        following = (index + 1) % 4
        inner = [rectangle.inner[index], rectangle.inner[following]]
        outer = [rectangle.outer[index], rectangle.outer[following]]
        axis = ("y", "x", "y", "x")[index]
        thickness = abs(offsets[inner[0], axis] - offsets[outer[0], axis])
        walls[wall] = {"inner": inner, "outer": outer, "thickness_mm": float(thickness)}
    return points, walls


def _coordinate_number(value: Fraction) -> int | float:
    if value.denominator == 1:
        return value.numerator
    public_value = float(value)
    if abs(Fraction(str(public_value)) - value) > Fraction("0.00000001"):
        raise InvalidProject("Coordinate magnitude exceeds the precision of the JSON output")
    return public_value
