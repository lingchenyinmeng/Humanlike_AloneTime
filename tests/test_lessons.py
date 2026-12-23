"""独处收获：解析、存入、进知识库。"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(ROOT))
sys.path.insert(0, ROOT)

from Humanlike_AloneTime.core import memory_feed  # noqa: E402
from Humanlike_AloneTime.core.engine import split_diary_and_lesson  # noqa: E402
from Humanlike_AloneTime.core.store import AloneStore  # noqa: E402


class TestLessonParse(unittest.TestCase):
    def test_split(self):
        d, l = split_diary_and_lesson("这一段心里静了点。\n收获：遇事要有平常心")
        self.assertEqual(d, "这一段心里静了点。")
        self.assertEqual(l, "遇事要有平常心")

    def test_no_lesson(self):
        d, l = split_diary_and_lesson("只有感想")
        self.assertEqual(d, "只有感想")
        self.assertEqual(l, "")

    def test_none_lesson(self):
        d, l = split_diary_and_lesson("读完有点感受。收获：无")
        self.assertEqual(d, "读完有点感受。")
        self.assertEqual(l, "")


class TestLessonStore(unittest.TestCase):
    def test_add_and_recent(self):
        async def run():
            p = os.path.join(tempfile.gettempdir(), "alone_lessons_t.db")
            if os.path.exists(p):
                os.remove(p)
            s = AloneStore(p)
            await s.initialize()
            await s.add_lesson("read", "心学", "遇事要有平常心")
            rows = await s.recent_lessons(3, max_age_days=7)
            self.assertEqual(rows[0]["text"], "遇事要有平常心")
            os.remove(p)

        asyncio.run(run())


class TestKnowledgeFeed(unittest.TestCase):
    def test_content_and_feed(self):
        async def run():
            from Humanlike_Memory.core.store import MemoryStore

            root = tempfile.mkdtemp()
            pd = os.path.join(root, "plugin_data")
            alone = os.path.join(pd, "Humanlike_AloneTime")
            mdir = os.path.join(pd, "Humanlike_Memory")
            os.makedirs(alone)
            os.makedirs(mdir)
            os.makedirs(os.path.join(root, "config"))
            mem = MemoryStore(os.path.join(mdir, "memory.db"), {})
            await mem.initialize()
            text = memory_feed.knowledge_content("read", "心学", "心里静下来了", "遇事要有平常心")
            self.assertIn("收获：遇事要有平常心", text)
            kid = await memory_feed.feed_today_to_knowledge(alone, "read", "心学", "心里静下来了", lesson="遇事要有平常心")
            self.assertTrue(kid)
            async with mem._connect() as db:
                cur = await db.execute("SELECT category, source, content FROM knowledge WHERE id=?", (int(kid),))
                row = await cur.fetchone()
            self.assertEqual(row["category"], "self")
            self.assertIn("遇事要有平常心", row["content"])

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
