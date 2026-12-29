"""CloudPulse FastAPI application entry point."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import settings
from app.db import Database
from app.feeds import PROVIDERS
from app.fetcher import build_source_url
from app.scheduler import SyncScheduler

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

STATIC_DIR = Path(__file__).parent / "static"


class ItemPatch(BaseModel):
    is_read: bool | None = None
    is_bookmarked: bool | None = None


class MarkReadRequest(BaseModel):
    provider: str | None = None
    item_ids: list[int] | None = None


class SourceCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    provider: str = Field(default="custom")
    source_type: str = Field(default="rss", pattern="^(rss|github_release|search)$")
    target: str = Field(..., min_length=2, max_length=500)
    fetch_now: bool = True


class SourcePatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    enabled: bool | None = None
    provider: str | None = None


class WatchlistCreate(BaseModel):
    keyword: str = Field(..., min_length=2, max_length=60)


class SettingsPatch(BaseModel):
    poll_interval_minutes: int = Field(..., ge=5, le=1440)


def create_app(
    db_path: str | None = None,
    *,
    enable_scheduler: bool = True,
    fetch_on_startup: bool | None = None,
) -> FastAPI:
    database = Database(db_path=db_path)
    scheduler = SyncScheduler(database)
    should_fetch_startup = (
        settings.FETCH_ON_STARTUP if fetch_on_startup is None else fetch_on_startup
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if enable_scheduler:
            scheduler.start(fetch_immediately=should_fetch_startup)
        try:
            yield
        finally:
            if enable_scheduler:
                await scheduler.stop()

    app = FastAPI(
        title="CloudPulse — Cloud Infrastructure Radar",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.db = database
    app.state.scheduler = scheduler

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        stats = database.get_stats()
        return {
            "status": "ok",
            "database": "ok",
            "sources_enabled": stats["sources"]["enabled"],
            "total_items": stats["total_items"],
            "scheduler_running": scheduler.is_running,
            "is_syncing": scheduler.is_syncing,
        }

    @app.get("/api/meta")
    async def meta() -> dict[str, Any]:
        return {
            "providers": PROVIDERS,
            "poll_interval_minutes": database.get_poll_interval(),
        }

    @app.get("/api/stats")
    async def stats() -> dict[str, Any]:
        return {
            **database.get_stats(),
            "sync": scheduler.status(),
            "providers": PROVIDERS,
        }

    @app.get("/api/items")
    async def list_items(
        provider: str | None = Query(default=None),
        signal: str | None = Query(default=None),
        q: str | None = Query(default=None),
        timeframe: str = Query(default="all", pattern="^(24h|7d|30d|all)$"),
        unread_only: bool = Query(default=False),
        bookmarked_only: bool = Query(default=False),
        watchlist_only: bool = Query(default=False),
        keyword: str | None = Query(default=None),
        source_id: int | None = Query(default=None),
        sort: str = Query(default="newest", pattern="^(newest|oldest)$"),
        limit: int = Query(default=40, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        return database.list_items(
            provider=provider,
            signal=signal,
            query=q,
            timeframe=timeframe,
            unread_only=unread_only,
            bookmarked_only=bookmarked_only,
            watchlist_only=watchlist_only,
            keyword=keyword,
            source_id=source_id,
            sort=sort,
            limit=limit,
            offset=offset,
        )

    @app.patch("/api/items/{item_id}")
    async def patch_item(item_id: int, payload: ItemPatch) -> dict[str, Any]:
        updated = database.update_item_state(
            item_id,
            is_read=payload.is_read,
            is_bookmarked=payload.is_bookmarked,
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Item not found")
        return updated

    @app.post("/api/items/mark-read")
    async def mark_read(payload: MarkReadRequest) -> dict[str, Any]:
        count = database.mark_items_read(
            provider=payload.provider, item_ids=payload.item_ids
        )
        return {"marked_read": count}

    @app.get("/api/export/briefing", response_class=PlainTextResponse)
    async def export_briefing(
        provider: str | None = Query(default=None),
        signal: str | None = Query(default=None),
        timeframe: str = Query(default="7d", pattern="^(24h|7d|30d|all)$"),
        bookmarked_only: bool = Query(default=False),
        q: str | None = Query(default=None),
    ) -> PlainTextResponse:
        md = database.generate_markdown_briefing(
            provider=provider,
            signal=signal,
            timeframe=timeframe,
            bookmarked_only=bookmarked_only,
            query=q,
        )
        return PlainTextResponse(
            content=md,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": 'inline; filename="cloudpulse-briefing.md"'
            },
        )

    @app.get("/api/sources")
    async def list_sources() -> dict[str, Any]:
        return {"sources": database.list_sources()}

    @app.post("/api/sources", status_code=201)
    async def create_source(payload: SourceCreate) -> dict[str, Any]:
        if payload.provider not in PROVIDERS:
            raise HTTPException(status_code=400, detail="Unknown provider category")
        try:
            url, search_query = build_source_url(payload.source_type, payload.target)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            source = database.create_source(
                name=payload.name,
                provider=payload.provider,
                source_type=payload.source_type,
                url=url,
                search_query=search_query,
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="A source with that feed URL already exists"
            ) from exc

        fetch_result = None
        if payload.fetch_now:
            fetch_result = await scheduler.sync_source(source["id"])
            source = database.get_source(source["id"]) or source

        return {"source": source, "fetch_result": fetch_result}

    @app.patch("/api/sources/{source_id}")
    async def patch_source(source_id: int, payload: SourcePatch) -> dict[str, Any]:
        if payload.provider is not None and payload.provider not in PROVIDERS:
            raise HTTPException(status_code=400, detail="Unknown provider category")
        updated = database.update_source(
            source_id,
            name=payload.name,
            enabled=payload.enabled,
            provider=payload.provider,
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Source not found")
        return updated

    @app.delete("/api/sources/{source_id}")
    async def delete_source(source_id: int) -> dict[str, Any]:
        deleted = database.delete_source(source_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Source not found")
        return {"deleted": True, "id": source_id}

    @app.post("/api/sources/{source_id}/fetch")
    async def fetch_single_source(source_id: int) -> dict[str, Any]:
        try:
            return await scheduler.sync_source(source_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/sync")
    async def trigger_sync(wait: bool = Query(default=False)) -> dict[str, Any]:
        if scheduler.is_syncing:
            return {"status": "already_running", "sync": scheduler.status()}
        if wait:
            result = await scheduler.sync_all()
            return {**result, "sync": scheduler.status()}
        asyncio.create_task(scheduler.sync_all())
        return {"status": "started", "sync": scheduler.status()}

    @app.get("/api/watchlist")
    async def list_watchlist() -> dict[str, Any]:
        return {"keywords": database.list_watchlist()}

    @app.post("/api/watchlist", status_code=201)
    async def add_watchlist(payload: WatchlistCreate) -> dict[str, Any]:
        return database.add_watchlist_keyword(payload.keyword)

    @app.delete("/api/watchlist/{keyword_id}")
    async def delete_watchlist(keyword_id: int) -> dict[str, Any]:
        deleted = database.delete_watchlist_keyword(keyword_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Watchlist keyword not found")
        return {"deleted": True, "id": keyword_id}

    @app.get("/api/settings")
    async def get_settings() -> dict[str, Any]:
        return {
            "poll_interval_minutes": database.get_poll_interval(),
            "sync": scheduler.status(),
        }

    @app.patch("/api/settings")
    async def patch_settings(payload: SettingsPatch) -> dict[str, Any]:
        interval = database.set_poll_interval(payload.poll_interval_minutes)
        scheduler.notify_schedule_change()
        return {
            "poll_interval_minutes": interval,
            "sync": scheduler.status(),
        }

    return app


app = create_app()
