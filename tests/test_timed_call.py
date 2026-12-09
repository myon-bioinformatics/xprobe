"""Timing-only observations do not add warm-up calls or allocation tracing."""
import time, tracemalloc

import pytest

import xprobe


def test_timed_call_returns_raw_ns_and_calls_once(monkeypatch):
    ticks = iter((100, 137))
    calls = []
    monkeypatch.setattr(time, "perf_counter_ns", lambda: next(ticks))
    result, elapsed = xprobe.timed_call(lambda: calls.append(1) or "result")
    assert (result, elapsed) == ("result", 37)
    assert calls == [1]


def test_timed_call_propagates_failure():
    def fail():
        raise LookupError("workload failed")
    with pytest.raises(LookupError, match="workload failed"):
        xprobe.timed_call(fail)


def test_timed_call_rejects_active_trace():
    tracemalloc.start()
    try:
        with pytest.raises(RuntimeError, match="inactive tracemalloc"):
            xprobe.timed_call(lambda: pytest.fail("must not run"))
    finally:
        tracemalloc.stop()


def test_resource_probe_delegates_timed_samples(monkeypatch):
    calls = []
    def timed(call):
        calls.append(1)
        return call(), 23
    monkeypatch.setattr(xprobe, "timed_call", timed)
    report = xprobe.resource_probe(lambda: 1, check=lambda v: v == 1,
                                  input_bytes=1, max_peak_bytes=1024*1024,
                                  timing_repeats=2)
    assert calls == [1, 1]
    assert report["wall_ns_samples"] == [23, 23]
    assert report["semantic_passed"]


def test_planned_order_matches_permutations_and_cycles():
    from itertools import permutations

    methods = ("old", "new", "objective")
    expected = list(permutations(methods))
    for turn in range(2 * len(expected)):
        assert xprobe.planned_order(methods, turn) == expected[turn % len(expected)]
    # A large turn and method set must not require factorial-sized storage.
    many = tuple(str(i) for i in range(16))
    assert xprobe.planned_order(many, 0) == many
    from math import factorial
    assert xprobe.planned_order(many, factorial(len(many)) - 1) == many[::-1]


@pytest.mark.parametrize("methods,turn", [
    ((), 0), (("a", "a"), 0), (("a", ""), 0), (("a",), True),
    (("a",), -1), ("ab", 0), (("a",), 1.0),
])
def test_invalid_order_plan(methods, turn):
    with pytest.raises(ValueError):
        xprobe.planned_order(methods, turn)


def test_measure_sample_delegates_once_in_declared_order(monkeypatch):
    observed = []
    work = {name: lambda name=name: observed.append(name) or name
            for name in ("old", "new", "objective")}
    monkeypatch.setattr(xprobe, "timed_call", lambda call: (call(), 7))
    sample, results = xprobe.measure_sample("trial", ("new", "objective", "old"), work)
    assert observed == ["new", "objective", "old"]
    assert sample == {"id": "trial", "order": observed, "ns": dict.fromkeys(work, 7)}
    assert results == {name: name for name in work}


@pytest.mark.parametrize("sample_id,order", [
    ("", ("a", "b")), ("trial", ("a",)), ("trial", ("a", "a")),
    ("trial", ("a", "c")), ("trial", ()),
])
def test_bad_sample_rejected_before_work(sample_id, order):
    work = {"a": lambda: pytest.fail("must not run"),
            "b": lambda: pytest.fail("must not run")}
    with pytest.raises(ValueError):
        xprobe.measure_sample(sample_id, order, work)


def test_measure_sample_rejects_noncallable_before_work():
    with pytest.raises(ValueError):
        xprobe.measure_sample("trial", ("a", "b"),
                              {"a": lambda: pytest.fail("must not run"), "b": None})


def test_measure_sample_propagates_failure_without_retry():
    calls = []
    def fail():
        calls.append(1)
        raise LookupError("workload failed")
    with pytest.raises(LookupError, match="workload failed"):
        xprobe.measure_sample("trial", ("a", "b"),
                              {"a": fail, "b": lambda: pytest.fail("must not run")})
    assert calls == [1]
