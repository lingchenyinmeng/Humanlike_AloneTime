"""Humanlike_AloneTime · 独处时光。

电脑空闲时，她自己找点事做：看一点电影、读一点书、发会儿呆写两句。
所有「想」的事都交给本机模型，不花外部 API 的钱；每一步都慢一点。
"""
from __future__ import annotations

import asyncio
import os
import time
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star, StarTools, register

from .core.engine import AloneEngine
from .core.idle import should_rest, idle_seconds
from .core.local_llm import LocalLLM, LocalLLMError
from .core.store import AloneStore

PLUGIN_NAME = "Humanlike_AloneTime"


@register(
    PLUGIN_NAME,
    "噩壤",
    "独处时光：电脑空闲时，她自己用本机算力看一点电影、读一点书、想一点事——慢一点，不花 API 的钱。",
    "1.3.1",
)
class AloneTime(Star):
    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self.conf: dict[str, Any] = dict(config or {})
        self.context = context
        try:
            self.data_dir = str(StarTools.get_data_dir(PLUGIN_NAME))
        except Exception:
            self.data_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "plugin_data", PLUGIN_NAME)
        self.store: AloneStore | None = None
        self.llm: LocalLLM | None = None
        self.engine: AloneEngine | None = None
        self._task: asyncio.Task | None = None
        self._busy = False
        self._last_chat_ts = time.time()
        self._last_check: dict = {}

    # ---------- 配置的小工具 ----------

    def _int(self, key: str, default: int) -> int:
        try:
            return int(float(self.conf.get(key, default) or default))
        except (TypeError, ValueError):
            return default

    def _text(self, key: str, default: str = "") -> str:
        return str(self.conf.get(key, default) or default)

    def _build_llm(self) -> LocalLLM:
        return LocalLLM(
            base_url=self._text("local_base_url", "http://127.0.0.1:11434"),
            model=self._text("local_model", "qwen2.5:7b"),
            timeout=self._int("local_timeout_sec", 240),
            num_ctx=self._int("local_num_ctx", 4096),
            keep_alive=self._text("local_keep_alive", "0s"),
        )

    def _owner_id(self) -> str:
        return self._text("owner_qq")

    # ---------- 生命周期 ----------

    async def initialize(self) -> None:
        os.makedirs(self.data_dir, exist_ok=True)
        self.store = AloneStore(os.path.join(self.data_dir, "alone.db"))
        await self.store.initialize()
        try:
            from .core.page_api import PageApi

            self.page_api = PageApi(self)
            self.page_api.register_routes()
            logger.info("[alone] 日志面板 API 已注册")
        except Exception as e:
            logger.warning(f"[alone] 日志面板 API 注册失败（不影响独处）: {e!r}")
        self.llm = self._build_llm()
        self.engine = AloneEngine(
            store=self.store,
            llm=self.llm,
            conf=self.conf,
            data_dir=self.data_dir,
            get_persona=self._persona_text,
        )
        self._last_chat_ts = time.time()
        if not self._task or self._task.done():
            self._task = asyncio.create_task(self._loop())
        logger.info(
            "[alone] 独处时光已启动 | 空闲门槛 %s 分钟 | 本机模型 %s"
            % (self._int("idle_start_minutes", 20), self._text("local_model", "qwen2.5:7b"))
        )

    async def terminate(self) -> None:
        try:
            if self.engine is not None:
                self.engine.stop_player()
        except Exception:
            pass
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await asyncio.wait_for(self._task, timeout=2.0)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
            except Exception:
                pass
        logger.info("[alone] 独处时光已停")

    async def _loop(self) -> None:
        await asyncio.sleep(self._int("startup_delay_seconds", 30))
        while True:
            try:
                await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning(f"[alone] 独处循环出错: {e!r}")
            await asyncio.sleep(max(30, self._int("check_interval_minutes", 2) * 60))

    def _persona_text(self) -> str:
        """从 AstrBot 当前默认人格里取一小段；拿不到就空。"""
        try:
            pm = getattr(self.context, "persona_manager", None)
            if pm is not None and hasattr(pm, "get_default_persona_v3"):
                got = pm.get_default_persona_v3()
                if asyncio.iscoroutine(got):
                    return ""  # 这里是同步调用，异步版本在 engine 里再取
                if isinstance(got, dict):
                    s = got.get("prompt") or got.get("system_prompt") or ""
                else:
                    s = str(got or "")
                if s:
                    return str(s)[:1800]
        except Exception:
            pass
        return ""

    async def _persona_text_async(self) -> str:
        try:
            pm = getattr(self.context, "persona_manager", None)
            if pm is not None and hasattr(pm, "get_default_persona_v3"):
                got = pm.get_default_persona_v3()
                if asyncio.iscoroutine(got):
                    got = await got
                if isinstance(got, dict):
                    s = got.get("prompt") or got.get("system_prompt") or ""
                else:
                    s = str(got or "")
                if s:
                    return str(s)[:1800]
        except Exception:
            pass
        return self._persona_text()

    # ---------- 什么时候算「电脑空闲」 ----------

    def _idle_now(self) -> tuple[bool, str]:
        if not bool(self.conf.get("enabled", True)):
            return False, "关闭"
        idle = idle_seconds()
        chat_age = time.time() - float(getattr(self, "_last_chat_ts", 0) or 0)
        ok, why = should_rest(
            idle,
            chat_age,
            idle_minutes=self._int("idle_start_minutes", 20),
            chat_quiet_minutes=self._int("chat_quiet_minutes", 15),
        )
        self._last_check = {
            "idle": round(idle, 1),
            "chat_age": round(chat_age, 1),
            "why": why,
            "at": round(time.time(), 1),
        }
        return ok, why

    @filter.event_message_type(filter.EventMessageType.ALL, priority=-1000)
    async def _watch_activity(self, event: AstrMessageEvent) -> None:
        """有人说话 / 主人在聊天，就不算独处。"""
        try:
            owner = self._owner_id()
            sender = str(event.get_sender_id() or "")
            if not owner or sender == owner:
                self._last_chat_ts = time.time()
        except Exception:
            self._last_chat_ts = time.time()

    async def _tick(self) -> None:
        if self._busy or self.store is None or self.engine is None:
            return
        ok, why = self._idle_now()
        if not ok:
            return
        now = time.time()
        gap = self._int("min_gap_minutes", 30) * 60
        last = await self.store.last_session_at()
        if last and now - last < gap:
            return
        if await self.store.sessions_today(now) >= self._int("max_sessions_per_day", 6):
            return
        await self._run_session(trigger="idle")

    # ---------- 一次独处 ----------

    async def _run_session(self, trigger: str = "idle") -> str:
        if self._busy or self.store is None or self.engine is None:
            return "正在独处中，等这次结束吧。"
        self._busy = True
        started = time.time()
        try:
            result = await self.engine.run(
                get_persona=self._persona_text_async,
                still_idle=lambda: self._idle_now()[0],
            )
            if not result:
                return "这次没找到合适的消遣。"
            # 中途主人回来了？记录但还是算一次（已花了本机算力）
            back, _ = (False, "") if trigger != "idle" else self._idle_now()
            interrupted = trigger == "idle" and not back
            await self.store.add_diary(
                result.kind, result.title, result.diary, at=time.time(), interrupted=interrupted
            )
            await self.store.note_session(now=time.time())
            lesson = str(getattr(result, "lesson", "") or "").strip()
            if lesson:
                try:
                    await self.store.add_lesson(result.kind, result.title, lesson)
                    logger.info(f"[alone] 这次悟到：{lesson[:80]}")
                except Exception as e:
                    logger.debug(f"[alone] 存独处收获失败: {e!r}")
            try:
                from .core.memory_feed import feed_diary_to_memory, feed_today_to_knowledge

                mid = await feed_diary_to_memory(
                    self.data_dir, result.kind, result.title, result.diary,
                    lesson=lesson,
                )
                if mid:
                    logger.info(f"[alone] 这次已记进长期记忆 #{mid}")
                kid = await feed_today_to_knowledge(
                    self.data_dir, result.kind, result.title, result.diary,
                    lesson=lesson,
                )
                if kid:
                    logger.info(f"[alone] 今天做的事已记进知识库 #{kid}")
            except Exception as e:
                logger.debug(f"[alone] 写进长期记忆失败: {e!r}")
            logger.info(
                f"[alone] 独处做了一件：{result.kind}《{result.title}》"
                f"{'（中途回来了）' if interrupted else ''}：{result.diary[:60]}"
            )
            self._last_chat_ts = time.time() if interrupted else self._last_chat_ts
            ret = f"{self._kind_cn(result.kind)}《{result.title}》：{result.diary}"
            if lesson:
                ret += f"\n收获：{lesson}"
            return ret
        except LocalLLMError as e:
            logger.warning(f"[alone] 本机模型没想出来：{e}")
            return f"本机模型没想出来：{e}"
        except Exception as e:
            logger.warning(f"[alone] 这次独处出错：{e!r}")
            return f"这次没做成：{e!r}"
        finally:
            try:
                if self.engine is not None:
                    self.engine.stop_player()
            except Exception:
                pass
            self._busy = False
            self._last_check["session_sec"] = round(time.time() - started, 1)

    @staticmethod
    def _kind_cn(kind: str) -> str:
        return {"watch": "看了一段电影", "read": "读了一点书", "think": "发了会儿呆"}.get(kind, kind)

    # ---------- 她跟人说起的时候 ----------

    @filter.llm_tool(name="my_alone_time")
    async def my_alone_time(self, event: AstrMessageEvent, limit: int = 3):
        """你自己最近独处时干了什么（看了什么电影、读了什么书、想了什么）。
        被问「你刚才在干嘛」「你平时自己都做什么」时用。"""
        try:
            rows = await self.store.recent_diary(limit=max(1, min(10, int(limit or 3))))
            if not rows:
                return "最近还没自己找过事做。"
            lines = []
            for r in rows:
                ts = time.strftime("%m-%d %H:%M", time.localtime(float(r["at"])))
                lines.append(f"- {ts} {self._kind_cn(r['kind'])}《{r['title']}》：{r['text'][:120]}")
            return "\n".join(lines)
        except Exception as e:
            return f"想不太起来了（{e!r}）"

    @filter.on_llm_request()
    async def _inject_recent(self, event: AstrMessageEvent, req: ProviderRequest) -> None:
        if not bool(self.conf.get("inject_recent_enabled", True)):
            return
        try:
            rows = await self.store.recent_diary(limit=1, max_age_hours=48)
            if not rows:
                return
            r = rows[0]
            text = (
                f"（你最近独处时{self._kind_cn(r['kind'])}《{r['title']}》：{str(r['text'])[:200]}"
                "。是你自己愿意做的，不用特意提。）"
            )
            try:
                from astrbot.core.agent.message import TextPart

                req.extra_user_content_parts.append(TextPart(text=text).mark_as_temp())
            except Exception:
                pass
        except Exception as e:
            logger.debug(f"[alone] 注入独处记录失败: {e!r}")

    @filter.command("独处")
    async def cmd_alone(self, event: AstrMessageEvent):
        """看看自己独处时都做了什么；加「来一次」就现在自己找点事做。"""
        msg = str(getattr(event, "message_str", "") or "")
        if "来" in msg or "开始" in msg:
            yield event.plain_result(await self._run_session(trigger="manual"))
            return
        try:
            rows = await self.store.recent_diary(limit=5)
            if not rows:
                yield event.plain_result("这几天没自己找事做。")
                return
            lines = ["我最近独处时："]
            for r in rows:
                ts = time.strftime("%m-%d %H:%M", time.localtime(float(r["at"])))
                lines.append(f"  {ts} {self._kind_cn(r['kind'])}《{r['title']}》：{str(r['text'])[:80]}")
            ok, why = self._idle_now()
            lines.append(f"（现在独处条件：{'满足' if ok else why}）")
            yield event.plain_result("\n".join(lines))
        except Exception as e:
            yield event.plain_result(f"想不起来了：{e!r}")
