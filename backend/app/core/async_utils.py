"""Helpers for running blocking work without blocking the asyncio event loop."""

from __future__ import annotations

import asyncio
from typing import Any, Callable, TypeVar

T = TypeVar("T")


async def run_blocking(func: Callable[..., T], /, *args: Any, **kwargs: Any) -> T:
    """Execute a synchronous callable in the default thread pool."""
    return await asyncio.to_thread(func, *args, **kwargs)
