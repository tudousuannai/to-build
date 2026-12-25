"""Exact equality constraints between confirmed coordinate references."""

from collections import defaultdict, deque
from dataclasses import dataclass
from fractions import Fraction

Coordinate = tuple[str, str]
ORIGIN: Coordinate = ("", "")


@dataclass(frozen=True)
class Difference:
    start: Coordinate
    end: Coordinate
    value: Fraction
    label: str


@dataclass(frozen=True)
class Conflict:
    records: tuple[str, ...]


@dataclass
class Components:
    offsets: dict[Coordinate, Fraction]
    roots: dict[Coordinate, Coordinate]


def components(
    coordinates: set[Coordinate], constraints: list[Difference]
) -> Components | Conflict:
    """Represent each coordinate as its component origin plus an exact offset."""
    links: dict[Coordinate, list[tuple[Coordinate, Fraction, str]]] = defaultdict(list)
    for edge in constraints:
        links[edge.start].append((edge.end, edge.value, edge.label))
        links[edge.end].append((edge.start, -edge.value, edge.label))

    roots: dict[Coordinate, Coordinate] = {}
    offsets: dict[Coordinate, Fraction] = {}
    parents: dict[Coordinate, tuple[Coordinate, str]] = {}

    for root in sorted(coordinates):
        if root in roots:
            continue
        roots[root] = root
        offsets[root] = Fraction()
        pending = deque([root])
        while pending:
            start = pending.popleft()
            for end, delta, label in links[start]:
                expected = offsets[start] + delta
                if end not in offsets:
                    offsets[end] = expected
                    roots[end] = root
                    parents[end] = start, label
                    pending.append(end)
                elif offsets[end] != expected:
                    return Conflict(_cycle_labels(start, end, label, parents))
    return Components(offsets, roots)


def _cycle_labels(
    start: Coordinate,
    end: Coordinate,
    label: str,
    parents: dict[Coordinate, tuple[Coordinate, str]],
) -> tuple[str, ...]:
    path: dict[Coordinate, list[str]] = {start: []}
    current = start
    while current in parents:
        parent, edge = parents[current]
        path[parent] = [*path[current], edge]
        current = parent
    other_path = [label]
    while end not in path:
        end, edge = parents[end]
        other_path.append(edge)
    return tuple(sorted(set(path[end] + other_path)))
