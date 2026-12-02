from __future__ import annotations
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable
from .historical_models import HistoricalDrawQuery, HistoricalDrawPage

class CombinationMode(StrEnum):
    EXACT = "exact"
    BOX = "box"

def _pool(code: str) -> None:
    if type(code) is not str or not code.strip() or "\x00" in code:
        raise ValueError("Invalid pool code")
    code.encode("utf-8")

def _number(value: int) -> None:
    if type(value) is not int or not 0 <= value <= 32767:
        raise ValueError("Invalid number")

@dataclass(frozen=True, slots=True)
class CombinationFilter:
    pool_code: str
    values: tuple[int, ...]
    mode: CombinationMode = CombinationMode.EXACT

    def __post_init__(self) -> None:
        _pool(self.pool_code)
        if type(self.values) is not tuple or not 1 <= len(self.values) <= 32767:
            raise ValueError("Invalid combination")
        for value in self.values:
            _number(value)
        if not isinstance(self.mode, CombinationMode):
            raise ValueError("Invalid combination mode")

    def matches(self, values: tuple[int, ...]) -> bool:
        if self.mode is CombinationMode.EXACT:
            return self.values == values
        return sorted(self.values) == sorted(values)

@dataclass(frozen=True, slots=True)
class NumberFilter:
    pool_code: str
    value: int
    position: int | None = None

    def __post_init__(self) -> None:
        _pool(self.pool_code)
        _number(self.value)
        if self.position is not None and (type(self.position) is not int or not 1 <= self.position <= 32767):
            raise ValueError("Invalid position")

    def matches(self, values: tuple[int, ...]) -> bool:
        if self.position is None:
            return self.value in values
        return self.position <= len(values) and values[self.position - 1] == self.value

@dataclass(frozen=True, slots=True)
class HistoricalSearchQuery:
    base: HistoricalDrawQuery
    combinations: tuple[CombinationFilter, ...] = ()
    numbers: tuple[NumberFilter, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.base, HistoricalDrawQuery):
            raise TypeError("Invalid base query")
        for items, cls in ((self.combinations, CombinationFilter), (self.numbers, NumberFilter)):
            if type(items) is not tuple or not all(isinstance(item, cls) for item in items):
                raise TypeError("Invalid filters")

@runtime_checkable
class HistoricalSearchReader(Protocol):
    def search_current_results(self, query: HistoricalSearchQuery) -> HistoricalDrawPage: ...
