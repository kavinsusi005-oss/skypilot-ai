"""Retry helpers with exponential backoff for transient errors."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

logger = logging.getLogger("skypilot.retry")
T = TypeVar("T")


async def async_retry(
    fn: Callable[[], Awaitable[T]],
    *,
    retries: int = 2,
    base_delay: float = 0.5,
    max_delay: float = 5.0,
    exceptions: tuple[type[BaseException], ...] = (Exception,),
    label: str = "operation",
) -> T:
    """Execute an async callable with exponential backoff retries."""
    attempt = 0
    while True:
        try:
            return await fn()
        except exceptions as exc:
            if attempt >= retries:
                raise
            delay = min(max_delay, base_delay * (2**attempt))
            logger.warning("%s failed (%s). Retrying in %.2fs (%d/%d)", label, exc, delay, attempt + 1, retries)
            await asyncio.sleep(delay)
            attempt += 1


def sync_retry(
    fn: Callable[[], T],
    *,
    retries: int = 2,
    base_delay: float = 0.3,
    max_delay: float = 3.0,
    exceptions: tuple[type[BaseException], ...] = (Exception,),
    label: str = "operation",
) -> T:
    """Execute a sync callable with exponential backoff retries."""
    attempt = 0
    while True:
        try:
            return fn()
        except exceptions as exc:
            if attempt >= retries:
                raise
            delay = min(max_delay, base_delay * (2**attempt))
            logger.warning("%s failed (%s). Retrying in %.2fs (%d/%d)", label, exc, delay, attempt + 1, retries)
            time.sleep(delay)
            attempt += 1
