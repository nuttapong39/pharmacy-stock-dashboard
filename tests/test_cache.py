import threading
import time

import pytest

from cache import QueryCache


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_fresh_value_is_served_from_cache():
    clock, calls = Clock(), []
    cache = QueryCache(ttl=300, clock=clock)
    load = lambda: calls.append(1) or [{'a': 1}]
    r1 = cache.get('k', load)
    clock.now += 299
    r2 = cache.get('k', load)
    assert len(calls) == 1
    assert r1.rows == r2.rows == [{'a': 1}]
    assert not r2.stale


def test_expired_value_is_reloaded():
    clock, calls = Clock(), []
    cache = QueryCache(ttl=300, clock=clock)
    load = lambda: calls.append(1) or [{'n': len(calls)}]
    cache.get('k', load)
    clock.now += 301
    r = cache.get('k', load)
    assert len(calls) == 2 and r.rows == [{'n': 2}]


def test_keys_are_independent():
    cache = QueryCache(ttl=300, clock=Clock())
    assert cache.get('a', lambda: [1]).rows == [1]
    assert cache.get('b', lambda: [2]).rows == [2]


def test_failure_without_previous_data_raises():
    cache = QueryCache(ttl=300, clock=Clock())
    def boom():
        raise RuntimeError('db down')
    with pytest.raises(RuntimeError):
        cache.get('k', boom)


def test_failure_with_previous_data_serves_stale_and_backs_off():
    clock, calls = Clock(), []
    cache = QueryCache(ttl=300, retry_after=30, clock=clock)
    cache.get('k', lambda: [{'v': 'old'}])
    clock.now += 400

    def boom():
        calls.append(1)
        raise RuntimeError('db down')

    r = cache.get('k', boom)
    assert r.stale and r.rows == [{'v': 'old'}] and 'db down' in r.error
    cache.get('k', boom)                       # ยังอยู่ในช่วงพัก → ไม่ยิง DB ซ้ำ
    assert len(calls) == 1
    clock.now += 31
    cache.get('k', boom)                       # พักครบแล้ว → ลองใหม่
    assert len(calls) == 2


def test_recovery_clears_stale_flag():
    clock = Clock()
    cache = QueryCache(ttl=300, retry_after=30, clock=clock)
    cache.get('k', lambda: [1])
    clock.now += 400
    cache.get('k', lambda: (_ for _ in ()).throw(RuntimeError('x')))
    clock.now += 31
    r = cache.get('k', lambda: [2])
    assert r.rows == [2] and not r.stale and r.error is None


def test_concurrent_requests_hit_the_database_once():
    cache = QueryCache(ttl=300)
    calls, gate = [], threading.Event()

    def slow():
        calls.append(1)
        gate.wait(2)
        time.sleep(0.05)
        return [{'ok': True}]

    results = []
    threads = [threading.Thread(target=lambda: results.append(cache.get('k', slow))) for _ in range(8)]
    for t in threads:
        t.start()
    time.sleep(0.1)
    gate.set()
    for t in threads:
        t.join(5)
    assert len(calls) == 1
    assert len(results) == 8 and all(r.rows == [{'ok': True}] for r in results)
