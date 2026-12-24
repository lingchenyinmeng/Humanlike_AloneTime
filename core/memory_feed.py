"""把独处日记写进 Humanlike_Memory 的 memory.db：一条事件原子 + 一条知识库记录。"""
from __future__ import annotations

import json
import os
import sys
import time

_KIND_PREFIX = {
    "watch": "今天电脑空着的时候，我自己看了电影《{title}》的一段：",
    "read": "今天电脑空着的时候，我自己读了《{title}》：",
    "think": "今天电脑空着的时候，我自己待了一会儿，心里想：",
    "study": "今天电脑空着的时候，我自己学了一点东西「{title}」：",
    "tinker": "今天电脑空着的时候，我自己瞎摆弄了一阵：",
}
_KIND_CN = {"watch": "看了电影", "read": "读了书", "think": "发了会儿呆", "study": "学了一点东西", "tinker": "瞎摆弄了一阵"}


def diary_content(kind: str, title: str, diary: str, lesson: str = "") -> str:
    prefix = _KIND_PREFIX.get(str(kind or ""), "今天电脑空着的时候，我自己待了一会儿：")
    text = prefix.format(title=str(title or "").strip()) + str(diary or "").strip()
    if str(lesson or "").strip():
        text += " 收获：" + str(lesson).strip()
    return text[:600]


def knowledge_content(kind: str, title: str, diary: str, lesson: str = "", at: float | None = None) -> str:
    """放进知识库的「今天做了什么」：带日期、书名/片名、感想和收获。"""
    day = time.strftime("%Y-%m-%d", time.localtime(float(at or time.time())))
    what = _KIND_CN.get(str(kind or ""), "待了一会儿")
    text = f"{day} 电脑空着的时候，我自己{what}"
    if title:
        if kind == "think":
            text += f"：{title}"
        elif kind == "study":
            text += f"「{title}」"
        else:
            text += f"《{title}》"
    text += f"：{str(diary or '').strip()}"
    if str(lesson or "").strip():
        text += f"；收获：{str(lesson).strip()}"
    return text[:480]


def _paths(alone_data_dir: str):
    pd = os.path.dirname(os.path.abspath(alone_data_dir))  # ...\plugin_data
    db = os.path.join(pd, "Humanlike_Memory", "memory.db")
    data_dir = os.path.dirname(pd)  # ...\data
    cfg = os.path.join(data_dir, "config", "Humanlike_Memory_config.json")
    plugins = os.path.join(data_dir, "plugins")
    return db, cfg, plugins


def _memory_store(alone_data_dir: str):
    db, cfg_path, plugins = _paths(alone_data_dir)
    if not os.path.isfile(db):
        return None, None
    if plugins not in sys.path:
        sys.path.insert(0, plugins)
    from Humanlike_Memory.core.store import MemoryStore

    conf = {}
    try:
        if os.path.isfile(cfg_path):
            conf = json.load(open(cfg_path, encoding="utf-8-sig"))
    except Exception:
        conf = {}
    return MemoryStore(db, conf), db


async def feed_diary_to_memory(
    alone_data_dir: str,
    kind: str,
    title: str,
    diary: str,
    *,
    lesson: str = "",
    at: float | None = None,
    importance: float = 0.6,
) -> int | None:
    """把一次独处写进她的长期记忆（事件原子）；失败返回 None（不抛）。"""
    try:
        store, _ = _memory_store(alone_data_dir)
        if store is None:
            return None
        from Humanlike_Memory.core.models import Atom, AtomStatus

        now = float(at or time.time())
        content = diary_content(kind, title, diary, lesson)
        if not content:
            return None
        atom = Atom(
            content=content,
            mtype="fact",
            nature="fact",
            nature_conf=0.7,
            nature_source="external",
            nature_reason="独处时自己记下的事",
            nature_by="rule",
            evidence="亲历",
            source="private",
            with_owner=False,
            status=AtomStatus.ACTIVE.value,
            importance=float(importance),
            level=3,
            level_by="rule",
            said_at=now,
            create_time=now,
            session_id="alone_time",
            partition_key="alone_time",
            topic="独处",
            metadata={
                "origin": "alone_time",
                "kind": str(kind),
                "title": str(title),
                "lesson": str(lesson or "")[:120],
            },
        )
        ids = await store.add_atoms([atom], enable_dedup=True)
        return int(ids[0]) if ids else None
    except Exception:
        return None


async def feed_today_to_knowledge(
    alone_data_dir: str,
    kind: str,
    title: str,
    diary: str,
    *,
    lesson: str = "",
    at: float | None = None,
) -> int | None:
    """把「今天做了什么」写进知识库（category=self，source=独处时光）。失败返回 None。"""
    try:
        store, _ = _memory_store(alone_data_dir)
        if store is None:
            return None
        content = knowledge_content(kind, title, diary, lesson, at=at)
        if not content:
            return None
        return int(await store.add_knowledge(
            content,
            category="self",
            source="独处时光",
            confidence=0.7,
        ) or 0) or None
    except Exception:
        return None
