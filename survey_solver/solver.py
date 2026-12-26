"""Solve confirmed orthogonal topology and report the basis of a candidate."""

from decimal import Decimal
from fractions import Fraction
from math import isfinite, sqrt

from .constraints import Conflict, Difference, ORIGIN
from .geometry import validate_layout
from .model import AXES, InvalidProject, Layout, Measurement, Project
from .openings import describe_openings
from .preferences import Preference, select_preferences, tail_targets
from .weighted import Fit, fit


def invalid(message: str, *, code: str = "invalid_input", status: str = "invalid", **details) -> dict:
    return {
        "status": status,
        "review_ready": False,
        "formal_output_allowed": False,
        "diagnostics": [{"code": code, "message": message, **details}],
    }


def solve(source: object) -> dict:
    """Return an unconfirmed candidate, partial preview or structured diagnostics."""
    try:
        return _solve(Project.parse(source))
    except (InvalidProject, OverflowError) as error:
        return invalid(str(error))


def _solve(project: Project) -> dict:
    coordinates = project.coordinates()
    hard = [
        *project.geometry_equalities(),
        *(item.equation for item in project.measurements if item.locked),
    ]
    soft = [(item.equation, project.weights[item.confidence])
            for item in project.measurements if not item.locked]
    result = fit(coordinates, hard, soft)
    if isinstance(result, Conflict):
        failure = invalid(
            "Locked measurements conflict with other locks or confirmed geometry.",
            code="hard_constraint_conflict",
            status="infeasible",
            records=list(result.records),
        )
        return {**failure, "units": "mm", "datum": project.datum,
                "measurements": _measurement_report(project, None)}

    geometry, diagnostics = _geometry(project, result)
    missing = [f"{point}.{axis}" for point, axis in sorted(coordinates)
               if (point, axis) != ORIGIN and result.coordinate((point, axis)) is None]
    report = _measurement_report(project, result)
    geometry_valid = not diagnostics
    _apply_review_policy(project, result, report, hard, soft, bool(missing) or not geometry_valid)
    if missing:
        diagnostics.append({
            "code": "missing_measurements",
            "message": "Additional projections are required to determine this geometry.",
            "coordinates": missing,
            "needed_measurements": _needed_measurements(project, result),
        })
    status = "candidate"
    if not geometry_valid:
        status = "invalid_geometry"
    elif missing:
        status = "underdetermined"
    review_ready = status == "candidate" and _report_ready(report)
    baseline = {**geometry, "measurements": report, **_objective(result, soft)}
    changes = []
    if project.preferences.enabled and review_ready:
        result, geometry, report, changes = _beautify(
            project, result, geometry, report, hard, soft
        )
    return {
        "status": status,
        "units": "mm",
        "datum": project.datum,
        **geometry,
        "measurements": report,
        **_objective(result, soft),
        "baseline": baseline,
        "beautification": {"applied": bool(changes), "budget_mm": _json_number(project.preferences.budget),
                           "changes": changes},
        "effective_weights": {level: float(weight) for level, weight in project.weights.items()},
        "thresholds_mm": {"normal_max": float(project.normal_max),
                          "severe_min": float(project.severe_min)},
        "review_ready": review_ready,
        "formal_output_allowed": False,
        "diagnostics": diagnostics,
    }


def _report_ready(report: list[dict]) -> bool:
    return all(row["decision"] in ("auto_proposed", "medium_eligible") for row in report)


def _objective(result: Fit, soft: list[tuple[Difference, Fraction]]) -> dict:
    total = sum((weight for _, weight in soft), Fraction())
    sse = result.weighted_sse
    mean_square = sse / total if total else Fraction()
    objective = {}
    try:
        float(sse)
        objective["weighted_sse_mm2"] = _json_number(sse)
    except OverflowError:
        objective["weighted_sse_mm2"] = None
        objective["exact_weighted_sse_mm2"] = str(sse)
    try:
        rms = sqrt(float(mean_square))
    except OverflowError:
        rms = float((Decimal(mean_square.numerator) / Decimal(mean_square.denominator)).sqrt())
    objective["weighted_rms_mm"] = rms if isfinite(rms) else None
    if not isfinite(rms):
        objective["exact_weighted_mean_square_mm2"] = str(mean_square)
    return objective


def _beautify(
    project: Project, baseline: Fit, geometry: dict, report: list[dict],
    hard: list[Difference], soft: list[tuple[Difference, Fraction]],
) -> tuple[Fit, dict, list[dict], list[dict]]:
    shape = project.shape
    if isinstance(shape, Layout):
        wall_ids = [wall.id for wall in shape.walls]
        wall_spans = shape.required_spans()[:len(wall_ids)]
    else:
        wall_ids = shape.walls
        spans = shape.required_spans()
        wall_spans = [spans[index] for index in (3, 2, 5, 0)]
    preferred_widths = [
        Preference(identifier, start, end, project.preferences.common_thicknesses)
        for identifier, (start, end, _) in zip(wall_ids, wall_spans)
    ]
    preferred_lengths = []
    visited = set()
    for equation, _ in soft:
        pair = (equation.start, equation.end)
        if pair not in visited:
            visited.add(pair)
            value = baseline.difference(*pair)
            if value is not None and value > 0:
                preferred_lengths.append(Preference(equation.label, *pair, tail_targets(value)))

    def acceptable(trial: Fit) -> bool:
        try:
            _, diagnostics = _geometry(project, trial)
        except (InvalidProject, OverflowError):
            return False
        if diagnostics:
            return False
        candidate_report = _measurement_report(project, trial)
        _apply_review_policy(project, trial, candidate_report, hard, soft, False)
        return _report_ready(candidate_report)

    preferred = select_preferences(
        project.coordinates(), hard, soft, baseline, preferred_widths, preferred_lengths,
        budget=project.preferences.budget, normal_max=project.normal_max,
        severe_min=project.severe_min, accept=acceptable,
    )
    if not preferred.equalities:
        return baseline, geometry, report, []
    adjustable = preferred.fit
    trial_geometry, _ = _geometry(project, adjustable)
    trial_report = _measurement_report(project, adjustable)
    _apply_review_policy(project, adjustable, trial_report, hard, soft, False)
    changes = [
        {"id": equal.label, "kind": "common_thickness" if equal.label.startswith("W") else "tail",
         "from_mm": _json_number(baseline.difference(equal.start, equal.end)),
         "to_mm": _json_number(equal.value)}
        for equal in preferred.equalities
    ]
    return adjustable, trial_geometry, trial_report, changes


def _needed_measurements(project: Project, result: Fit) -> list[dict]:
    spans = [(start, end, kind) for start, end, kind in project.shape.required_spans()
             if result.difference(start, end) is None]
    needed = [{"axis": start[1], "from": start[0], "to": end[0], "kind": kind}
              for start, end, kind in spans]
    if isinstance(project.shape, Layout):
        for suggestion in needed:
            if suggestion["kind"] == "offset":
                suggestion["order_confirmation_required"] = True
        covered = {result.group(variable) for start, end, _ in spans for variable in (start, end)}
        for variable in sorted(project.coordinates()):
            group = result.group(variable)
            if result.coordinate(variable) is not None or group in covered:
                continue
            covered.add(group)
            point, axis = variable
            needed.append({"axis": axis, "from": project.datum["point"], "to": point,
                           "kind": "offset", "order_confirmation_required": True})
    return needed


def _measurement_report(project: Project, result: Fit | None) -> list[dict]:
    report = []
    for item in project.measurements:
        candidate = _candidate(result, item)
        row = {
            **item.source,
            "source": item.source,
            "confidence": item.confidence,
            "weight": None if item.locked else _json_number(project.weights[item.confidence]),
        }
        if isinstance(project.shape, Layout):
            row["reference_faces"] = {
                "from": project.shape.face_refs(item.equation.start[0]),
                "to": project.shape.face_refs(item.equation.end[0]),
            }
        if candidate is None:
            row.update(candidate_mm=None, residual_mm=None, absolute_residual_mm=None,
                       severity="unresolved", decision="unresolved")
        else:
            residual = candidate - item.equation.value
            magnitude = abs(residual)
            severity = _severity(magnitude, project)
            displayed = _json_number(magnitude)
            row.update(candidate_mm=_json_number(candidate), residual_mm=_json_number(residual),
                       absolute_residual_mm=displayed, severity=severity,
                       decision="auto_proposed" if severity == "normal" else "manual_review")
            if _severity(Fraction(str(displayed)), project) != severity:
                row["exact_residual_mm"] = str(residual)
        report.append(row)
    return report


def _candidate(result: Fit | None, item: Measurement) -> Fraction | None:
    if result is None:
        return None
    return result.difference(item.equation.start, item.equation.end)


def _severity(magnitude: Fraction, project: Project) -> str:
    if magnitude <= project.normal_max:
        return "normal"
    if magnitude < project.severe_min:
        return "medium"
    return "severe"


def _severe_records(project: Project, result: Fit) -> set[str]:
    severe = set()
    for item in project.measurements:
        candidate = _candidate(result, item)
        if candidate is not None and abs(candidate - item.equation.value) >= project.severe_min:
            severe.add(item.equation.label)
    return severe


def _apply_review_policy(
    project: Project, adjusted: Fit, report: list[dict], hard: list[Difference],
    soft: list[tuple[Difference, Fraction]], incomplete: bool,
) -> None:
    severe = {row["id"] for row in report if row["severity"] == "severe"}
    for item, row in zip(project.measurements, report):
        if row["severity"] == "severe":
            row["reason"] = "Check the reference faces, transcription, missing measurements or topology."
            row["related_records"] = sorted(severe)
        if row["severity"] != "medium":
            continue
        if incomplete:
            row["reason"] = "The comparison requires valid and complete geometry."
            row["related_records"] = [row["id"]]
            continue
        comparison, eligible, reason, related = _compare(project, adjusted, item, hard, soft, severe)
        row["comparison"] = comparison
        row["reason"] = reason
        row["related_records"] = related
        if eligible:
            row["decision"] = "medium_eligible"


def _compare(
    project: Project, adjusted: Fit, item: Measurement, hard: list[Difference],
    soft: list[tuple[Difference, Fraction]], severe: set[str],
) -> tuple[dict, bool, str, list[str]]:
    equation = item.equation
    retained = fit(project.coordinates(), [*hard, equation], soft)
    comparison = {
        "retained_feasible": False,
        "retained_sse_mm2": None,
        "adjusted_sse_mm2": _json_number(adjusted.weighted_sse),
        "new_severe_records": [],
    }
    related = {equation.label}
    if isinstance(retained, Conflict):
        related.update(retained.records)
        return comparison, False, "Retaining this reading conflicts with a hard constraint.", sorted(related)
    try:
        _, problems = _geometry(project, retained)
    except (InvalidProject, OverflowError):
        return comparison, False, "Retaining this reading produces invalid geometry.", sorted(related)
    if problems:
        return comparison, False, "Retaining this reading produces invalid geometry.", sorted(related)
    comparison["retained_feasible"] = True
    comparison["retained_sse_mm2"] = _json_number(retained.weighted_sse)
    if comparison["retained_sse_mm2"] == comparison["adjusted_sse_mm2"]:
        comparison["exact_retained_sse_mm2"] = str(retained.weighted_sse)
        comparison["exact_adjusted_sse_mm2"] = str(adjusted.weighted_sse)
    new_severe = severe - _severe_records(project, retained)
    comparison["new_severe_records"] = sorted(new_severe)
    related.update(new_severe)
    if new_severe:
        return comparison, False, "Adjusting this reading would create another severe residual.", sorted(related)
    if adjusted.weighted_sse >= retained.weighted_sse:
        return comparison, False, "Adjusting does not improve the weighted objective.", sorted(related)
    return comparison, True, "Adjusting reduces the weighted objective without creating a severe residual.", sorted(related)


def _geometry(project: Project, result: Fit) -> tuple[dict, list[dict]]:
    shape = project.shape
    if not isinstance(shape, Layout):
        points, walls = _rectangle_geometry(project, result)
        return {"points": points, "walls": walls, "rooms": {}, "connections": [], "openings": {}}, []
    exact = {point: tuple(result.coordinate((point, axis)) for axis in AXES)
             for point in sorted(shape.point_ids())}
    diagnostics = validate_layout(exact, shape.walls, shape.rooms,
                                  min_wall_thickness=project.thickness_min,
                                  max_wall_thickness=project.thickness_max,
                                  confirmed_contacts={frozenset(item.outer_ends)
                                                      for item in shape.continuations
                                                      if item.outer_ends[0] != item.outer_ends[1]},
                                  step_edges=tuple(item.outer_ends for item in shape.continuations))
    points = {point: [_public_coordinate(value) for value in xy] for point, xy in exact.items()}
    walls = {}
    for wall in shape.walls:
        axis = "y" if wall.direction == "horizontal" else "x"
        thickness = result.difference((wall.inner[0], axis), (wall.outer[0], axis))
        walls[wall.id] = {"inner": list(wall.inner), "outer": list(wall.outer),
                          "direction": wall.direction, "outer_side": wall.outer_side,
                          "thickness_mm": None if thickness is None else _json_number(abs(thickness))}
    rooms = {room.id: {"boundary": list(room.boundary)} for room in shape.rooms}
    connections, connection_problems = _connections(shape, result)
    diagnostics.extend(connection_problems)
    openings, opening_problems = describe_openings(shape.openings, {wall.id: wall for wall in shape.walls}, result)
    diagnostics.extend(opening_problems)
    for record in openings.values():
        for field in ("width_mm", "depth_mm"):
            if record[field] is not None:
                record[field] = _json_number(record[field])
    return {"points": points, "walls": walls, "rooms": rooms, "connections": connections,
            "openings": openings}, diagnostics


def _connections(shape: Layout, result: Fit) -> tuple[list[dict], list[dict]]:
    by_id = {wall.id: wall for wall in shape.walls}
    connections = []
    diagnostics = []
    for item in shape.continuations:
        walls = [by_id[identifier] for identifier in item.walls]
        tangent, normal = ("x", "y") if walls[0].direction == "horizontal" else ("y", "x")
        inner_vectors = [
            result.difference((item.inner_join, tangent), (_other_end(wall.inner, item.inner_join), tangent))
            for wall in walls
        ]
        outer_vectors = [
            result.difference((outer, tangent), (_other_end(wall.outer, outer), tangent))
            for wall, outer in zip(walls, item.outer_ends)
        ]
        invalid_pair = (all(value is not None for value in inner_vectors)
                        and inner_vectors[0] * inner_vectors[1] >= 0)
        invalid_endpoint = any(inner is not None and outer is not None and inner * outer <= 0
                               for inner, outer in zip(inner_vectors, outer_vectors))
        if invalid_pair or invalid_endpoint:
            diagnostics.append({"code": "invalid_wall_continuation", "walls": list(item.walls),
                                "message": "The confirmed continuation must extend on both sides of its joint."})
        first, second = item.outer_ends
        step = result.difference((first, normal), (second, normal))
        connections.append({"walls": list(item.walls), "inner_join": item.inner_join,
                            "outer_ends": list(item.outer_ends),
                            "step": None if step is None else step != 0})
    return connections, diagnostics


def _other_end(face: tuple[str, ...], endpoint: str) -> str:
    return face[-1] if face[0] == endpoint else face[0]


def _rectangle_geometry(project: Project, result: Fit) -> tuple[dict, dict]:
    rectangle = project.shape
    points = {
        point: [_public_coordinate(result.coordinate((point, axis))) for axis in AXES]
        for point in sorted(rectangle.inner + rectangle.outer)
    }
    for start, end, kind in rectangle.required_spans():
        size = result.difference(start, end)
        if size is not None and size <= 0:
            raise InvalidProject(f"Rectangle requires a positive {kind} distance from {start[0]} to {end[0]}")
        axis = AXES.index(start[1])
        lower, upper = points[start[0]][axis], points[end[0]][axis]
        if lower is not None and upper is not None and lower >= upper:
            raise InvalidProject("Coordinate precision collapses a nonzero rectangle span")

    walls = {}
    for index, wall in enumerate(rectangle.walls):
        following = (index + 1) % 4
        inner = [rectangle.inner[index], rectangle.inner[following]]
        outer = [rectangle.outer[index], rectangle.outer[following]]
        axis = ("y", "x", "y", "x")[index]
        difference = result.difference((inner[0], axis), (outer[0], axis))
        if difference is not None:
            size = abs(difference)
            if ((project.thickness_min is not None and size < project.thickness_min)
                    or (project.thickness_max is not None and size > project.thickness_max)):
                raise InvalidProject(f"{wall} wall thickness is outside the configured range")
        walls[wall] = {"inner": inner, "outer": outer,
                       "thickness_mm": None if difference is None else _json_number(abs(difference))}
    return points, walls


def _public_coordinate(value: Fraction | None) -> int | float | None:
    if value is None:
        return None
    public_value = _json_number(value)
    if abs(Fraction(str(public_value)) - value) > Fraction("0.00000001"):
        raise InvalidProject("Coordinate magnitude exceeds the precision of the JSON output")
    return public_value


def _json_number(value: Fraction) -> int | float:
    if value.denominator == 1:
        return value.numerator
    return float(value)
