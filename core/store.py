"""独处时光的本机小账本：电影看到哪、书翻到哪、日记和次数。"""
from __future__ import annotations

import time

import aiosqlite


class AloneStore:
    def __init__(self, path: str) -> None:
        self.path = path

    async def _connect(self):
        db = await aiosqlite.connect(self.path, timeout=15)
        await db.execute("PRAGMA busy_timeout = 8000")
        db.row_factory = aiosqlite.Row
        return db

    async def initialize(self) -> None:
        db = await self._connect()
        try:
            await db.executescript(
                """
                CREATE TABLE IF NOT EXISTS kv (
                    key TEXT PRIMARY KEY,
                    value TEXT DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS films (
                    path TEXT PRIMARY KEY,
                    title TEXT DEFAULT '',
                    duration REAL DEFAULT 0,
                    position REAL DEFAULT 0,
                    updated_at REAL DEFAULT 0,
                    finished INTEGER DEFAULT 0,
                    last_diary TEXT DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS books (
                    path TEXT PRIMARY KEY,
                    title TEXT DEFAULT '',
                    cursor INTEGER DEFAULT 0,
                    size INTEGER DEFAULT 0,
                    updated_at REAL DEFAULT 0,
                    finished INTEGER DEFAULT 0,
                    last_diary TEXT DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS diary (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    at REAL DEFAULT 0,
                    kind TEXT DEFAULT '',
                    title TEXT DEFAULT '',
                    text TEXT DEFAULT '',
                    interrupted INTEGER DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_diary_at ON diary(at);
                CREATE TABLE IF NOT EXISTS lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    at REAL DEFAULT 0,
                    kind TEXT DEFAULT '',
                    title TEXT DEFAULT '',
                    text TEXT DEFAULT '',
                    memory_atom_id INTEGER DEFAULT 0,
                    knowledge_id INTEGER DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_lessons_at ON lessons(at);
                """
            )
            await db.commit()
        finally:
            await db.close()

    # ---------- 通用 kv ----------

    async def kv_get(self, key: str, default: str = "") -> str:
        db = await self._connect()
        try:
            cur = await db.execute("SELECT value FROM kv WHERE key = ?", (str(key),))
            row = await cur.fetchone()
            return str(row["value"]) if row is not None else default
        finally:
            await db.close()

    async def kv_set(self, key: str, value: str) -> None:
        db = await self._connect()
        try:
            await db.execute(
                "INSERT INTO kv(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(key), str(value)),
            )
            await db.commit()
        finally:
            await db.close()

    # ---------- 电影 ----------

    async def ensure_film(self, path: str, title: str, duration: float = 0.0) -> dict:
        db = await self._connect()
        try:
            await db.execute(
                "INSERT OR IGNORE INTO films(path, title, duration) VALUES (?, ?, ?)",
                (path, title, float(duration or 0)),
            )
            await db.execute(
                "UPDATE films SET title = ? WHERE path = ? AND title = ''", (title, path)
            )
            await db.execute(
                "UPDATE films SET duration = ? WHERE path = ? AND duration <= 0 AND ? > 0",
                (float(duration or 0), path, float(duration or 0)),
            )
            await db.commit()
            cur = await db.execute("SELECT * FROM films WHERE path = ?", (path,))
            row = await cur.fetchone()
            return dict(row) if row else {}
        finally:
            await db.close()

    async def update_film(self, path: str, **fields) -> None:
        if not fields:
            return
        allowed = {"position", "finished", "duration", "last_diary", "updated_at"}
        keys = [k for k in fields if k in allowed]
        if not keys:
            return
        sets = ", ".join(f"{k} = ?" for k in keys)
        vals = [fields[k] for k in keys]
        db = await self._connect()
        try:
            await db.execute(
                f"UPDATE films SET {sets} WHERE path = ?", (*vals, path)
            )
            await db.commit()
        finally:
            await db.close()

    async def list_films(self) -> list[dict]:
        db = await self._connect()
        try:
            cur = await db.execute("SELECT * FROM films ORDER BY updated_at DESC, title")
            return [dict(r) for r in await cur.fetchall()]
        finally:
            await db.close()

    async def get_film(self, path: str) -> dict | None:
        db = await self._connect()
        try:
            cur = await db.execute("SELECT * FROM films WHERE path = ?", (path,))
            row = await cur.fetchone()
            return dict(row) if row else None
        finally:
            await db.close()

    # ---------- 书 ----------

    async def ensure_book(self, path: str, title: str, size: int = 0) -> dict:
        db = await self._connect()
        try:
            await db.execute(
                "INSERT OR IGNORE INTO books(path, title) VALUES (?, ?)", (path, title)
            )
            await db.execute("UPDATE books SET title = ? WHERE path = ? AND title = ''", (title, path))
            await db.execute(
                "UPDATE books SET size = ? WHERE path = ? AND size <= 0 AND ? > 0",
                (int(size or 0), path, int(size or 0)),
            )
            await db.commit()
            cur = await db.execute("SELECT * FROM books WHERE path = ?", (path,))
            row = await cur.fetchone()
            return dict(row) if row else {}
        finally:
            await db.close()

    async def update_book(self, path: str, **fields) -> None:
        if not fields:
            return
        allowed = {"cursor", "finished", "size", "last_diary", "updated_at"}
        keys = [k for k in fields if k in allowed]
        if not keys:
            return
        sets = ", ".join(f"{k} = ?" for k in keys)
        vals = [fields[k] for k in keys]
        db = await self._connect()
        try:
            await db.execute(f"UPDATE books SET {sets} WHERE path = ?", (*vals, path))
            await db.commit()
        finally:
            await db.close()

    async def list_books(self) -> list[dict]:
        db = await self._connect()
        try:
            cur = await db.execute("SELECT * FROM books ORDER BY updated_at DESC, title")
            return [dict(r) for r in await cur.fetchall()]
        finally:
            await db.close()

    # ---------- 日记 / 次数 ----------

    async def add_diary(
        self,
        kind: str,
        title: str,
        text: str,
        *,
        at: float | None = None,
        interrupted: bool = False,
    ) -> int:
        db = await self._connect()
        try:
            cur = await db.execute(
                "INSERT INTO diary(at, kind, title, text, interrupted) VALUES (?, ?, ?, ?, ?)",
                (float(at or time.time()), str(kind), str(title), str(text), 1 if interrupted else 0),
            )
            await db.commit()
            return int(cur.lastrowid or 0)
        finally:
            await db.close()

    async def add_lesson(
        self,
        kind: str,
        title: str,
        text: str,
        *,
        at: float | None = None,
        memory_atom_id: int = 0,
        knowledge_id: int = 0,
    ) -> int:
        """记一条她从独处里悟出来的道理。"""
        db = await self._connect()
        try:
            cur = await db.execute(
                "INSERT INTO lessons(at, kind, title, text, memory_atom_id, knowledge_id) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    float(at or time.time()),
                    str(kind),
                    str(title)[:80],
                    str(text)[:200],
                    int(memory_atom_id or 0),
                    int(knowledge_id or 0),
                ),
            )
            await db.commit()
            return int(cur.lastrowid or 0)
        finally:
            await db.close()

    async def recent_lessons(self, limit: int = 5, max_age_days: float = 0) -> list[dict]:
        db = await self._connect()
        try:
            cur = await db.execute(
                "SELECT * FROM lessons ORDER BY at DESC, id DESC LIMIT ?",
                (max(1, int(limit)),),
            )
            rows = [dict(r) for r in await cur.fetchall()]
        finally:
            await db.close()
        if max_age_days and max_age_days > 0:
            cutoff = time.time() - float(max_age_days) * 3600 * 24
            rows = [r for r in rows if float(r.get("at") or 0) >= cutoff]
        return rows

    async def recent_diary(self, limit: int = 5, max_age_hours: float = 0) -> list[dict]:
        db = await self._connect()
        try:
            cur = await db.execute(
                "SELECT * FROM diary ORDER BY at DESC, id DESC LIMIT ?",
                (max(1, int(limit)),),
            )
            rows = [dict(r) for r in await cur.fetchall()]
        finally:
            await db.close()
        if max_age_hours and max_age_hours > 0:
            cutoff = time.time() - float(max_age_hours) * 3600
            rows = [r for r in rows if float(r.get("at") or 0) >= cutoff]
        return rows

    async def diary_stats(self) -> dict:
        """日志面板用的汇总：日记 / 收获 / 电影 / 书。"""
        db = await self._connect()
        try:
            cur = await db.execute(
                "SELECT COUNT(*) AS n, MIN(at) AS first_at, MAX(at) AS last_at FROM diary"
            )
            row = await cur.fetchone()
            out = {
                "total": int((row or {"n": 0})["n"] or 0),
                "first_at": float((row or {"first_at": 0})["first_at"] or 0),
                "last_at": float((row or {"last_at": 0})["last_at"] or 0),
                "by_kind": {},
                "lessons_total": 0,
                "films_total": 0,
                "films_finished": 0,
                "books_total": 0,
                "books_finished": 0,
            }
            cur = await db.execute("SELECT kind, COUNT(*) AS n FROM diary GROUP BY kind")
            for r in await cur.fetchall():
                out["by_kind"][str(r["kind"] or "")] = int(r["n"] or 0)
            cur = await db.execute("SELECT COUNT(*) AS n FROM lessons")
            out["lessons_total"] = int(((await cur.fetchone()) or {"n": 0})["n"] or 0)
            for table, key in (("films", "films"), ("books", "books")):
                cur = await db.execute(
                    f"SELECT COUNT(*) AS n, COALESCE(SUM(CASE WHEN finished=1 THEN 1 ELSE 0 END), 0) AS done "
                    f"FROM {table}"
                )
                r = await cur.fetchone()
                out[f"{key}_total"] = int((r or {"n": 0})["n"] or 0)
                out[f"{key}_finished"] = int((r or {"done": 0})["done"] or 0)
            return out
        finally:
            await db.close()

    async def diary_page(
        self,
        *,
        kind: str = "",
        q: str = "",
        limit: int = 30,
        offset: int = 0,
    ) -> dict:
        """按时间倒序取一页独处日记；支持 kind 和关键词筛选。"""
        where: list[str] = []
        params: list = []
        kind = str(kind or "").strip()
        if kind in ("watch", "read", "study", "think"):
            where.append("kind = ?")
            params.append(kind)
        q = str(q or "").strip()[:60]
        if q:
            esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append("(title LIKE ? ESCAPE '\\' OR text LIKE ? ESCAPE '\\')")
            params.extend([f"%{esc}%", f"%{esc}%"])
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        limit = max(1, min(100, int(limit or 30)))
        offset = max(0, int(offset or 0))
        db = await self._connect()
        try:
            cur = await db.execute(f"SELECT COUNT(*) AS n FROM diary{clause}", params)
            total = int(((await cur.fetchone()) or {"n": 0})["n"] or 0)
            cur = await db.execute(
                f"SELECT * FROM diary{clause} ORDER BY at DESC, id DESC LIMIT ? OFFSET ?",
                (*params, limit, offset),
            )
            items = [dict(r) for r in await cur.fetchall()]
        finally:
            await db.close()
        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(items) < total,
        }

    @staticmethod
    def day_start(now: float | None = None) -> float:
        from datetime import datetime
        try:
            dt = datetime.fromtimestamp(time.time() if now is None else float(now))
            return dt.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        except (OSError, OverflowError, ValueError):
            return 0.0

    async def sessions_today(self, now: float | None = None) -> int:
        start = self.day_start(now)
        db = await self._connect()
        try:
            cur = await db.execute("SELECT COUNT(*) AS n FROM diary WHERE at >= ?", (start,))
            row = await cur.fetchone()
            return int((row or {"n": 0})["n"] or 0)
        finally:
            await db.close()

    async def last_session_at(self) -> float:
        db = await self._connect()
        try:
            cur = await db.execute("SELECT MAX(at) AS t FROM diary")
            row = await cur.fetchone()
            return float(row["t"] or 0) if row is not None else 0.0
        finally:
            await db.close()

    async def note_session(self, now: float | None = None) -> None:
        """兼容入口：一次独处已经写进 diary，次数按 diary 算。"""
        return None
