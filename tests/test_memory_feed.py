"""把独处日记写进记忆库的测试。"""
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

from Humanlike_AloneTime.core.memory_feed import diary_content, feed_diary_to_memory  # noqa: E402


class TestMemoryFeed(unittest.TestCase):
    def test_content(self):
        text = diary_content("read", "论语", "要真诚")
        self.assertIn("今天电脑空着", text)
        self.assertIn("论语", text)
        self.assertIn("要真诚", text)

    def test_feed_to_temp_memory(self):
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
            mid = await feed_diary_to_memory(alone, "watch", "测试电影", "这一段有意思")
            self.assertTrue(mid)
            atom = await mem.get_atom(int(mid))
            self.assertIsNotNone(atom)
            self.assertIn("测试电影", atom.content)
            self.assertEqual(atom.metadata.get("origin"), "alone_time")

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
