"""GUI-thread-owned latest-request gate for asynchronous derived state.

Workers receive immutable request tokens and return them with results.
Only the owning thread may mutate this gate. It does not schedule work,
cancel workers, access Qt, or perform I/O.
"""
from dataclasses import dataclass, field
from typing import Generic, TypeVar

K = TypeVar("K")


@dataclass(frozen=True, slots=True)
class RequestToken(Generic[K]):
    generation: int
    key: K
    _owner: object = field(repr=False)


class LatestRequest(Generic[K]):
    """Reject superseded, foreign, duplicate and post-close completions."""

    def __init__(self):
        self._owner = object()
        self._generation = 0
        self._pending: RequestToken[K] | None = None
        self._closed = False

    @property
    def pending(self):
        return self._pending

    @property
    def closed(self):
        return self._closed

    def begin(self, key: K) -> RequestToken[K]:
        """Start a new generation, even when retrying the same key."""
        if self._closed:
            raise RuntimeError("Request gate is closed")
        self._generation += 1
        token = RequestToken(self._generation, key, self._owner)
        self._pending = token
        return token

    def is_current(self, token: RequestToken[K]) -> bool:
        return not self._closed and self._pending is token

    def finish(self, token: RequestToken[K]) -> bool:
        """Consume a current success or failure exactly once."""
        if not self.is_current(token):
            return False
        self._pending = None
        return True

    def invalidate(self) -> None:
        """Reject in-flight results immediately, before debounce expires."""
        self._pending = None

    def close(self) -> None:
        """Permanently reject completions and new requests."""
        self.invalidate()
        self._closed = True
