"""Translate explicitly reviewed CAD topology into a solver layout."""

from copy import deepcopy
from fractions import Fraction
from itertools import pairwise

from .model import Project


def _record_decisions(report, vertices, segments, decisions):
    tolerance = Fraction(str(report["repair_tolerance_mm"]))
    moved, seen = set(), set()
    for item in decisions:
        index, decision = item["suggestion"], item["decision"]
        if type(index) is not int or not 1 <= index <= len(report["suggestions"]) or index in seen:
            raise ValueError("Choose each review suggestion at most once by its one-based number")
        seen.add(index)
        if decision == "reject":
            continue
        suggestion = report["suggestions"][index - 1]
        if decision != "accept" or suggestion["code"] != "close_gap" or "point" not in suggestion:
            raise ValueError("Only an explicit gap with a proposed junction can be applied")
        target = suggestion["point"]
        incident = [segments[key]["vertices"] for key in suggestion["segments"]]
        chosen = item["endpoints"]
        if (not isinstance(chosen, list) or len(chosen) != len(incident) or
                len(set(chosen)) != len(chosen) or
                any(vertex not in edge or vertex in moved for vertex, edge in zip(chosen, incident))):
            raise ValueError("Choose one untouched endpoint per affected segment in report order")
        for vertex in chosen:
            start = vertices[vertex]
            delta = [Fraction(str(a)) - Fraction(str(b)) for a, b in zip(start, target)]
            if sum(component**2 for component in delta) > tolerance**2:
                raise ValueError("Approved endpoint displacement exceeds the review tolerance")
            vertices[vertex] = target
            moved.add(vertex)
    for segment in segments.values():
        first, second = segment["vertices"]
        if moved.intersection((first, second)):
            axis = segment["axis"]
            if axis is None or vertices[first] == vertices[second]:
                raise ValueError("Approved repair collapses or alters an unsupported segment")
            normal = 1 if axis == "x" else 0
            if vertices[first][normal] != vertices[second][normal]:
                raise ValueError("Approved repair would make a connected segment diagonal")


def confirmed_layout(report: dict, plan: dict, measurements: list) -> dict:
    """Bind reviewed source vertices to explicitly named walls, rooms and openings."""
    try:
        return _build_layout(report, plan, measurements)
    except (KeyError, TypeError, IndexError, AttributeError) as error:
        raise ValueError("Malformed CAD layout confirmation") from error


def _build_layout(report, plan, measurements):
    vertices = dict(report["vertices"])
    segments = {segment["id"]: segment for segment in report["segments"]}
    decisions = plan.get("repairs", [])
    _record_decisions(report, vertices, segments, decisions)
    references = plan["cad_points"]
    by_vertex = {}
    sketch = {}
    for identifier, group in references.items():
        if not isinstance(group, list) or not group:
            raise ValueError("Each solver point requires explicit source vertex references")
        coordinate = vertices[group[0]]
        for vertex in group:
            if vertex in by_vertex or vertices[vertex] != coordinate:
                raise ValueError("Point mapping reuses a vertex or joins an unconfirmed gap")
            by_vertex[vertex] = identifier
        sketch[identifier] = coordinate
    layout = plan["layout"]
    source_edges = {}
    for segment in segments.values():
        first, second = (by_vertex.get(vertex) for vertex in segment["vertices"])
        if first is not None and second is not None:
            source_edges.setdefault(frozenset((first, second)), []).append(segment)
    used_edges = {}
    for wall in layout["walls"]:
        axis = {"horizontal": "x", "vertical": "y"}[wall["direction"]]
        for face in ("inner", "outer"):
            for first, second in pairwise(wall[face]):
                edge = frozenset((first, second))
                sources = source_edges.get(edge, [])
                if len(sources) != 1 or sources[0]["axis"] != axis:
                    raise ValueError(f"Wall {wall['id']} face has an unverified or ambiguous CAD edge")
                used_edges[f"{wall['id']}:{face}:{first}:{second}"] = sources[0]["id"]
    opening_sources = plan.get("cad_openings", {})
    observed_openings = {opening["handle"]: opening["vertices"]
                         for opening in report["opening_candidates"]}
    for opening in layout.get("openings", []):
        source = opening_sources[opening["id"]]
        if {by_vertex.get(vertex) for vertex in observed_openings[source]} != set(opening["corners"]):
            raise ValueError(f"Opening {opening['id']} must match a reviewed CAD rectangle")
    project = {
        "units": "mm", "datum": plan["datum"], "layout": layout, "sketch": sketch,
        "measurements": measurements, "config": plan.get("config", {}),
        "cad_topology": {"cad_points": references, "wall_edges": used_edges,
                         "cad_openings": opening_sources, "repair_decisions": decisions},
    }
    Project.parse(project)
    return deepcopy(project)
