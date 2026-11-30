"""Redis sliding-window rate limiting (login, password reset, ...).

When Redis is unreachable the limiter *fails open* (logs a warning and allows the request)
so an outage of the cache does not lock everybody out. Tests use fakeredis.
"""

from __future__ import annotations

import math
import time
import uuid
from dataclasses import dataclass

import structlog
from fastapi import Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.errors import RateLimited

logger = structlog.get_logger(__name__)

KEY_PREFIX = "ratelimit:"


@dataclass(frozen=True, slots=True)
class RateLimitStatus:
    allowed: bool
    count: int
    retry_after: int = 0


def create_redis(url: str) -> Redis:
    client: Redis = Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)
    return client


class RateLimiter:
    def __init__(self, redis: Redis | None, *, enabled: bool = True) -> None:
        self.redis = redis
        self.enabled = enabled and redis is not None

    async def peek(self, key: str, limit: int, window_seconds: int) -> RateLimitStatus:
        """Count events in the window without recording a new one."""
        if not self.enabled or self.redis is None:
            return RateLimitStatus(allowed=True, count=0)
        full_key = KEY_PREFIX + key
        now = time.time()
        try:
            pipe = self.redis.pipeline(transaction=True)
            pipe.zremrangebyscore(full_key, 0, now - window_seconds)
            pipe.zcard(full_key)
            pipe.zrange(full_key, 0, 0, withscores=True)
            _, count, oldest = await pipe.execute()
        except (RedisError, OSError) as exc:
            logger.warning("rate_limit_unavailable", key=key, error=str(exc))
            return RateLimitStatus(allowed=True, count=0)
        count = int(count)
        if count < limit:
            return RateLimitStatus(allowed=True, count=count)
        oldest_ts = float(oldest[0][1]) if oldest else now
        retry_after = max(1, math.ceil(oldest_ts + window_seconds - now))
        return RateLimitStatus(allowed=False, count=count, retry_after=retry_after)

    async def record(self, key: str, window_seconds: int) -> None:
        if not self.enabled or self.redis is None:
            return
        full_key = KEY_PREFIX + key
        now = time.time()
        try:
            pipe = self.redis.pipeline(transaction=True)
            pipe.zadd(full_key, {f"{now}:{uuid.uuid4().hex[:8]}": now})
            pipe.expire(full_key, window_seconds)
            await pipe.execute()
        except (RedisError, OSError) as exc:
            logger.warning("rate_limit_unavailable", key=key, error=str(exc))

    async def hit(self, key: str, limit: int, window_seconds: int) -> RateLimitStatus:
        """Check and, if allowed, record one event."""
        status = await self.peek(key, limit, window_seconds)
        if status.allowed:
            await self.record(key, window_seconds)
        return status

    async def enforce(self, key: str, limit: int, window_seconds: int) -> None:
        """``hit`` and raise ``RateLimited`` when over the limit."""
        status = await self.hit(key, limit, window_seconds)
        if not status.allowed:
            raise RateLimited(retry_after=status.retry_after)

    async def reset(self, key: str) -> None:
        if not self.enabled or self.redis is None:
            return
        try:
            await self.redis.delete(KEY_PREFIX + key)
        except (RedisError, OSError) as exc:
            logger.warning("rate_limit_unavailable", key=key, error=str(exc))


def get_redis(request: Request) -> Redis | None:
    redis: Redis | None = getattr(request.app.state, "redis", None)
    return redis


def get_rate_limiter(request: Request) -> RateLimiter:
    return RateLimiter(get_redis(request), enabled=get_settings().rate_limit_enabled)
