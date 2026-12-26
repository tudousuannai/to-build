"""Validate solved orthogonal geometry against its confirmed face topology."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations

Point = tuple[Fraction, Fraction]
PointMap = Mapping[str, tuple[Fraction | None, Fraction | None]]


@dataclass(frozen=True)
class Wall:
    id: str
    inner: tuple[str, ...]
    outer: tuple[str, ...]
    direction: str
    outer_side: str


@dataclass(frozen=True)
class Room:
    id: str
    boundary: tuple[str, ...]


@dataclass(frozen=True)
class _Segment:
    start: Point
    end: Point
    axis: int

    @property
    def interval(self) -> tuple[Fraction, Fraction]:
        return min(self.start[self.axis], self.end[self.axis]), max(
            self.start[self.axis], self.end[self.axis]
        )

    @property
    def normal(self) -> Fraction:
        return self.start[1 - self.axis]


@dataclass(frozen=True)
class _FaceEdge:
    wall: str
    references: tuple[str, str]
    material_positive: bool
    segment: _Segment | None


def validate_layout(
    points: PointMap,
    walls: Sequence[Wall],
    rooms: Sequence[Room],
    *,
    min_wall_thickness: Fraction | None = None,
    max_wall_thickness: Fraction | None = None,
    confirmed_contacts: set[frozenset[str]] | None = None,
    step_edges: tuple[tuple[str, str], ...] = (),
) -> list[dict]:
    """Find exact geometric violations without inventing anchors or connections.

    A contact requires a shared vertex ID or a confirmed pair of coincident
    endpoint IDs. A T-junction is split on the host face, and a room boundary
    references the same split segments. Unknown coordinates defer predicates.
    """
    diagnostics: list[dict] = []
    faces: dict[frozenset[str], list[_FaceEdge]] = defaultdict(list)
    strips: dict[str, tuple[Point, ...]] = {}
    known = {key: (x, y) for key, (x, y) in points.items() if x is not None and y is not None}
    contacts = set()
    for pair in confirmed_contacts or ():
        if len(pair) == 2 and pair <= known.keys():
            first, second = pair
            if known[first] == known[second]:
                contacts.add(pair)
    for wall in sorted(walls, key=lambda wall: wall.id):
        strip = _wall(wall, points, known, faces, diagnostics,
                      min_wall_thickness, max_wall_thickness)
        if strip:
            strips[wall.id] = strip
    _wall_intersections(faces, strips, contacts, diagnostics)
    _step_intersections(step_edges, known, faces, contacts, diagnostics)
    can_trace_faces = not diagnostics and all(edge_id in known for edge in faces for edge_id in edge)

    polygons = {}
    for room in sorted(rooms, key=lambda room: room.id):
        polygon = _room(room, known, faces, diagnostics)
        if polygon:
            polygons[room.id] = polygon
    for (first, polygon), (second, other) in combinations(polygons.items(), 2):
        if _rooms_overlap(polygon, other):
            diagnostics.append(_issue("room_overlap", "Room interiors overlap.", rooms=[first, second]))
    if can_trace_faces and len(polygons) == len(rooms):
        diagnostics.extend(_unexpected_spaces(known, faces, rooms, contacts))
    return diagnostics


def _issue(code: str, message: str, **references: object) -> dict:
    return {"code": code, "message": message, **references}


def _pairs(items):
    return zip(items, items[1:] + items[:1])


def _make_segment(start: Point, end: Point) -> _Segment | None:
    if start[0] != end[0] and start[1] == end[1]:
        return _Segment(start, end, 0)
    if start[1] != end[1] and start[0] == end[0]:
        return _Segment(start, end, 1)
    return None


def _wall(wall, points, known, faces, diagnostics, minimum, maximum):
    along = 0 if wall.direction == "horizontal" else 1
    normal = 1 - along
    outer_positive = wall.outer_side == "positive"
    ends = []
    valid = True
    for name, references, material in (("inner", wall.inner, outer_positive),
                                        ("outer", wall.outer, not outer_positive)):
        deltas = []
        for start, end in zip(references, references[1:]):
            segment = None
            if start in known and end in known:
                segment = _make_segment(known[start], known[end])
                if segment is None or segment.axis != along:
                    zero = known[start] == known[end]
                    diagnostics.append(_issue(
                        "zero_length" if zero else "nonorthogonal_geometry",
                        "A wall face segment has zero length." if zero else
                        "A wall face conflicts with its confirmed orthogonal direction.",
                        walls=[wall.id], face=name, points=[start, end],
                    ))
                    valid = False
                    segment = None
                else:
                    deltas.append(segment.end[along] - segment.start[along])
            faces[frozenset((start, end))].append(_FaceEdge(wall.id, (start, end), material, segment))
        if deltas and any((delta > 0) != (deltas[0] > 0) for delta in deltas):
            diagnostics.append(_issue("invalid_wall_face", "A wall face doubles back over itself.",
                                      walls=[wall.id], face=name, points=list(references)))
            valid = False
        ends.append((references[0], references[-1]))

    inside = points[wall.inner[0]][normal]
    outside = points[wall.outer[0]][normal]
    if inside is not None and outside is not None:
        thickness = outside - inside if outer_positive else inside - outside
        if thickness <= 0 or (minimum is not None and thickness < minimum) or (
            maximum is not None and thickness > maximum
        ):
            diagnostics.append(_issue("invalid_wall_thickness",
                                      "Wall faces are on the wrong side, coincide, or have thickness outside the configured range.",
                                      walls=[wall.id], points=[wall.inner[0], wall.outer[0]]))
            valid = False
    if not valid or not all(point in known for face in ends for point in face):
        return None
    inner, outer = (sorted((known[start], known[end]), key=lambda point: point[along])
                    for start, end in ends)
    return inner[0], inner[1], outer[1], outer[0]


def _intersection(first: _Segment, second: _Segment) -> str | None:
    low, high = first.interval
    other_low, other_high = second.interval
    if first.axis == second.axis:
        if first.normal != second.normal:
            return None
        start = max(low, other_low)
        end = min(high, other_high)
        if start < end:
            return "overlap"
        return "point" if start == end else None
    if low <= second.normal <= high and other_low <= first.normal <= other_high:
        return "point"
    return None


def _wall_intersections(faces, strips, contacts, diagnostics):
    complete = [face for edges in faces.values() for face in edges if face.segment is not None]
    for first, second in combinations(complete, 2):
        intersection = _intersection(first.segment, second.segment)
        if intersection is None:
            continue
        shared = set(first.references).intersection(second.references)
        if intersection == "point" and _confirmed_touch(first.references, second.references, contacts):
            continue
        if (intersection == "overlap" and len(shared) == 2 and first.wall != second.wall
                and first.material_positive != second.material_positive):
            continue
        references = {"walls": sorted({first.wall, second.wall}),
                      "points": sorted(set(first.references).union(second.references))}
        if intersection == "overlap":
            diagnostics.append(_issue("wall_face_overlap", "Wall faces overlap without a compatible shared edge.", **references))
        else:
            diagnostics.append(_issue("unconfirmed_wall_intersection",
                                      "Wall faces meet without a shared vertex at the intersection.", **references))
    for (first, strip), (second, other) in combinations(strips.items(), 2):
        if _strips_overlap(strip, other):
            diagnostics.append(_issue("wall_overlap", "Wall material interiors overlap.", walls=[first, second]))


def _confirmed_touch(first, second, contacts):
    return any(left == right or frozenset((left, right)) in contacts
               for left in first for right in second)


def _step_intersections(step_edges, known, faces, contacts, diagnostics):
    visible = []
    for start, end in sorted(step_edges):
        if start not in known or end not in known or known[start] == known[end]:
            continue
        segment = _make_segment(known[start], known[end])
        if segment is None:
            diagnostics.append(_issue("invalid_wall_continuation", "A wall thickness step must be orthogonal.",
                                      points=[start, end]))
            continue
        visible.append(((start, end), segment))
    for references, step in visible:
        for entries in faces.values():
            for face in entries:
                if face.segment is None:
                    continue
                intersection = _intersection(step, face.segment)
                if intersection == "overlap" or (intersection == "point" and not _confirmed_touch(
                    references, face.references, contacts
                )):
                    diagnostics.append(_issue("invalid_wall_step_intersection",
                                              "A thickness step intersects a wall face outside a confirmed endpoint.",
                                              step=list(references), points=list(face.references), walls=[face.wall]))
    for (first_refs, first), (second_refs, second) in combinations(visible, 2):
        intersection = _intersection(first, second)
        if intersection == "overlap" or (intersection == "point" and not _confirmed_touch(
            first_refs, second_refs, contacts
        )):
            diagnostics.append(_issue("invalid_wall_step_intersection",
                                      "Thickness steps intersect outside a confirmed endpoint.",
                                      step=list(first_refs), points=list(second_refs)))


def _strips_overlap(first, second):
    # A wall strip is a convex quadrilateral between its two confirmed faces.
    # A separating axis through touching slabs distinguishes contact from area.
    for start, end in (*_pairs(first), *_pairs(second)):
        dx, dy = end[0] - start[0], end[1] - start[1]
        if not dx and not dy:
            continue
        one = [dx * y - dy * x for x, y in first]
        two = [dx * y - dy * x for x, y in second]
        if max(one) <= min(two) or max(two) <= min(one):
            return False
    return True


def _twice_area(polygon):
    return sum(x * other_y - y * other_x for (x, y), (other_x, other_y) in _pairs(polygon))


def _left_is_positive(start, end):
    return end[0] > start[0] if start[1] == end[1] else end[1] < start[1]


def _room(room, known, faces, diagnostics):
    boundary_keys = set()
    valid = True
    for start, end in _pairs(room.boundary):
        edge = frozenset((start, end))
        boundary_keys.add(edge)
        face_edges = faces.get(edge)
        if not face_edges:
            diagnostics.append(_issue("unclosed_room", "A room boundary does not follow a confirmed wall face.",
                                      rooms=[room.id], points=[start, end]))
            valid = False
        elif start in known and end in known:
            interior_side = _left_is_positive(known[start], known[end])
            if any(face.material_positive == interior_side for face in face_edges):
                diagnostics.append(_issue("invalid_room_boundary", "The room interior is on the material side of a wall face.",
                                          rooms=[room.id], points=[start, end],
                                          walls=sorted({face.wall for face in face_edges})))
                valid = False
    if not all(point in known for point in room.boundary):
        return None
    polygon = tuple(known[point] for point in room.boundary)
    sides = [_make_segment(start, end) for start, end in _pairs(polygon)]
    if any(side is None for side in sides) or _twice_area(polygon) <= 0:
        diagnostics.append(_issue("invalid_room_boundary", "Room boundary must have nonzero orthogonal sides and run counterclockwise.",
                                  rooms=[room.id], points=list(room.boundary)))
        return None
    for first, second in combinations(range(len(sides)), 2):
        intersection = _intersection(sides[first], sides[second])
        adjacent = second == first + 1 or (first == 0 and second == len(sides) - 1)
        if intersection and (not adjacent or intersection == "overlap"):
            diagnostics.append(_issue("invalid_room_boundary", "Room boundary intersects itself.",
                                      rooms=[room.id], points=list(room.boundary)))
            return None
    for key, face_edges in faces.items():
        if key in boundary_keys or face_edges[0].segment is None:
            continue
        segment = face_edges[0].segment
        midpoint = tuple(Fraction(a + b) / 2 for a, b in zip(segment.start, segment.end))
        if _inside(midpoint, sides):
            diagnostics.append(_issue("wall_inside_room", "An unrelated wall face is inside the expected clear room.",
                                      rooms=[room.id], points=sorted(key),
                                      walls=sorted({face.wall for face in face_edges})))
    return polygon if valid else None


def _inside(point, sides):
    x, y = point
    crossings = 0
    for side in sides:
        lower, upper = side.interval
        if point[1 - side.axis] == side.normal and lower <= point[side.axis] <= upper:
            return False
        if side.axis == 1 and x < side.normal and lower <= y < upper:
            crossings += 1
    return bool(crossings % 2)


def _rooms_overlap(first, second):
    # Between consecutive X vertices of both orthogonal loops, the intervals
    # of each vertical section are constant. Touching intervals have no area.
    breakpoints = sorted({x for x, _ in (*first, *second)})
    for left, right in zip(breakpoints, breakpoints[1:]):
        x = Fraction(left + right) / 2
        one = _section(first, x)
        two = _section(second, x)
        if any(max(a, c) < min(b, d) for a, b in one for c, d in two):
            return True
    return False


def _section(polygon, x):
    levels = sorted(y for (a, y), (b, _) in _pairs(polygon) if min(a, b) < x < max(a, b))
    return list(zip(levels[::2], levels[1::2]))


def _direction(start, end):
    if start[1] == end[1]:
        return 0 if end[0] > start[0] else 2
    return 1 if end[1] > start[1] else 3


def _contact_aliases(contacts):
    # Collapse verified coincidence solely while traversing the planar graph.
    # Each pair still retains its separate P IDs in the geometry and report.
    parents = {}

    def representative(vertex):
        while vertex in parents:
            vertex = parents[vertex]
        return vertex

    for first, second in sorted(tuple(sorted(pair)) for pair in contacts):
        low, high = sorted((representative(first), representative(second)))
        if low != high:
            parents[high] = low
    return {point: representative(point) for point in parents}


def _unexpected_spaces(known, faces, rooms, contacts):
    aliases = _contact_aliases(contacts)
    topology = defaultdict(list)
    for key, edges in faces.items():
        topology[frozenset(aliases.get(point, point) for point in key)].extend(edges)
    neighbors = defaultdict(list)
    for key in topology:
        start, end = sorted(key)
        neighbors[start].append(end)
        neighbors[end].append(start)
    for start, ends in neighbors.items():
        ends.sort(key=lambda end: _direction(known[start], known[end]))
    declared = {frozenset(_pairs(tuple(aliases.get(point, point) for point in room.boundary)))
                for room in rooms}
    visited = set()
    diagnostics = []
    for start in sorted(neighbors):
        for end in neighbors[start]:
            current = (start, end)
            if current in visited:
                continue
            cycle = []
            while current not in visited:
                visited.add(current)
                cycle.append(current)
                previous, vertex = current
                choices = neighbors[vertex]
                next_vertex = choices[(choices.index(previous) - 1) % len(choices)]
                current = vertex, next_vertex
            if frozenset(cycle) in declared or _twice_area(tuple(known[vertex] for vertex, _ in cycle)) <= 0:
                continue
            if all(not any(edge.material_positive == _left_is_positive(known[a], known[b])
                           for edge in topology[frozenset((a, b))]) for a, b in cycle):
                boundary_faces = [edge for a, b in cycle for edge in topology[frozenset((a, b))]]
                diagnostics.append(_issue("unexpected_space", "Wall faces enclose a space without a declared room.",
                                          points=sorted({point for edge in boundary_faces for point in edge.references}),
                                          walls=sorted({edge.wall for edge in boundary_faces})))
    return diagnostics
