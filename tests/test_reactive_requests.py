import pytest

from lotterydash.reactive_requests import LatestRequest


def test_latest_request_wins_out_of_order():
    gate = LatestRequest()
    old = gate.begin("January")
    new = gate.begin("February")
    assert not gate.finish(old)
    assert gate.pending is new
    assert gate.finish(new)
    assert not gate.finish(new)
    assert gate.pending is None


def test_invalidate_before_debounce():
    gate = LatestRequest()
    old = gate.begin("January")
    gate.invalidate()
    assert not gate.is_current(old)
    assert not gate.finish(old)
    new = gate.begin("February")
    assert new.generation > old.generation
    assert gate.finish(new)


def test_same_key_retry_has_distinct_generation():
    gate = LatestRequest()
    first = gate.begin("same")
    assert gate.finish(first)
    retry = gate.begin("same")
    assert retry.generation > first.generation
    assert not gate.finish(first)
    assert gate.finish(retry)


def test_foreign_token_cannot_complete_request():
    first = LatestRequest()
    second = LatestRequest()
    token = first.begin("same")
    foreign = second.begin("same")
    assert not first.finish(foreign)
    assert first.finish(token)
    assert second.finish(foreign)


def test_close_rejects_late_results_and_new_requests():
    gate = LatestRequest()
    token = gate.begin("pending")
    gate.close()
    gate.close()
    assert gate.closed
    assert gate.pending is None
    assert not gate.finish(token)
    with pytest.raises(RuntimeError):
        gate.begin("new")


def test_return_to_previous_key_does_not_revive_old_request():
    gate = LatestRequest()
    old = gate.begin("A")
    middle = gate.begin("B")
    current = gate.begin("A")
    assert not gate.finish(old)
    assert not gate.finish(middle)
    assert gate.finish(current)
