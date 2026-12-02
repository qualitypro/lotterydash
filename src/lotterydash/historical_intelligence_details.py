"""Immutable analytical snapshots and chart drill-down contracts.

Historical frequencies are descriptive, not predictive.
No Qt, database, printing or ticket-purchase dependencies.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from itertools import permutations
from math import fsum

from lotterydash.historical_intelligence import (
    HistoricalObservation,
    IntelligenceFilter,
    IntelligenceResult,
    MatchMode,
    analyze,
    observation_weight,
)


@dataclass(frozen=True, slots=True)
class Comparison:

    label: str
    count: int
    weighted_count: float
    denominator_count: int
    denominator_weight: float

    @property
    def share(self):

        return (
            self.weighted_count
            / self.denominator_weight
            if self.denominator_weight > 0
            else 0.0
        )

    @property
    def raw_share(self):

        return (
            self.count / self.denominator_count
            if self.denominator_count > 0
            else 0.0
        )


@dataclass(frozen=True, slots=True)
class Occurrence:

    draw_date: date
    session: str
    combination: str
    fireball: int | None
    weight: float
    matching_positions: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class CombinationDetails:

    combination: str
    match_mode: MatchMode

    frequency: Comparison
    exact_frequency: Comparison
    box_frequency: Comparison

    annual: tuple[Comparison, ...]
    sessions: tuple[Comparison, ...]
    permutations: tuple[Comparison, ...]

    occurrences: tuple[Occurrence, ...]


@dataclass(frozen=True, slots=True)
class DigitDetails:

    digit: int

    frequency: Comparison

    annual: tuple[Comparison, ...]
    sessions: tuple[Comparison, ...]
    positions: tuple[Comparison, ...]

    occurrences: tuple[Occurrence, ...]


@dataclass(frozen=True, slots=True)
class PositionHeatmap:

    positions: tuple[int, ...]
    digits: tuple[int, ...]
    cells: tuple[tuple[Comparison, ...], ...]


def _combination_label(value):

    if (
        not isinstance(value, str)
        or len(value) != 3
        or any(c not in "0123456789" for c in value)
    ):

        raise ValueError(
            "Expected exactly three decimal digits"
        )

    return value


def _digit_value(value):

    if type(value) is not int or not 0 <= value <= 9:

        raise ValueError(
            "Expected decimal digit 0 through 9"
        )

    return value


def _comparison(label, rows, matches, units=1):

    numerator = []
    denominator = []

    count = 0
    denominator_count = 0

    for observation, weight in rows:

        available = (
            units(observation)
            if callable(units)
            else units
        )

        matched = matches(observation)

        if not 0 <= matched <= available:

            raise ValueError(
                "Invalid comparison numerator"
            )

        count += matched
        denominator_count += available

        numerator.append(weight * matched)
        denominator.append(weight * available)

    return Comparison(
        label=str(label),
        count=count,
        weighted_count=fsum(numerator),
        denominator_count=denominator_count,
        denominator_weight=fsum(denominator),
    )


@dataclass(frozen=True, slots=True, init=False)
class IntelligenceSnapshot:

    filters: IntelligenceFilter

    observations: tuple[HistoricalObservation, ...]

    summary: IntelligenceResult

    weighted_rows: tuple[
        tuple[HistoricalObservation, float], ...
    ]

    def __init__(self, observations, filters):

        observations = tuple(observations)

        # The accepted engine validates all input identities.
        summary = analyze(observations, filters)

        selected = tuple(sorted(
            (
                row for row in observations
                if filters.includes(row)
            ),
            key=lambda row: (
                row.draw_date,
                row.session == "evening",
            ),
            reverse=True,
        ))

        weighted_rows = tuple(
            (
                row,
                observation_weight(row, filters),
            )
            for row in selected
        )

        object.__setattr__(
            self, "filters", filters
        )

        object.__setattr__(
            self, "observations", selected
        )

        object.__setattr__(
            self, "summary", summary
        )

        object.__setattr__(
            self, "weighted_rows", weighted_rows
        )

    def _years(self):

        if not self.observations:

            return ()

        first = min(
            row.draw_date.year
            for row in self.observations
        )

        last = max(
            row.draw_date.year
            for row in self.observations
        )

        return tuple(range(first, last + 1))

    def _annual(self, matches, units=1):

        grouped = defaultdict(list)

        for row, weight in self.weighted_rows:

            grouped[row.draw_date.year].append(
                (row, weight)
            )

        return tuple(
            _comparison(
                year,
                grouped[year],
                matches,
                units,
            )
            for year in self._years()
        )

    def _sessions(self, matches, units=1):

        return tuple(
            _comparison(
                session,
                (
                    (row, weight)
                    for row, weight in self.weighted_rows
                    if row.session == session
                ),
                matches,
                units,
            )
            for session in ("midday", "evening")
        )

    def combination_details(self, combination):

        combination = _combination_label(combination)

        canonical = "".join(sorted(combination))

        def exact(row):

            return int(
                row.combination == combination
            )

        def box(row):

            return int(
                "".join(sorted(row.combination))
                == canonical
            )

        mode = self.filters.match_mode

        matches = (
            box if mode is MatchMode.BOX
            else exact
        )

        label = (
            canonical if mode is MatchMode.BOX
            else combination
        )

        variants = sorted({
            "".join(p)
            for p in permutations(combination)
        })

        exact_frequency = _comparison(
            combination,
            self.weighted_rows,
            exact,
        )

        box_frequency = _comparison(
            canonical,
            self.weighted_rows,
            box,
        )

        box_rows = tuple(
            (row, weight)
            for row, weight in self.weighted_rows
            if box(row)
        )

        permutation_rows = tuple(
            _comparison(
                variant,
                box_rows,
                lambda row, v=variant:
                    int(row.combination == v),
            )
            for variant in variants
        )

        occurrences = tuple(
            Occurrence(
                draw_date=row.draw_date,
                session=row.session,
                combination=row.combination,
                fireball=row.fireball,
                weight=weight,
            )
            for row, weight in self.weighted_rows
            if matches(row)
        )

        return CombinationDetails(
            combination=label,
            match_mode=mode,
            frequency=(
                box_frequency
                if mode is MatchMode.BOX
                else exact_frequency
            ),
            exact_frequency=exact_frequency,
            box_frequency=box_frequency,
            annual=self._annual(matches),
            sessions=self._sessions(matches),
            permutations=permutation_rows,
            occurrences=occurrences,
        )

    def digit_details(self, digit):

        digit = _digit_value(digit)

        selected_positions = self.filters.positions

        def matching_positions(row):

            return tuple(
                position
                for position in selected_positions
                if row.digits[position - 1] == digit
            )

        def matches(row):

            return len(matching_positions(row))

        units = len(selected_positions)

        positions = tuple(
            _comparison(
                position,
                self.weighted_rows,
                lambda row, p=position:
                    int(row.digits[p - 1] == digit),
            )
            for position in (1, 2, 3)
        )

        occurrences = tuple(
            Occurrence(
                draw_date=row.draw_date,
                session=row.session,
                combination=row.combination,
                fireball=row.fireball,
                weight=weight,
                matching_positions=matching_positions(row),
            )
            for row, weight in self.weighted_rows
            if matches(row)
        )

        return DigitDetails(
            digit=digit,
            frequency=_comparison(
                digit,
                self.weighted_rows,
                matches,
                units,
            ),
            annual=self._annual(matches, units),
            sessions=self._sessions(matches, units),
            positions=positions,
            occurrences=occurrences,
        )

    def position_heatmap(self):

        cells = tuple(
            tuple(
                _comparison(
                    digit,
                    self.weighted_rows,
                    lambda row, p=position, d=digit:
                        int(row.digits[p - 1] == d),
                )
                for digit in range(10)
            )
            for position in (1, 2, 3)
        )

        return PositionHeatmap(
            positions=(1, 2, 3),
            digits=tuple(range(10)),
            cells=cells,
        )

    def ranked_digits(self):

        return self.summary.ranked_digits


def load_snapshot(repository, filters):

    """Load exactly one repository snapshot.

    Subsequent drill-down operations use immutable local data
    and never query the repository again.
    """

    observations = repository.load_observations(
        filters
    )

    return IntelligenceSnapshot(
        observations, filters
    )
