"""独处时光日志面板后端 API。

页面在 views/dashboard/，通过 AstrBot 的 plugin view 机制加载；
路由前缀 /Humanlike_AloneTime/page

  GET  overview  统计 + 当前独处条件 / 状态
  GET  diary     独处日记（kind / q / limit / offset）
  GET  media     电影、书、收获
"""
from __future__ import annotations

import time
from typing import Any

from astrbot.api import logger
from astrbot.api.web import json_response, request

PLUGIN_NAME = "Humanlike_AloneTime"
PAGE_API_PREFIX = f"/{PLUGIN_NAME}/page"

KIND_CN = {"watch": "看电影", "read": "读书", "think": "发呆", "study": "学习", "tinker": "瞎摆弄"}


def _fmt_ts(ts: Any) -> str:
    try:
        t = float(ts or 0)
    except (TypeError, ValueError):
        return "-"
    if t <= 0:
        return "-"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))


def _fmt_short(ts: Any) -> str:
    try:
        t = float(ts or 0)
    except (TypeError, ValueError):
        return "-"
    if t <= 0:
        return "-"
    return time.strftime("%m-%d %H:%M", time.localtime(t))


def _diary_item(row: dict, lesson: str = "") -> dict:
    return {
        "id": int(row.get("id") or 0),
        "at": float(row.get("at") or 0),
        "at_text": _fmt_short(row.get("at")),
        "full_text": _fmt_ts(row.get("at")),
        "kind": str(row.get("kind") or ""),
        "kind_cn": KIND_CN.get(str(row.get("kind") or ""), str(row.get("kind") or "")),
        "title": str(row.get("title") or ""),
        "text": str(row.get("text") or ""),
        "interrupted": bool(row.get("interrupted")),
        "lesson": str(lesson or ""),
    }


def _pct(a: Any, b: Any) -> float:
    try:
        aa, bb = float(a or 0), float(b or 0)
        if bb <= 0:
            return 0.0
        return round(max(0.0, min(100.0, aa / bb * 100.0)), 1)
    except (TypeError, ValueError):
        return 0.0


class PageApi:
    def __init__(self, plugin) -> None:
        self.plugin = plugin

    def register_routes(self) -> None:
        register = self.plugin.context.register_web_api
        register(f"{PAGE_API_PREFIX}/overview", self.overview, ["GET"], "AloneTime overview")
        register(f"{PAGE_API_PREFIX}/diary", self.diary, ["GET"], "AloneTime diary")
        register(f"{PAGE_API_PREFIX}/media", self.media, ["GET"], "AloneTime media")

    # ---------- 小工具 ----------

    def _int_conf(self, key: str, default: int) -> int:
        try:
            fn = getattr(self.plugin, "_int", None)
            if fn is not None:
                return int(fn(key, default))
        except Exception:
            pass
        try:
            return int(float(self.plugin.conf.get(key, default) or default))
        except Exception:
            return default

    def _conf(self, key: str, default: Any = None) -> Any:
        try:
            return self.plugin.conf.get(key, default)
        except Exception:
            return default

    async def _idle_state(self) -> tuple[bool, str, dict]:
        """实时算一次空闲条件，同时拿到 _last_check 里的秒数。"""
        try:
            ok, why = self.plugin._idle_now()
            lc = dict(getattr(self.plugin, "_last_check", {}) or {})
            return bool(ok), str(why), lc
        except Exception as e:
            logger.debug(f"[alone] 面板取空闲状态失败: {e!r}")
            return False, "未知", {}

    async def _lesson_lookup(self, store, items: list[dict]) -> dict[int, str]:
        """把同一次独处的「收获」按 kind+title+时间 贴回日记。"""
        if not items:
            return {}
        try:
            lessons = await store.recent_lessons(limit=500)
        except Exception:
            return {}
        out: dict[int, str] = {}
        for it in items:
            best = None
            best_d = 1e9
            for ls in lessons:
                if str(ls.get("kind") or "") != str(it.get("kind") or ""):
                    continue
                if str(ls.get("title") or "") != str(it.get("title") or ""):
                    continue
                d = abs(float(ls.get("at") or 0) - float(it.get("at") or 0))
                if d <= 30 and d < best_d:
                    best_d = d
                    best = str(ls.get("text") or "")
            if best:
                out[int(it.get("id") or 0)] = best
        return out

    # ---------- 接口 ----------

    async def overview(self):
        store = getattr(self.plugin, "store", None)
        if store is None:
            return json_response({"status": "error", "message": "插件还没初始化"}, status_code=503)
        try:
            now = time.time()
            stats = await store.diary_stats()
            today_count = await store.sessions_today(now)
            last_at = await store.last_session_at()
            recent = await store.recent_diary(limit=1)
            idle_ok, why, lc = await self._idle_state()
            enabled = bool(self._conf("enabled", True))
            busy = bool(getattr(self.plugin, "_busy", False))

            idle_min = max(1, self._int_conf("idle_start_minutes", 20))
            chat_min = max(1, self._int_conf("chat_quiet_minutes", 15))
            gap_min = max(0, self._int_conf("min_gap_minutes", 30))
            max_day = max(1, self._int_conf("max_sessions_per_day", 6))
            idle_need = idle_min * 60
            chat_need = chat_min * 60
            idle = float(lc.get("idle") or 0)
            chat_age = float(lc.get("chat_age") or 0)
            idle_left = max(0.0, idle_need - idle)
            chat_left = max(0.0, chat_need - chat_age)
            gap_left = max(0.0, last_at + gap_min * 60 - now) if last_at > 0 else 0.0

            blockers: list[str] = []
            if not enabled:
                blockers.append("独处功能已关闭")
            if busy:
                blockers.append("正在独处中")
            else:
                if idle_left > 0:
                    blockers.append(f"键鼠还动着，还要再空 {int(idle_left // 60) + 1} 分钟")
                if chat_left > 0:
                    blockers.append(f"刚聊过，还要安静 {int(chat_left // 60) + 1} 分钟")
                if gap_left > 0:
                    blockers.append(f"离上次太近，还差 {int(gap_left // 60) + 1} 分钟")
                if today_count >= max_day:
                    blockers.append("今天次数已经用满了")
            can_run = (
                bool(enabled)
                and not busy
                and idle_left <= 0
                and chat_left <= 0
                and gap_left <= 0
                and today_count < max_day
            )

            eng = getattr(self.plugin, "engine", None)
            proc = getattr(eng, "_player_proc", None) if eng is not None else None
            try:
                player_active = bool(proc is not None and proc.poll() is None)
            except Exception:
                player_active = False

            last_diary = None
            if recent:
                lesson = await self._lesson_lookup(store, recent)
                last_diary = _diary_item(recent[0], lesson.get(int(recent[0].get("id") or 0), ""))

            data = {
                "now": now,
                "stats": stats,
                "today": {"count": today_count, "max": max_day},
                "state": {
                    "enabled": enabled,
                    "busy": busy,
                    "can_run": can_run,
                    "idle_ok": bool(idle_ok),
                    "why": why,
                    "blockers": blockers,
                    "checked_at": float(lc.get("at") or now),
                    "session_sec": float(lc.get("session_sec") or 0),
                    "last_check": lc,
                    "last_session_at": last_at,
                    "last_session_text": _fmt_ts(last_at),
                    "gap_left_seconds": round(gap_left, 1),
                    "idle_seconds": max(0.0, idle),
                    "chat_age_seconds": max(0.0, chat_age),
                    "idle_need_seconds": idle_need,
                    "chat_need_seconds": chat_need,
                    "idle_left_seconds": round(idle_left, 1),
                    "chat_left_seconds": round(chat_left, 1),
                },
                "limits": {
                    "idle_start_minutes": idle_min,
                    "chat_quiet_minutes": chat_min,
                    "min_gap_minutes": gap_min,
                    "max_sessions_per_day": max_day,
                    "check_interval_minutes": self._int_conf("check_interval_minutes", 2),
                },
                "player": {
                    "enabled": bool(self._conf("player_enabled", True)),
                    "active": player_active,
                },
                "model": str(self._conf("local_model", "") or ""),
                "last_diary": last_diary,
            }
            return json_response({"status": "ok", "data": data})
        except Exception as e:
            logger.warning(f"[alone] 面板概览失败: {e!r}")
            return json_response({"status": "error", "message": str(e)[:200]}, status_code=500)

    async def diary(self):
        store = getattr(self.plugin, "store", None)
        if store is None:
            return json_response({"status": "error", "message": "插件还没初始化"}, status_code=503)
        try:
            q = request.query
            kind = str(q.get("kind") or "").strip()
            keyword = str(q.get("q") or "").strip()[:60]
            try:
                limit = int(q.get("limit") or 20)
            except (TypeError, ValueError):
                limit = 20
            try:
                offset = int(q.get("offset") or 0)
            except (TypeError, ValueError):
                offset = 0
            page = await store.diary_page(kind=kind, q=keyword, limit=limit, offset=offset)
            lessons = await self._lesson_lookup(store, page["items"])
            page["items"] = [
                _diary_item(r, lessons.get(int(r.get("id") or 0), "")) for r in page["items"]
            ]
            page["kind"] = kind
            page["q"] = keyword
            return json_response({"status": "ok", "data": page})
        except Exception as e:
            logger.warning(f"[alone] 面板取日记失败: {e!r}")
            return json_response({"status": "error", "message": str(e)[:200]}, status_code=500)

    async def media(self):
        store = getattr(self.plugin, "store", None)
        if store is None:
            return json_response({"status": "error", "message": "插件还没初始化"}, status_code=503)
        try:
            films = await store.list_films()
            books = await store.list_books()
            lessons = await store.recent_lessons(limit=50)

            film_items = []
            for f in films:
                pos = float(f.get("position") or 0)
                dur = float(f.get("duration") or 0)
                film_items.append(
                    {
                        "title": str(f.get("title") or ""),
                        "position": pos,
                        "duration": dur,
                        "percent": 100.0 if int(f.get("finished") or 0) else _pct(pos, dur),
                        "finished": bool(f.get("finished")),
                        "updated_at": float(f.get("updated_at") or 0),
                        "updated_text": _fmt_short(f.get("updated_at")),
                        "last_diary": str(f.get("last_diary") or ""),
                    }
                )
            book_items = []
            for b in books:
                cur = float(b.get("cursor") or 0)
                size = float(b.get("size") or 0)
                book_items.append(
                    {
                        "title": str(b.get("title") or ""),
                        "cursor": cur,
                        "size": size,
                        "percent": 100.0 if int(b.get("finished") or 0) else _pct(cur, size),
                        "finished": bool(b.get("finished")),
                        "updated_at": float(b.get("updated_at") or 0),
                        "updated_text": _fmt_short(b.get("updated_at")),
                        "last_diary": str(b.get("last_diary") or ""),
                    }
                )
            lesson_items = [
                {
                    "id": int(x.get("id") or 0),
                    "at": float(x.get("at") or 0),
                    "at_text": _fmt_short(x.get("at")),
                    "kind": str(x.get("kind") or ""),
                    "kind_cn": KIND_CN.get(str(x.get("kind") or ""), ""),
                    "title": str(x.get("title") or ""),
                    "text": str(x.get("text") or ""),
                }
                for x in lessons
            ]
            return json_response(
                {
                    "status": "ok",
                    "data": {"films": film_items, "books": book_items, "lessons": lesson_items},
                }
            )
        except Exception as e:
            logger.warning(f"[alone] 面板取媒体失败: {e!r}")
            return json_response({"status": "error", "message": str(e)[:200]}, status_code=500)
