"""SQLite persistence layer for CloudPulse."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from app.config import settings
from app.feeds import DEFAULT_SOURCES, DEFAULT_WATCHLIST_KEYWORDS, PROVIDERS


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    provider TEXT NOT NULL,
    source_type TEXT NOT NULL DEFAULT 'rss',
    url TEXT NOT NULL UNIQUE,
    search_query TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    is_default INTEGER NOT NULL DEFAULT 0,
    last_fetched_at TEXT,
    last_status TEXT NOT NULL DEFAULT 'pending',
    last_error TEXT,
    item_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL,
    external_id TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    provider TEXT NOT NULL,
    signals TEXT NOT NULL DEFAULT '[]',
    is_read INTEGER NOT NULL DEFAULT 0,
    is_bookmarked INTEGER NOT NULL DEFAULT 0,
    UNIQUE(source_id, external_id),
    FOREIGN KEY(source_id) REFERENCES sources(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS watchlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    keyword TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_items_published_at ON items(published_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_provider ON items(provider);
CREATE INDEX IF NOT EXISTS idx_items_source_id ON items(source_id);
CREATE INDEX IF NOT EXISTS idx_items_read ON items(is_read);
CREATE INDEX IF NOT EXISTS idx_items_bookmarked ON items(is_bookmarked);
"""


class Database:
    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = db_path or settings.DATABASE_PATH
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

            # Seed any new default sources (upgrade-safe: respects dismissed defaults)
            dismissed_row = conn.execute(
                "SELECT value FROM settings WHERE key = 'dismissed_default_urls'"
            ).fetchone()
            try:
                dismissed_urls = set(json.loads(dismissed_row["value"])) if dismissed_row else set()
            except (json.JSONDecodeError, TypeError):
                dismissed_urls = set()

            for src in DEFAULT_SOURCES:
                if src["url"] in dismissed_urls:
                    continue
                conn.execute(
                    """
                    INSERT OR IGNORE INTO sources
                        (name, provider, source_type, url, search_query, enabled, is_default, created_at)
                    VALUES (?, ?, ?, ?, ?, 1, 1, ?)
                    """,
                    (
                        src["name"],
                        src["provider"],
                        src["source_type"],
                        src["url"],
                        src.get("search_query"),
                        now,
                    ),
                )

            # Seed default watchlist only on first run
            seeded_flag = conn.execute(
                "SELECT value FROM settings WHERE key = 'seeded_defaults'"
            ).fetchone()
            if not seeded_flag:
                for kw in DEFAULT_WATCHLIST_KEYWORDS:
                    conn.execute(
                        "INSERT OR IGNORE INTO watchlist (keyword, created_at) VALUES (?, ?)",
                        (kw, now),
                    )
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES ('poll_interval_minutes', ?)",
                    (str(settings.POLL_INTERVAL_MINUTES),),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES ('seeded_defaults', '1')"
                )

    # ---------- Settings ----------

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
            return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, value),
            )

    def get_poll_interval(self) -> int:
        val = self.get_setting(
            "poll_interval_minutes", str(settings.POLL_INTERVAL_MINUTES)
        )
        try:
            return max(5, min(1440, int(val or settings.POLL_INTERVAL_MINUTES)))
        except ValueError:
            return settings.POLL_INTERVAL_MINUTES

    def set_poll_interval(self, minutes: int) -> int:
        clamped = max(5, min(1440, int(minutes)))
        self.set_setting("poll_interval_minutes", str(clamped))
        return clamped

    # ---------- Sources ----------

    def list_sources(self, enabled_only: bool = False) -> list[dict[str, Any]]:
        query = """
            SELECT s.*,
                   (SELECT COUNT(*) FROM items i WHERE i.source_id = s.id) AS stored_items
            FROM sources s
        """
        if enabled_only:
            query += " WHERE s.enabled = 1"
        query += " ORDER BY s.provider ASC, s.name ASC"
        with self.connect() as conn:
            rows = conn.execute(query).fetchall()
            return [self._row_to_source(r) for r in rows]

    def get_source(self, source_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT s.*,
                       (SELECT COUNT(*) FROM items i WHERE i.source_id = s.id) AS stored_items
                FROM sources s
                WHERE s.id = ?
                """,
                (source_id,),
            ).fetchone()
            return self._row_to_source(row) if row else None

    def create_source(
        self,
        name: str,
        provider: str,
        source_type: str,
        url: str,
        search_query: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO sources
                    (name, provider, source_type, url, search_query, enabled, is_default, created_at)
                VALUES (?, ?, ?, ?, ?, 1, 0, ?)
                """,
                (name.strip(), provider, source_type, url.strip(), search_query, now),
            )
            source_id = cur.lastrowid
        source = self.get_source(int(source_id))
        assert source is not None
        return source

    def update_source(
        self,
        source_id: int,
        *,
        name: str | None = None,
        enabled: bool | None = None,
        provider: str | None = None,
    ) -> dict[str, Any] | None:
        fields: list[str] = []
        params: list[Any] = []
        if name is not None:
            fields.append("name = ?")
            params.append(name.strip())
        if enabled is not None:
            fields.append("enabled = ?")
            params.append(1 if enabled else 0)
        if provider is not None:
            fields.append("provider = ?")
            params.append(provider)
        if not fields:
            return self.get_source(source_id)
        params.append(source_id)
        with self.connect() as conn:
            conn.execute(
                f"UPDATE sources SET {', '.join(fields)} WHERE id = ?", params
            )
            if provider is not None:
                conn.execute(
                    "UPDATE items SET provider = ? WHERE source_id = ?",
                    (provider, source_id),
                )
        return self.get_source(source_id)

    def delete_source(self, source_id: int) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT url, is_default FROM sources WHERE id = ?", (source_id,)
            ).fetchone()
            if not row:
                return False
            if row["is_default"]:
                dismissed_row = conn.execute(
                    "SELECT value FROM settings WHERE key = 'dismissed_default_urls'"
                ).fetchone()
                try:
                    dismissed = set(json.loads(dismissed_row["value"])) if dismissed_row else set()
                except (json.JSONDecodeError, TypeError):
                    dismissed = set()
                dismissed.add(row["url"])
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES ('dismissed_default_urls', ?)",
                    (json.dumps(sorted(dismissed)),),
                )
            cur = conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))
            return cur.rowcount > 0

    def record_source_fetch(
        self,
        source_id: int,
        *,
        status: str,
        error: str | None = None,
        fetched_count: int = 0,
    ) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE sources
                SET last_fetched_at = ?,
                    last_status = ?,
                    last_error = ?,
                    item_count = CASE WHEN ? = 'ok' THEN ? ELSE item_count END
                WHERE id = ?
                """,
                (now, status, error, status, fetched_count, source_id),
            )

    @staticmethod
    def _row_to_source(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "provider": row["provider"],
            "source_type": row["source_type"],
            "url": row["url"],
            "search_query": row["search_query"],
            "enabled": bool(row["enabled"]),
            "is_default": bool(row["is_default"]),
            "last_fetched_at": row["last_fetched_at"],
            "last_status": row["last_status"],
            "last_error": row["last_error"],
            "item_count": row["stored_items"] if "stored_items" in row.keys() else row["item_count"],
            "created_at": row["created_at"],
        }

    # ---------- Items ----------

    def upsert_items(
        self,
        source_id: int,
        provider: str,
        items: list[dict[str, Any]],
    ) -> int:
        if not items:
            return 0
        now = utc_now_iso()
        inserted = 0
        with self.connect() as conn:
            for item in items:
                signals_json = json.dumps(item.get("signals", []))
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO items
                        (source_id, external_id, title, url, summary, author,
                         published_at, fetched_at, provider, signals)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source_id,
                        item["external_id"],
                        item["title"],
                        item["url"],
                        item.get("summary", ""),
                        item.get("author", ""),
                        item["published_at"],
                        now,
                        provider,
                        signals_json,
                    ),
                )
                if cur.rowcount > 0:
                    inserted += 1
        return inserted

    def list_items(
        self,
        *,
        provider: str | None = None,
        signal: str | None = None,
        query: str | None = None,
        timeframe: str = "all",
        unread_only: bool = False,
        bookmarked_only: bool = False,
        watchlist_only: bool = False,
        keyword: str | None = None,
        source_id: int | None = None,
        sort: str = "newest",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        watchlist_keywords = [w["keyword"] for w in self.list_watchlist()]
        where_clauses: list[str] = ["s.enabled = 1"]
        params: list[Any] = []

        if provider and provider != "all":
            where_clauses.append("i.provider = ?")
            params.append(provider)

        if source_id is not None:
            where_clauses.append("i.source_id = ?")
            params.append(source_id)

        if signal and signal != "all":
            where_clauses.append("i.signals LIKE ?")
            params.append(f'%"{signal}"%')

        if unread_only:
            where_clauses.append("i.is_read = 0")

        if bookmarked_only:
            where_clauses.append("i.is_bookmarked = 1")

        cutoff = self._timeframe_cutoff(timeframe)
        if cutoff:
            where_clauses.append("i.published_at >= ?")
            params.append(cutoff)

        if query and query.strip():
            terms = [t.strip() for t in query.strip().split() if t.strip()]
            for term in terms:
                like = f"%{term}%"
                where_clauses.append(
                    "(i.title LIKE ? OR i.summary LIKE ? OR s.name LIKE ? OR i.provider LIKE ?)"
                )
                params.extend([like, like, like, like])

        if keyword and keyword.strip():
            like = f"%{keyword.strip()}%"
            where_clauses.append("(i.title LIKE ? OR i.summary LIKE ?)")
            params.extend([like, like])
        elif watchlist_only:
            if watchlist_keywords:
                kw_clauses = []
                for kw in watchlist_keywords:
                    like = f"%{kw}%"
                    kw_clauses.append("(i.title LIKE ? OR i.summary LIKE ?)")
                    params.extend([like, like])
                where_clauses.append("(" + " OR ".join(kw_clauses) + ")")
            else:
                return {"items": [], "total": 0, "limit": limit, "offset": offset}

        where_sql = " AND ".join(where_clauses)
        order_sql = (
            "i.published_at ASC, i.id ASC"
            if sort == "oldest"
            else "i.published_at DESC, i.id DESC"
        )

        with self.connect() as conn:
            total = conn.execute(
                f"""
                SELECT COUNT(*)
                FROM items i
                JOIN sources s ON s.id = i.source_id
                WHERE {where_sql}
                """,
                params,
            ).fetchone()[0]

            rows = conn.execute(
                f"""
                SELECT i.*, s.name AS source_name, s.source_type AS source_type
                FROM items i
                JOIN sources s ON s.id = i.source_id
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()

        results = [self._row_to_item(r, watchlist_keywords) for r in rows]
        return {
            "items": results,
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    def update_item_state(
        self,
        item_id: int,
        *,
        is_read: bool | None = None,
        is_bookmarked: bool | None = None,
    ) -> dict[str, Any] | None:
        fields: list[str] = []
        params: list[Any] = []
        if is_read is not None:
            fields.append("is_read = ?")
            params.append(1 if is_read else 0)
        if is_bookmarked is not None:
            fields.append("is_bookmarked = ?")
            params.append(1 if is_bookmarked else 0)
        if not fields:
            return self.get_item(item_id)
        params.append(item_id)
        with self.connect() as conn:
            conn.execute(
                f"UPDATE items SET {', '.join(fields)} WHERE id = ?", params
            )
        return self.get_item(item_id)

    def get_item(self, item_id: int) -> dict[str, Any] | None:
        watchlist_keywords = [w["keyword"] for w in self.list_watchlist()]
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT i.*, s.name AS source_name, s.source_type AS source_type
                FROM items i
                JOIN sources s ON s.id = i.source_id
                WHERE i.id = ?
                """,
                (item_id,),
            ).fetchone()
            return self._row_to_item(row, watchlist_keywords) if row else None

    def mark_items_read(
        self,
        *,
        provider: str | None = None,
        item_ids: list[int] | None = None,
    ) -> int:
        with self.connect() as conn:
            if item_ids:
                placeholders = ",".join("?" for _ in item_ids)
                cur = conn.execute(
                    f"UPDATE items SET is_read = 1 WHERE id IN ({placeholders})",
                    item_ids,
                )
                return cur.rowcount
            if provider and provider != "all":
                cur = conn.execute(
                    "UPDATE items SET is_read = 1 WHERE provider = ? AND is_read = 0",
                    (provider,),
                )
                return cur.rowcount
            cur = conn.execute("UPDATE items SET is_read = 1 WHERE is_read = 0")
            return cur.rowcount

    @staticmethod
    def _row_to_item(
        row: sqlite3.Row, watchlist_keywords: list[str]
    ) -> dict[str, Any]:
        try:
            signals = json.loads(row["signals"] or "[]")
        except json.JSONDecodeError:
            signals = []
        haystack = f"{row['title']} {row['summary']}".lower()
        matched_keywords = [
            kw for kw in watchlist_keywords if kw.lower() in haystack
        ]
        return {
            "id": row["id"],
            "source_id": row["source_id"],
            "source_name": row["source_name"],
            "source_type": row["source_type"],
            "external_id": row["external_id"],
            "title": row["title"],
            "url": row["url"],
            "summary": row["summary"],
            "author": row["author"],
            "published_at": row["published_at"],
            "fetched_at": row["fetched_at"],
            "provider": row["provider"],
            "signals": signals,
            "matched_keywords": matched_keywords,
            "is_read": bool(row["is_read"]),
            "is_bookmarked": bool(row["is_bookmarked"]),
        }

    @staticmethod
    def _timeframe_cutoff(timeframe: str) -> str | None:
        now = datetime.now(timezone.utc)
        mapping = {
            "24h": timedelta(hours=24),
            "7d": timedelta(days=7),
            "30d": timedelta(days=30),
        }
        delta = mapping.get(timeframe)
        if not delta:
            return None
        return (now - delta).strftime("%Y-%m-%dT%H:%M:%SZ")

    # ---------- Watchlist ----------

    def list_watchlist(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, keyword, created_at FROM watchlist ORDER BY keyword COLLATE NOCASE ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def add_watchlist_keyword(self, keyword: str) -> dict[str, Any]:
        cleaned = keyword.strip()
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO watchlist (keyword, created_at) VALUES (?, ?)",
                (cleaned, now),
            )
            row = conn.execute(
                "SELECT id, keyword, created_at FROM watchlist WHERE keyword = ? COLLATE NOCASE",
                (cleaned,),
            ).fetchone()
            return dict(row)

    def delete_watchlist_keyword(self, keyword_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM watchlist WHERE id = ?", (keyword_id,))
            return cur.rowcount > 0

    # ---------- Stats & Briefing ----------

    def get_stats(self) -> dict[str, Any]:
        cutoff_24h = self._timeframe_cutoff("24h")
        cutoff_7d = self._timeframe_cutoff("7d")
        with self.connect() as conn:
            total_items = conn.execute(
                """
                SELECT COUNT(*) FROM items i
                JOIN sources s ON s.id = i.source_id
                WHERE s.enabled = 1
                """
            ).fetchone()[0]
            new_24h = conn.execute(
                """
                SELECT COUNT(*) FROM items i
                JOIN sources s ON s.id = i.source_id
                WHERE s.enabled = 1 AND i.published_at >= ?
                """,
                (cutoff_24h,),
            ).fetchone()[0]
            unread_count = conn.execute(
                """
                SELECT COUNT(*) FROM items i
                JOIN sources s ON s.id = i.source_id
                WHERE s.enabled = 1 AND i.is_read = 0
                """
            ).fetchone()[0]
            bookmarked_count = conn.execute(
                """
                SELECT COUNT(*) FROM items i
                JOIN sources s ON s.id = i.source_id
                WHERE s.enabled = 1 AND i.is_bookmarked = 1
                """
            ).fetchone()[0]
            alerts_7d = conn.execute(
                """
                SELECT COUNT(*) FROM items i
                JOIN sources s ON s.id = i.source_id
                WHERE s.enabled = 1
                  AND i.published_at >= ?
                  AND (i.signals LIKE '%"security"%' OR i.signals LIKE '%"breaking"%')
                """,
                (cutoff_7d,),
            ).fetchone()[0]

            provider_rows = conn.execute(
                """
                SELECT i.provider,
                       COUNT(*) AS total,
                       SUM(CASE WHEN i.is_read = 0 THEN 1 ELSE 0 END) AS unread
                FROM items i
                JOIN sources s ON s.id = i.source_id
                WHERE s.enabled = 1
                GROUP BY i.provider
                """
            ).fetchall()
            by_provider: dict[str, dict[str, int]] = {
                p: {"total": 0, "unread": 0} for p in PROVIDERS
            }
            for row in provider_rows:
                by_provider[row["provider"]] = {
                    "total": row["total"],
                    "unread": row["unread"] or 0,
                }

            signal_counts = {}
            for sig in ("security", "breaking", "release", "ga"):
                signal_counts[sig] = conn.execute(
                    """
                    SELECT COUNT(*) FROM items i
                    JOIN sources s ON s.id = i.source_id
                    WHERE s.enabled = 1 AND i.signals LIKE ?
                    """,
                    (f'%"{sig}"%',),
                ).fetchone()[0]

            source_stats = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN enabled = 1 THEN 1 ELSE 0 END) AS enabled,
                    SUM(CASE WHEN enabled = 1 AND last_status = 'ok' THEN 1 ELSE 0 END) AS healthy,
                    SUM(CASE WHEN enabled = 1 AND last_status = 'error' THEN 1 ELSE 0 END) AS errored
                FROM sources
                """
            ).fetchone()

        return {
            "total_items": total_items,
            "new_24h": new_24h,
            "unread_count": unread_count,
            "bookmarked_count": bookmarked_count,
            "alerts_7d": alerts_7d,
            "by_provider": by_provider,
            "by_signal": signal_counts,
            "sources": {
                "total": source_stats["total"] or 0,
                "enabled": source_stats["enabled"] or 0,
                "healthy": source_stats["healthy"] or 0,
                "errored": source_stats["errored"] or 0,
            },
        }

    def generate_markdown_briefing(
        self,
        *,
        provider: str | None = None,
        signal: str | None = None,
        timeframe: str = "7d",
        bookmarked_only: bool = False,
        query: str | None = None,
        limit: int = 80,
    ) -> str:
        data = self.list_items(
            provider=provider,
            signal=signal,
            timeframe=timeframe,
            bookmarked_only=bookmarked_only,
            query=query,
            limit=limit,
            offset=0,
        )
        items = data["items"]
        generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        scope_parts = [f"Timeframe: `{timeframe}`"]
        if provider and provider != "all":
            scope_parts.append(f"Provider: `{PROVIDERS.get(provider, {}).get('label', provider)}`")
        if signal and signal != "all":
            scope_parts.append(f"Signal: `{signal}`")
        if bookmarked_only:
            scope_parts.append("Scope: `Bookmarked only`")
        if query:
            scope_parts.append(f"Search: `{query}`")

        lines = [
            "# CloudPulse Infrastructure Briefing",
            "",
            f"_Generated {generated_at} · {' · '.join(scope_parts)} · {len(items)} updates_",
            "",
        ]
        if not items:
            lines.append("No updates matched the selected filters.")
            return "\n".join(lines)

        grouped: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            grouped.setdefault(item["provider"], []).append(item)

        for prov_key in list(PROVIDERS.keys()) + [
            k for k in grouped.keys() if k not in PROVIDERS
        ]:
            prov_items = grouped.get(prov_key)
            if not prov_items:
                continue
            label = PROVIDERS.get(prov_key, {}).get("label", prov_key.upper())
            lines.append(f"## {label} ({len(prov_items)})")
            lines.append("")
            for item in prov_items:
                date_str = item["published_at"][:10]
                badges = [f"`{s.upper()}`" for s in item["signals"]]
                badge_str = (" " + " ".join(badges)) if badges else ""
                lines.append(
                    f"- **{date_str}** — [{item['title']}]({item['url']}){badge_str} _({item['source_name']})_"
                )
                if item["summary"]:
                    lines.append(f"  > {item['summary'][:220]}")
            lines.append("")

        return "\n".join(lines)
