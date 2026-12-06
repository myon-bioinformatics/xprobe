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
