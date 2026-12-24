"""合并后：「学点东西」是独处活动的一种，学习结果进独处日志。"""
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

from Humanlike_AloneTime.core.learning_store import LearningStore  # noqa: E402
from Humanlike_AloneTime.core.engine import ActivityResult, AloneEngine, recent_activity_text  # noqa: E402
from Humanlike_AloneTime.core.memory_feed import diary_content  # noqa: E402
from Humanlike_AloneTime.core.store import AloneStore  # noqa: E402
from Humanlike_AloneTime.main import AloneTime  # noqa: E402


class _Ctx:
    def get_using_provider(self):
        return None

    def get_config(self):
        return {}

    def get_llm_tool_manager(self):
        class M:
            def get_full_tool_set(self):
                from astrbot.core.agent.tool import ToolSet

                return ToolSet()

        return M()


class _FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    async def chat(self, system, user, temperature=0.7):
        self.calls.append(user)
        return self.replies.pop(0) if self.replies else "嗯，就这样。"


class TestStudyAsAloneActivity(unittest.TestCase):
    def test_engine_offers_study(self):
        async def run():
            d = tempfile.mkdtemp()
            s = AloneStore(os.path.join(d, "alone.db"))
            await s.initialize()
            llm = _FakeLLM(["1"])
            eng = AloneEngine(store=s, llm=llm, conf={"movie_dirs": "", "book_dirs": ""}, data_dir=d)
            called = []

            async def handler():
                called.append(True)
                return ActivityResult("study", "光的折射", "今天弄明白了……")

            res = await eng.run(study_available=True, study_handler=handler)
            self.assertTrue(called)
            self.assertIsNotNone(res)
            self.assertEqual(res.kind, "study")
            self.assertIn("学点东西", llm.calls[0])
            self.assertEqual(recent_activity_text([{"kind": "study", "title": "光的折射"}]), "学了点东西「光的折射」")

        asyncio.run(run())

    def test_study_unavailable_not_offered(self):
        async def run():
            d = tempfile.mkdtemp()
            s = AloneStore(os.path.join(d, "alone.db"))
            await s.initialize()
            llm = _FakeLLM(["一个人待着也挺好。"])
            eng = AloneEngine(
                store=s, llm=llm,
                conf={"movie_dirs": "", "book_dirs": "", "tinker_enabled": False},
                data_dir=d,
            )
            res = await eng.run(study_available=False, study_handler=None)
            self.assertEqual(res.kind, "think")

        asyncio.run(run())

    def test_learning_pass_returns_result_and_marks_state(self):
        async def run():
            d = tempfile.mkdtemp()
            p = AloneTime(_Ctx(), {
                "study_in_alone": True,
                "need_threshold": 0.6,
                "growth_per_hour": 0.05,
                "daily_cap": 3,
            })
            p.learning_store = LearningStore(os.path.join(d, "learning.db"))
            await p.learning_store.initialize()
            await p.learning_store.set_state(1.0)

            async def fake_pick():
                return "为什么天是蓝的"

            async def fake_study(topic, event=None, *, source="self", depth=None):
                return {"topic": topic, "notes": ["瑞利散射", "短波更容易散开"], "opinion": "难怪傍晚是红的"}

            p._pick_topic = fake_pick
            p._study_with_tools = fake_study

            self.assertTrue(await p._study_ready())
            res = await p._study_activity()
            self.assertIsNotNone(res)
            self.assertEqual(res.kind, "study")
            self.assertEqual(res.title, "为什么天是蓝的")
            self.assertIn("瑞利散射", res.diary)
            self.assertIn("我的看法", res.diary)
            state = await p.learning_store.get_state()
            self.assertGreater(float(state.get("studies_total") or 0), 0)
            self.assertGreater(float(state.get("last_study_at") or 0), 0)

        asyncio.run(run())

    def test_study_ready_respects_switch_and_threshold(self):
        async def run():
            d = tempfile.mkdtemp()
            p = AloneTime(_Ctx(), {"study_in_alone": True, "need_threshold": 0.6})
            p.learning_store = LearningStore(os.path.join(d, "learning.db"))
            await p.learning_store.initialize()
            await p.learning_store.set_state(0.1)
            self.assertFalse(await p._study_ready())
            await p.learning_store.set_state(1.0)
            self.assertTrue(await p._study_ready())
            p.conf["study_in_alone"] = False
            self.assertFalse(await p._study_ready())

        asyncio.run(run())

    def test_study_diary_content(self):
        text = diary_content("study", "为什么天是蓝的", "今天弄明白了：瑞利散射")
        self.assertIn("学了一点东西", text)
        self.assertIn("为什么天是蓝的", text)


if __name__ == "__main__":
    unittest.main()
