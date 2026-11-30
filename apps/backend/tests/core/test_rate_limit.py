from __future__ import annotations

import pytest
from fakeredis import FakeAsyncRedis
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.errors import RateLimited
from app.core.rate_limit import RateLimiter


async def test_sliding_window() -> None:
    limiter = RateLimiter(FakeAsyncRedis())
    for _ in range(3):
        assert (await limiter.hit("k", 3, 60)).allowed
    status = await limiter.hit("k", 3, 60)
    assert not status.allowed
    assert 0 < status.retry_after <= 60
    with pytest.raises(RateLimited):
        await limiter.enforce("k", 3, 60)
    await limiter.reset("k")
    assert (await limiter.hit("k", 3, 60)).allowed


async def test_fails_open_when_redis_is_down() -> None:
    class Broken(FakeAsyncRedis):
        def pipeline(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise RedisConnectionError("down")

    limiter = RateLimiter(Broken())
    for _ in range(10):
        assert (await limiter.hit("k", 1, 60)).allowed


async def test_disabled_limiter_always_allows() -> None:
    limiter = RateLimiter(FakeAsyncRedis(), enabled=False)
    for _ in range(5):
        assert (await limiter.hit("k", 1, 60)).allowed
