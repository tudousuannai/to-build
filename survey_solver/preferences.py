"""Choose reproducible dimension preferences inside the approved error envelope."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from fractions import Fraction

from .constraints import Coordinate, Difference
from .weighted import Fit, fit


@dataclass(frozen=True)
class Preference:
    label: str
    start: Coordinate
    end: Coordinate
    targets: tuple[Fraction, ...]

    def is_satisfied(self, candidate: Fit) -> bool:
        return candidate.difference(self.start, self.end) in self.targets


@dataclass(frozen=True)
class PreferenceResult:
    fit: Fit
    equalities: tuple[Difference, ...]


def tail_targets(value: Fraction) -> tuple[Fraction, ...]:
    """Return adjacent positive lengths ending in 0 or 5 mm."""
    if value <= 0:
        return ()
    lower = Fraction((value // 5) * 5)
    if lower == value:
        return (lower,)
    upper = lower + 5
    return (lower, upper) if lower else (upper,)


def select_preferences(
    coordinates: set[Coordinate],
    hard: list[Difference],
    soft: list[tuple[Difference, Fraction]],
    baseline: Fit,
    wall_preferences: Sequence[Preference],
    length_preferences: Sequence[Preference],
    *,
    budget: Fraction,
    normal_max: Fraction,
    severe_min: Fraction,
    accept: Callable[[Fit], bool],
) -> PreferenceResult:
    """Refit each preferred dimension while maintaining confirmed geometry.

    Wall goals precede tail goals. Within a goal, the legal solution with the
    lowest weighted SSE wins. Stable goal labels and numeric targets break
    ties. A target becomes a temporary equality only if it adds a preference.
    """
    current = baseline
    selected: list[Difference] = []
    previous_and_current: list[Preference] = []
    for phase in (wall_preferences, length_preferences):
        previous_and_current.extend(phase)
        for goal in sorted(phase, key=lambda goal: (goal.label, goal.start, goal.end)):
            if goal.is_satisfied(current) or current.difference(goal.start, goal.end) is None:
                continue
            applied = [item for item in previous_and_current if item.is_satisfied(current)]
            best = None
            for target in sorted(set(goal.targets)):
                if target <= 0:
                    continue
                equality = Difference(goal.start, goal.end, target, goal.label)
                candidate = fit(coordinates, [*hard, *selected, equality], soft)
                if not isinstance(candidate, Fit):
                    continue
                if best is not None and candidate.weighted_sse >= best[0].weighted_sse:
                    continue
                if not all(item.is_satisfied(candidate) for item in applied):
                    continue
                if not within_budget(baseline, candidate, soft, budget, normal_max, severe_min):
                    continue
                if accept(candidate):
                    best = candidate, equality
            if best is not None:
                current, equality = best
                selected.append(equality)
    return PreferenceResult(current, tuple(selected))


def within_budget(
    baseline: Fit,
    candidate: Fit,
    soft: Sequence[tuple[Difference, Fraction]],
    budget: Fraction,
    normal_max: Fraction,
    severe_min: Fraction,
) -> bool:
    """Check every residual and the weighted RMS against the same base fit."""
    for equation, _ in soft:
        original = baseline.difference(equation.start, equation.end)
        proposed = candidate.difference(equation.start, equation.end)
        if original is None or proposed is None:
            return False
        base_residual = abs(original - equation.value)
        candidate_residual = abs(proposed - equation.value)
        if candidate_residual - base_residual > budget:
            return False
        if _grade(candidate_residual, normal_max, severe_min) > _grade(
            base_residual, normal_max, severe_min
        ):
            return False
    total_weight = sum((weight for _, weight in soft), Fraction())
    return within_rms_budget(baseline.weighted_sse, candidate.weighted_sse, total_weight, budget)


def within_rms_budget(
    baseline_sse: Fraction,
    candidate_sse: Fraction,
    total_weight: Fraction,
    budget: Fraction,
) -> bool:
    """Compare the RMS increase without rounding either square root."""
    # Squaring sqrt(candidate/W) <= sqrt(baseline/W) + budget leaves a
    # nonnegative square-root term. Square only when the remaining left side
    # is positive. An empty soft objective has zero RMS before and after.
    delta = candidate_sse - baseline_sse - total_weight * budget ** 2
    return delta <= 0 or delta ** 2 <= 4 * budget ** 2 * total_weight * baseline_sse


def _grade(magnitude: Fraction, normal_max: Fraction, severe_min: Fraction) -> int:
    return int(magnitude > normal_max) + int(magnitude >= severe_min)
