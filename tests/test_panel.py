"""日志面板用查询：统计 / 筛选 / 分页。"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(ROOT))
sys.path.insert(0, ROOT)

from Humanlike_AloneTime.core.store import AloneStore  # noqa: E402
from Humanlike_AloneTime.core import page_api  # noqa: E402


class TestPanelStore(unittest.TestCase):
    def test_stats_page_filters(self):
        async def run():
            path = os.path.join(tempfile.gettempdir(), "alone_panel_t.db")
            if os.path.exists(path):
                os.remove(path)
            s = AloneStore(path)
            await s.initialize()
            now = time.time()
            await s.add_diary("watch", "测试电影", "看了一段", at=now - 300)
            await s.add_diary("read", "心学", "心里静下来了", at=now - 200)
            await s.add_diary("read", "论语", "要真诚", at=now - 100)
            await s.add_diary("think", "发呆的时候", "脑子空空的", at=now - 50)
            await s.add_lesson("read", "心学", "遇事要有平常心", at=now - 199)
            await s.ensure_film("/x/a.mp4", "测试电影", 100)
            await s.update_film("/x/a.mp4", position=50, finished=0, updated_at=now)
            await s.ensure_book("/x/a.txt", "心学", 1000)
            await s.update_book("/x/a.txt", cursor=500, updated_at=now)

            stats = await s.diary_stats()
            self.assertEqual(stats["total"], 4)
            self.assertEqual(stats["by_kind"], {"watch": 1, "read": 2, "think": 1})
            self.assertEqual(stats["lessons_total"], 1)
            self.assertEqual(stats["films_total"], 1)
            self.assertEqual(stats["books_total"], 1)

            p1 = await s.diary_page(limit=2, offset=0)
            self.assertEqual(p1["total"], 4)
            self.assertEqual(len(p1["items"]), 2)
            self.assertTrue(p1["has_more"])
            self.assertEqual(p1["items"][0]["title"], "发呆的时候")

            p2 = await s.diary_page(kind="read", limit=10)
            self.assertEqual(p2["total"], 2)
            self.assertEqual([x["title"] for x in p2["items"]], ["论语", "心学"])

            p3 = await s.diary_page(q="心学")
            self.assertEqual(p3["total"], 1)
            self.assertEqual(p3["items"][0]["title"], "心学")

            p4 = await s.diary_page(q="%")
            self.assertEqual(p4["total"], 0)

            os.remove(path)

        asyncio.run(run())

    def test_api_helpers(self):
        row = {"id": 1, "at": time.time(), "kind": "read", "title": "心学", "text": "abc", "interrupted": 1}
        it = page_api._diary_item(row, "平常心")
        self.assertEqual(it["kind_cn"], "读书")
        self.assertEqual(it["lesson"], "平常心")
        self.assertTrue(it["interrupted"])
        self.assertEqual(page_api._pct(50, 100), 50.0)
        self.assertEqual(page_api._pct(0, 0), 0.0)


if __name__ == "__main__":
    unittest.main()
