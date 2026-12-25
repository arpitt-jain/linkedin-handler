"""In-process background scheduler for scheduled LinkedIn posts (no Docker or Redis required)."""

from __future__ import annotations

import asyncio
import contextlib

from handler_app.config import get_desktop_settings
from handler_app.db import get_session_factory
from handler_app.pilot_reuse import get_logger
from handler_app.services.posts_service import PostsService

logger = get_logger("desktop.scheduler")


class DesktopScheduler:
    def __init__(self, poll_interval_seconds: float = 10.0) -> None:
        self.poll_interval_seconds = poll_interval_seconds
        self._task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None

    async def _run_loop(self) -> None:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            try:
                settings = get_desktop_settings()
                session_factory = get_session_factory()
                with session_factory() as db:
                    PostsService(db, settings).execute_due_scheduled_posts()
            except Exception as exc:
                logger.warning("Scheduler tick error: %s", type(exc).__name__)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.poll_interval_seconds)
            except TimeoutError:
                continue

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
