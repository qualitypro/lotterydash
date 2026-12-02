"""Pure historical frequency analysis.

No database, Qt, printing or ticket-purchase dependencies.
Historical frequencies are descriptive, not predictive.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from enum import Enum
from math import fsum, isfinite


class WeightingMode(str, Enum):
    UNWEIGHTED = "unweighted"
    RECENCY = "recency"


class MatchMode(str, Enum):
    EXACT = "exact"
    BOX = "box"


@dataclass(frozen=True, slots=True)
class HistoricalObservation:

    draw_date: date
    session: str
    digits: tuple[int, ...]
    fireball: int | None = None

    def __post_init__(self):

        if type(self.draw_date) is not date:
            raise ValueError("Invalid drawing date")

        if self.session not in ("midday", "evening"):
            raise ValueError("Invalid drawing session")

        if (
            not isinstance(self.digits, tuple)
            or len(self.digits) != 3
            or any(
                type(n) is not int or not 0 <= n <= 9
                for n in self.digits
            )
        ):
            raise ValueError("Expected three decimal digits")

        if self.fireball is not None and (
            type(self.fireball) is not int
            or not 0 <= self.fireball <= 9
        ):
            raise ValueError("Invalid Fireball digit")

    @property
    def key(self):

        return self.draw_date, self.session

    @property
    def combination(self):

        return "".join(str(n) for n in self.digits)


@dataclass(frozen=True, slots=True)
class IntelligenceFilter:

    as_of: date
    month: int | None = None
    day: int | None = None
    year_from: int | None = None
    year_until: int | None = None

    sessions: tuple[str, ...] = (
        "midday", "evening"
    )

    positions: tuple[int, ...] = (1, 2, 3)

    weighting: WeightingMode = WeightingMode.RECENCY

    half_life_years: float = 10.0

    match_mode: MatchMode = MatchMode.EXACT

    def __post_init__(self):

        if type(self.as_of) is not date:
            raise ValueError("Invalid reference date")

        if self.month is not None and (
            type(self.month) is not int
            or not 1 <= self.month <= 12
        ):
            raise ValueError("Invalid calendar month")

        if self.day is not None and (
            type(self.day) is not int
            or not 1 <= self.day <= 31
        ):
            raise ValueError("Invalid calendar day")

        if self.month is not None and self.day is not None:
            # Leap year permits February 29.
            date(2000, self.month, self.day)

        for year in (self.year_from, self.year_until):

            if year is not None and (
                type(year) is not int
                or not 1 <= year <= 9999
            ):
                raise ValueError("Invalid year boundary")

        if (
            self.year_from is not None
            and self.year_until is not None
            and self.year_from > self.year_until
        ):
            raise ValueError("Reversed year range")

        if (
            not isinstance(self.sessions, tuple)
            or not self.sessions
            or len(set(self.sessions)) != len(self.sessions)
            or any(
                s not in ("midday", "evening")
                for s in self.sessions
            )
        ):
            raise ValueError("Invalid session selection")

        if (
            not isinstance(self.positions, tuple)
            or not self.positions
            or len(set(self.positions)) != len(self.positions)
            or any(
                type(p) is not int or p not in (1, 2, 3)
                for p in self.positions
            )
        ):
            raise ValueError("Invalid digit positions")

        if not isinstance(self.weighting, WeightingMode):
            raise ValueError("Invalid weighting mode")

        if not isinstance(self.match_mode, MatchMode):
            raise ValueError("Invalid combination mode")

        if (
            type(self.half_life_years) not in (int, float)
            or not isfinite(self.half_life_years)
            or not 0.1 <= self.half_life_years <= 100
        ):
            raise ValueError("Half-life must be 0.1–100 years")

    def includes(self, observation):

        d = observation.draw_date

        return (
            d <= self.as_of
            and (self.month is None or d.month == self.month)
            and (self.day is None or d.day == self.day)
            and (
                self.year_from is None
                or d.year >= self.year_from
            )
            and (
                self.year_until is None
                or d.year <= self.year_until
            )
            and observation.session in self.sessions
        )


@dataclass(frozen=True, slots=True)
class Frequency:

    label: str
    count: int
    weighted_count: float
    share: float


@dataclass(frozen=True, slots=True)
class IntelligenceResult:

    filters: IntelligenceFilter

    drawing_count: int
    digit_count: int
    fireball_count: int

    total_drawing_weight: float
    total_digit_weight: float
    total_fireball_weight: float

    effective_sample_size: float

    combinations: tuple[Frequency, ...]
    digits: tuple[Frequency, ...]
    fireballs: tuple[Frequency, ...]

    position_frequencies: tuple[
        tuple[Frequency, ...], ...
    ]

    session_counts: tuple[tuple[str, int], ...]

    first_date: date | None
    last_date: date | None

    @property
    def ranked_digits(self):

        return tuple(sorted(
            self.digits,
            key=lambda row: (
                -row.weighted_count,
                -row.count,
                row.label
            )
        ))

    @property
    def top_three_digits(self):

        observed = [
            int(row.label)
            for row in self.ranked_digits
            if row.count > 0
        ]

        if len(observed) < 3:
            return None

        return tuple(observed[:3])

    @property
    def top_combination(self):

        if not self.combinations:
            return None

        # BOX mode returns a canonical sorted combination,
        # not an inferred historical straight ordering.
        return self.combinations[0].label


def observation_weight(observation, filters):

    if observation.draw_date > filters.as_of:
        raise ValueError("Future observation")

    if filters.weighting is WeightingMode.UNWEIGHTED:
        return 1.0

    age_years = (
        filters.as_of - observation.draw_date
    ).days / 365.2425

    return 2.0 ** (
        -age_years / filters.half_life_years
    )


class _Accumulator:

    def __init__(self):

        self.counts = defaultdict(int)
        self.weights = defaultdict(list)

    def add(self, label, weight):

        self.counts[label] += 1
        self.weights[label].append(weight)

    def frequencies(self, labels=None, ranked=False):

        if labels is None:
            labels = sorted(self.counts)

        totals = {
            label: fsum(self.weights.get(label, ()))
            for label in labels
        }

        denominator = fsum(totals.values())

        rows = [
            Frequency(
                label=label,
                count=self.counts.get(label, 0),
                weighted_count=totals[label],
                share=(
                    totals[label] / denominator
                    if denominator > 0
                    else 0.0
                )
            )
            for label in labels
        ]

        if ranked:
            rows.sort(
                key=lambda row: (
                    -row.weighted_count,
                    -row.count,
                    row.label
                )
            )

        return tuple(rows)


def analyze(observations, filters):

    if not isinstance(filters, IntelligenceFilter):
        raise TypeError("Expected IntelligenceFilter")

    combinations = _Accumulator()
    digits = _Accumulator()
    fireballs = _Accumulator()

    positions = {
        p: _Accumulator()
        for p in (1, 2, 3)
    }

    session_counts = {
        "midday": 0,
        "evening": 0
    }

    seen = set()
    selected_dates = []
    drawing_weights = []

    for observation in observations:

        if not isinstance(
            observation, HistoricalObservation
        ):
            raise TypeError("Invalid observation")

        if observation.key in seen:
            raise ValueError(
                "Duplicate historical drawing identity"
            )

        seen.add(observation.key)

        if not filters.includes(observation):
            continue

        weight = observation_weight(
            observation, filters
        )

        selected_dates.append(observation.draw_date)
        drawing_weights.append(weight)

        session_counts[observation.session] += 1

        combination = observation.combination

        if filters.match_mode is MatchMode.BOX:
            combination = "".join(sorted(combination))

        combinations.add(combination, weight)

        for position, digit in enumerate(
            observation.digits, start=1
        ):

            label = str(digit)

            positions[position].add(label, weight)

            if position in filters.positions:
                digits.add(label, weight)

        if observation.fireball is not None:
            fireballs.add(
                str(observation.fireball),
                weight
            )

    labels = tuple(str(n) for n in range(10))

    combination_rows = combinations.frequencies(
        ranked=True
    )

    digit_rows = digits.frequencies(labels)
    fireball_rows = fireballs.frequencies(labels)

    total_weight = fsum(drawing_weights)

    # Scale first to avoid underflow when squaring
    # very small recency weights.
    largest = max(drawing_weights, default=0.0)

    if largest > 0:

        scaled = [
            w / largest for w in drawing_weights
        ]

        effective_sample_size = (
            fsum(scaled) ** 2
            / fsum(w * w for w in scaled)
        )

    else:

        effective_sample_size = 0.0

    return IntelligenceResult(
        filters=filters,
        drawing_count=len(selected_dates),
        digit_count=sum(r.count for r in digit_rows),
        fireball_count=sum(r.count for r in fireball_rows),
        total_drawing_weight=total_weight,
        total_digit_weight=fsum(
            r.weighted_count for r in digit_rows
        ),
        total_fireball_weight=fsum(
            r.weighted_count for r in fireball_rows
        ),
        effective_sample_size=effective_sample_size,
        combinations=combination_rows,
        digits=digit_rows,
        fireballs=fireball_rows,
        position_frequencies=tuple(
            positions[p].frequencies(labels)
            for p in (1, 2, 3)
        ),
        session_counts=tuple(session_counts.items()),
        first_date=min(selected_dates, default=None),
        last_date=max(selected_dates, default=None)
    )
