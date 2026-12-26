"""Exact weighted adjustment of directed coordinate differences."""

from dataclasses import dataclass
from fractions import Fraction
from heapq import heapify, heappop, heappush

from .constraints import Conflict, Coordinate, Difference, ORIGIN, components


@dataclass(frozen=True)
class Fit:
    """Positions are available only relative to a shared component reference."""

    _groups: dict[Coordinate, Coordinate]
    _positions: dict[Coordinate, Fraction]
    weighted_sse: Fraction

    def group(self, variable: Coordinate) -> Coordinate:
        """Return the canonical reference of the variable's identifiable group."""
        return self._groups[variable]

    def coordinate(self, variable: Coordinate) -> Fraction | None:
        """Return a datum-anchored coordinate, or None when it can translate."""
        return self.difference(ORIGIN, variable)

    def difference(self, start: Coordinate, end: Coordinate) -> Fraction | None:
        """Return the uniquely determined directed difference, if there is one."""
        if self.group(start) != self.group(end):
            return None
        return self._positions[end] - self._positions[start]


def fit(
    coordinates: set[Coordinate],
    hard: list[Difference],
    soft: list[tuple[Difference, Fraction]],
) -> Fit | Conflict:
    """Minimize weighted squared residuals subject to exact hard differences.

    Hard equalities reduce each coordinate to a translation and an exact offset.
    The soft rows determine relative translations within their connected groups.
    Each group's sparse Laplacian is positive definite after grounding one root.
    An arbitrary grounding in an unanchored group is used internally only.
    """
    coordinates = coordinates | {ORIGIN}
    soft = sorted(soft, key=lambda row: _equation_key(row[0]))
    hard = sorted(hard, key=_equation_key)
    for equation in [*hard, *(equation for equation, _ in soft)]:
        if equation.start not in coordinates or equation.end not in coordinates:
            raise ValueError(f"Equation {equation.label} references an unknown coordinate")

    reduction = components(coordinates, hard)
    if isinstance(reduction, Conflict):
        return reduction

    roots = set(reduction.roots.values())
    neighbors: dict[Coordinate, dict[Coordinate, Fraction]] = {
        root: {} for root in sorted(roots)
    }
    diagonal = dict.fromkeys(neighbors, Fraction())
    rhs = dict.fromkeys(neighbors, Fraction())
    for equation, weight in soft:
        if weight <= 0:
            raise ValueError(f"Equation {equation.label} must have a positive weight")
        start = reduction.roots[equation.start]
        end = reduction.roots[equation.end]
        if start == end:
            continue
        target = equation.value - (
            reduction.offsets[equation.end] - reduction.offsets[equation.start]
        )
        neighbors[start][end] = neighbors[start].get(end, Fraction()) - weight
        neighbors[end][start] = neighbors[start][end]
        diagonal[start] += weight
        diagonal[end] += weight
        rhs[start] -= weight * target
        rhs[end] += weight * target

    groups: dict[Coordinate, Coordinate] = {}
    translations: dict[Coordinate, Fraction] = {}
    for reference in neighbors:
        if reference in groups:
            continue
        members = []
        pending = [reference]
        groups[reference] = reference
        while pending:
            root = pending.pop()
            members.append(root)
            for neighbor in neighbors[root]:
                if neighbor not in groups:
                    groups[neighbor] = reference
                    pending.append(neighbor)
        translations[reference] = Fraction()
        translations.update(_grounded_solution(reference, members, neighbors, diagonal, rhs))

    positions = {
        variable: reduction.offsets[variable] + translations[root]
        for variable, root in reduction.roots.items()
    }
    weighted_sse = sum((
        weight * (positions[equation.end] - positions[equation.start] - equation.value) ** 2
        for equation, weight in soft
    ), Fraction())
    return Fit({variable: groups[root] for variable, root in reduction.roots.items()},
               positions, weighted_sse)


def _equation_key(equation: Difference) -> tuple:
    return equation.label, equation.start, equation.end, equation.value


def _grounded_solution(
    reference: Coordinate,
    members: list[Coordinate],
    neighbors: dict[Coordinate, dict[Coordinate, Fraction]],
    diagonal: dict[Coordinate, Fraction],
    rhs: dict[Coordinate, Fraction],
) -> dict[Coordinate, Fraction]:
    # Grounding sets the reference to zero, removing its row and column without
    # changing the reduced diagonal or right-hand side.
    matrix = {
        node: {other: weight for other, weight in neighbors[node].items() if other != reference}
        for node in members if node != reference
    }
    pivots = {node: diagonal[node] for node in matrix}
    targets = {node: rhs[node] for node in matrix}
    degrees = [(len(row), node) for node, row in matrix.items()]
    heapify(degrees)
    eliminated = []

    while matrix:
        degree, node = heappop(degrees)
        row = matrix.get(node)
        if row is None or len(row) != degree:
            continue
        del matrix[node]
        pivot = pivots.pop(node)
        target = targets.pop(node)
        eliminated.append((node, row, pivot, target))

        # Eliminate the variable via its symmetric Schur complement. Laplacian
        # off-diagonal entries stay negative, so fill never cancels to zero.
        connected = sorted(row)
        for index, left in enumerate(connected):
            factor = row[left] / pivot
            del matrix[left][node]
            pivots[left] -= factor * row[left]
            targets[left] -= factor * target
            for right in connected[index + 1:]:
                coupling = matrix[left].get(right, Fraction()) - factor * row[right]
                matrix[left][right] = coupling
                matrix[right][left] = coupling
        for other in connected:
            heappush(degrees, (len(matrix[other]), other))

    solved: dict[Coordinate, Fraction] = {}
    for node, row, pivot, target in reversed(eliminated):
        solved[node] = (target - sum(weight * solved[other] for other, weight in row.items())) / pivot
    return solved
