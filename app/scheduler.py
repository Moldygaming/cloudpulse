"""Periodic background scheduler for fetching news and updates."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.config import settings
from app.db import Database, utc_now_iso
from app.fetcher import fetch_feed

logger = logging.getLogger("cloudpulse.scheduler")


class SyncScheduler:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._lock = asyncio.Lock()
        self._stop_event = asyncio.Event()
        self._wake_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

        self.is_syncing: bool = False
        self.last_sync_started_at: str | None = db.get_setting("last_sync_started_at")
        self.last_sync_completed_at: str | None = db.get_setting("last_sync_completed_at")
        self.next_sync_at: str | None = None
        self.last_sync_new_items: int = 0
        self.last_sync_errors: int = 0

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self, fetch_immediately: bool = True) -> None:
        if self.is_running:
            return
        self._stop_event.clear()
        self._wake_event.clear()
        self._task = asyncio.create_task(
            self._run_loop(fetch_immediately=fetch_immediately),
            name="cloudpulse-sync-loop",
        )

    async def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def notify_schedule_change(self) -> None:
        """Wake the sleep loop so a new poll interval takes effect promptly."""
        self._wake_event.set()

    def status(self) -> dict[str, Any]:
        return {
            "scheduler_running": self.is_running,
            "is_syncing": self.is_syncing,
            "poll_interval_minutes": self.db.get_poll_interval(),
            "last_sync_started_at": self.last_sync_started_at,
            "last_sync_completed_at": self.last_sync_completed_at,
            "next_sync_at": self.next_sync_at,
            "last_sync_new_items": self.last_sync_new_items,
            "last_sync_errors": self.last_sync_errors,
        }

    async def _run_loop(self, fetch_immediately: bool) -> None:
        if fetch_immediately:
            try:
                await self.sync_all()
            except Exception:
                logger.exception("Initial startup sync failed unexpectedly")

        while not self._stop_event.is_set():
            interval_minutes = self.db.get_poll_interval()
            next_dt = datetime.now(timezone.utc) + timedelta(minutes=interval_minutes)
            self.next_sync_at = next_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            self._wake_event.clear()

            try:
                await asyncio.wait_for(
                    self._wake_event.wait(), timeout=interval_minutes * 60
                )
            except asyncio.TimeoutError:
                if not self._stop_event.is_set():
                    try:
                        await self.sync_all()
                    except Exception:
                        logger.exception("Scheduled sync failed unexpectedly")

    async def sync_source(self, source_id: int) -> dict[str, Any]:
        source = self.db.get_source(source_id)
        if not source:
            raise ValueError(f"Source {source_id} not found")

        async with httpx.AsyncClient() as client:
            return await self._fetch_one(client, source)

    async def sync_all(self) -> dict[str, Any]:
        if self._lock.locked():
            return {
                "status": "already_running",
                "new_items": 0,
                "sources_checked": 0,
                "errors": 0,
            }

        async with self._lock:
            self.is_syncing = True
            self.last_sync_started_at = utc_now_iso()
            self.db.set_setting("last_sync_started_at", self.last_sync_started_at)

            sources = self.db.list_sources(enabled_only=True)
            semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_FETCHES)
            total_new = 0
            total_errors = 0

            async def _bounded_fetch(
                client: httpx.AsyncClient, src: dict[str, Any]
            ) -> dict[str, Any]:
                async with semaphore:
                    return await self._fetch_one(client, src)

            try:
                async with httpx.AsyncClient() as client:
                    results = await asyncio.gather(
                        *(_bounded_fetch(client, src) for src in sources),
                        return_exceptions=False,
                    )
                for res in results:
                    total_new += res.get("new_items", 0)
                    if res.get("status") == "error":
                        total_errors += 1

                self.last_sync_new_items = total_new
                self.last_sync_errors = total_errors
                self.last_sync_completed_at = utc_now_iso()
                self.db.set_setting("last_sync_completed_at", self.last_sync_completed_at)

                interval_minutes = self.db.get_poll_interval()
                self.next_sync_at = (
                    datetime.now(timezone.utc) + timedelta(minutes=interval_minutes)
                ).strftime("%Y-%m-%dT%H:%M:%SZ")

                logger.info(
                    "Sync complete: checked=%d sources, new_items=%d, errors=%d",
                    len(sources),
                    total_new,
                    total_errors,
                )
                return {
                    "status": "ok",
                    "sources_checked": len(sources),
                    "new_items": total_new,
                    "errors": total_errors,
                }
            finally:
                self.is_syncing = False

    async def _fetch_one(
        self, client: httpx.AsyncClient, source: dict[str, Any]
    ) -> dict[str, Any]:
        try:
            parsed_items = await fetch_feed(
                client, source["url"], source_type=source["source_type"]
            )
            new_count = self.db.upsert_items(
                source["id"], source["provider"], parsed_items
            )
            self.db.record_source_fetch(
                source["id"],
                status="ok",
                error=None,
                fetched_count=len(parsed_items),
            )
            return {
                "source_id": source["id"],
                "name": source["name"],
                "status": "ok",
                "fetched": len(parsed_items),
                "new_items": new_count,
            }
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}"[:300]
            logger.warning("Failed to fetch %s (%s): %s", source["name"], source["url"], err_msg)
            self.db.record_source_fetch(
                source["id"], status="error", error=err_msg
            )
            return {
                "source_id": source["id"],
                "name": source["name"],
                "status": "error",
                "error": err_msg,
                "new_items": 0,
            }
