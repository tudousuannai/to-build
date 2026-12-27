"""Write and independently reread editable millimetre DXF previews."""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

WALL_LAYER = "SV_PREVIEW_WALL"
OPENING_LAYER = "SV_PREVIEW_OPENING"
STATUS_LAYER = "SV_PREVIEW_STATUS"
APP_ID = "SV_SOLVER"
PRECISION_MM = Fraction(1, 100_000_000)

Point = tuple[float, float]


class ExportError(ValueError):
    """The requested DXF could not be safely generated and validated."""


@dataclass(frozen=True)
class Edge:
    start: Point
    end: Point
    references: tuple[str, ...]


@dataclass(frozen=True)
class OpeningOutline:
    corners: tuple[Point, ...]
    references: tuple[str, ...]


def export_preview(candidate: dict, destination: Path) -> dict:
    """Publish a verified preview at a new path without replacing any file."""
    return _write_drawing(candidate, destination, preview=True)


def _write_drawing(candidate: dict, destination: Path, *, preview: bool, existing=None) -> dict:
    if candidate["status"] not in ("candidate", "underdetermined"):
        raise ExportError("DXF previews require a valid or partially determined candidate")
    if candidate.get("units") != "mm":
        raise ExportError("DXF export requires millimetre coordinates")
    if destination.suffix.lower() != ".dxf":
        raise ExportError("The DXF output path must end in .dxf")
    if os.path.lexists(destination):
        raise ExportError("The DXF output path already exists")
    try:
        import ezdxf
        from ezdxf import units
    except ImportError as error:
        raise ExportError("DXF export requires the local ezdxf package") from error

    edges, openings = _plan(candidate)
    if not edges and not openings:
        raise ExportError("No fully determined preview edges or openings are available")
    label = "SURVEY SOLVER PREVIEW - UNCONFIRMED"
    if candidate["status"] == "underdetermined":
        label += " - INCOMPLETE"
    elif not candidate.get("review_ready"):
        label += " - REVIEW REQUIRED"

    temporary = None
    try:
        drawing = existing if existing is not None else ezdxf.new("R2018", units=units.MM)
        drawing.header["$MEASUREMENT"] = 1
        if APP_ID not in drawing.appids:
            drawing.appids.new(APP_ID)
        wall_layer = WALL_LAYER if preview else "SV_WALL"
        opening_layer = OPENING_LAYER if preview else "SV_OPENING"
        for layer in (wall_layer, opening_layer):
            if layer not in drawing.layers:
                drawing.layers.new(layer, dxfattribs={"color": 5})
        modelspace = drawing.modelspace()
        for edge in edges:
            entity = modelspace.add_line(edge.start, edge.end, dxfattribs={"layer": wall_layer})
            _attach_references(entity, edge.references)
        for opening in openings:
            entity = modelspace.add_lwpolyline(
                opening.corners, format="xy", close=True, dxfattribs={"layer": opening_layer}
            )
            _attach_references(entity, opening.references)
        if not preview:
            _add_dimensions(drawing, candidate)
        if preview:
            drawing.layers.new(STATUS_LAYER, dxfattribs={"color": 2})
            insert = _cad_point((candidate["datum"]["x"], candidate["datum"]["y"]))
            modelspace.add_text(label, dxfattribs={"layer": STATUS_LAYER, "height": 50, "insert": insert})
        with NamedTemporaryFile(dir=destination.parent, suffix=".dxf", delete=False) as stream:
            temporary = Path(stream.name)
        drawing.saveas(temporary)
        if preview:
            _verify(ezdxf.readfile(temporary), edges, openings, label)
        else:
            _verify(ezdxf.readfile(temporary), edges, openings, None, candidate["measurements"],
                    allow_manual=existing is not None)
        if os.name == "nt":
            temporary.rename(destination)
        else:
            os.link(temporary, destination)
    except FileExistsError as error:
        raise ExportError("The DXF output path already exists") from error
    except (OSError, ezdxf.DXFError) as error:
        raise ExportError(f"DXF export failed: {error}") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {"kind": "preview" if preview else "drawing", "validation": "passed", "path": str(destination),
            "wall_edges": len(edges), "openings": len(openings), "dxf_version": "AC1032"}


def _plan(candidate: dict) -> tuple[list[Edge], list[OpeningOutline]]:
    points = {identifier: _cad_point(xy) if None not in xy else None
              for identifier, xy in candidate["points"].items()}
    edges = {}

    def add_edge(start_id: str, end_id: str, references: tuple[str, ...]) -> None:
        start, end = points[start_id], points[end_id]
        if start is None or end is None:
            return
        if (start[0] == end[0]) == (start[1] == end[1]):
            raise ExportError("A DXF wall edge has collapsed or is not orthogonal")
        key = tuple(sorted((start, end)))
        edges.setdefault(key, Edge(start, end, (*references, start_id, end_id)))

    for identifier, wall in candidate["walls"].items():
        for side in ("inner", "outer"):
            chain = wall[side]
            for start, end in zip(chain, chain[1:]):
                add_edge(start, end, (identifier, side))
    for item in candidate["connections"]:
        if item["step"]:
            add_edge(*item["outer_ends"], (*item["walls"], "step"))
    openings = []
    for identifier, item in candidate["openings"].items():
        corners = tuple(points[point] for point in item["corners"])
        if any(point is None for point in corners):
            continue
        if len(set(corners)) != 4:
            raise ExportError(f"{identifier} collapses in DXF coordinates")
        openings.append(OpeningOutline(corners, (identifier, item["wall"], *item["corners"])))
    return list(edges.values()), openings


def _cad_point(xy) -> Point:
    coordinates = []
    for value in xy:
        try:
            number = float(value)
            exact = Fraction(str(value))
            error = abs(Fraction.from_float(number) - exact)
        except (OverflowError, ValueError) as exception:
            raise ExportError("A solved coordinate cannot be represented in DXF") from exception
        if error > PRECISION_MM:
            raise ExportError("DXF number precision would change a solved coordinate")
        coordinates.append(number)
    return coordinates[0], coordinates[1]


def _attach_references(entity, references: tuple[str, ...]) -> None:
    entity.set_xdata(APP_ID, [(1000, reference) for reference in references])


def _add_dimensions(drawing, candidate: dict) -> None:
    if "SV_DIMENSION" not in drawing.layers:
        drawing.layers.new("SV_DIMENSION", dxfattribs={"color": 7})
    points = candidate["points"]
    limits = [min(xy[index] for xy in points.values()) for index in (0, 1)]
    offsets = [150, 150]
    for row in candidate["measurements"]:
        first, last = (_cad_point(points[row[key]]) for key in ("from", "to"))
        normal = 1 if row["axis"] == "x" else 0
        base = list(first)
        base[normal] = limits[normal] - offsets[normal]
        offsets[normal] += 120
        style = drawing.modelspace().add_linear_dim(
            base=base, p1=first, p2=last, angle=0 if normal else 90, text="<>",
            dxfattribs={"layer": "SV_DIMENSION"},
            override={"dimtxt": 35, "dimasz": 25, "dimdec": 4, "dimzin": 8, "dimgap": 10},
        )
        _attach_references(style.dimension, (row["id"],))
        style.render()


def _verify(drawing, edges: list[Edge], openings: list[OpeningOutline], label: str | None,
            readings=(), *, allow_manual=False) -> None:
    if drawing.dxfversion != "AC1032" or drawing.units != 4:
        raise ExportError("Saved DXF version or millimetre units differ from the candidate")
    auditor = drawing.audit()
    if auditor.errors or auditor.fixes:
        raise ExportError("Saved DXF needed repairs during validation")

    actual_edges = Counter()
    actual_openings = Counter()
    labels = []
    dimensions = {row["id"]: row for row in readings}
    for entity in drawing.modelspace():
        kind, layer = entity.dxftype(), entity.dxf.layer
        if allow_manual and not entity.has_xdata(APP_ID):
            if layer.upper().startswith("SV_PREVIEW"):
                raise ExportError("Unexpected preview entity in a managed drawing")
            continue
        if kind == "LINE" and layer == (WALL_LAYER if label else "SV_WALL"):
            start, end = entity.dxf.start, entity.dxf.end
            if start.z or end.z:
                raise ExportError("Saved wall line is outside the XY plane")
            references = tuple(tag.value for tag in entity.get_xdata(APP_ID))
            actual_edges[((start.x, start.y), (end.x, end.y), references)] += 1
        elif kind == "LWPOLYLINE" and layer == (OPENING_LAYER if label else "SV_OPENING"):
            if not entity.closed or any(any(point[2:]) for point in entity.get_points()):
                raise ExportError("Saved opening is not a straight closed rectangle")
            vertices = list(entity.vertices_in_wcs())
            if any(vertex.z for vertex in vertices):
                raise ExportError("Saved opening is outside the XY plane")
            references = tuple(tag.value for tag in entity.get_xdata(APP_ID))
            actual_openings[(tuple((vertex.x, vertex.y) for vertex in vertices), references)] += 1
        elif kind == "DIMENSION" and layer == "SV_DIMENSION" and not label:
            identifier, = (tag.value for tag in entity.get_xdata(APP_ID))
            row = dimensions.pop(identifier, None)
            if (not row or entity.dxf.text != "<>" or
                    abs(abs(entity.get_measurement()) - row["candidate_mm"]) > float(PRECISION_MM)):
                raise ExportError("Saved dimension does not match the measured geometry")
        elif kind == "TEXT" and layer == STATUS_LAYER:
            labels.append(entity.dxf.text)
        else:
            raise ExportError("Saved DXF contains an unexpected modelspace entity")

    expected_edges = Counter((item.start, item.end, item.references) for item in edges)
    expected_openings = Counter((item.corners, item.references) for item in openings)
    if dimensions or actual_edges != expected_edges or actual_openings != expected_openings or labels != ([label] if label else []):
        raise ExportError("Saved DXF geometry, identifiers or preview label differ from the candidate")
