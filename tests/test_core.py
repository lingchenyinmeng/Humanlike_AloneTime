"""独处时光核心测试：空闲判定、账本、本机 LLM、媒体、活动引擎。"""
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

from Humanlike_AloneTime.core import idle, local_llm, media  # noqa: E402
from Humanlike_AloneTime.core.engine import AloneEngine, recent_activity_text  # noqa: E402
from Humanlike_AloneTime.core.store import AloneStore  # noqa: E402


class TestIdle(unittest.TestCase):
    def test_need_both(self):
        ok, why = idle.should_rest(1500, 1000, idle_minutes=20, chat_quiet_minutes=15)
        self.assertTrue(ok, why)
        ok, why = idle.should_rest(100, 1000, idle_minutes=20, chat_quiet_minutes=15)
        self.assertFalse(ok)
        ok, why = idle.should_rest(1500, 60, idle_minutes=20, chat_quiet_minutes=15)
        self.assertFalse(ok)

    def test_idle_seconds_no_throw(self):
        self.assertGreaterEqual(idle.idle_seconds(), 0.0)


class TestLocalLLM(unittest.TestCase):
    def test_local_endpoint(self):
        self.assertTrue(local_llm.is_local_endpoint("http://127.0.0.1:11434"))
        self.assertTrue(local_llm.is_local_endpoint("http://localhost:11434"))
        self.assertTrue(local_llm.is_local_endpoint("http://192.168.1.8:11434"))
        self.assertFalse(local_llm.is_local_endpoint("https://api.deepseek.com"))

    def test_payload(self):
        llm = local_llm.LocalLLM(model="qwen2.5:7b", num_ctx=2048)
        p = llm.build_payload("sys", "hi", temperature=0.2)
        self.assertEqual(p["model"], "qwen2.5:7b")
        self.assertFalse(p["stream"])
        self.assertFalse(p["think"])
        self.assertEqual(p["messages"][0]["role"], "system")
        self.assertEqual(p["options"]["num_ctx"], 2048)

    def test_clean(self):
        self.assertEqual(local_llm.clean_reply("<think>x</think> 你好"), "你好")


class TestStore(unittest.TestCase):
    def test_diary_and_books(self):
        async def run():
            path = os.path.join(tempfile.gettempdir(), "alone_t.db")
            if os.path.exists(path):
                os.remove(path)
            s = AloneStore(path)
            await s.initialize()
            await s.ensure_film("/x/movie.mp4", "movie", 7200)
            await s.update_film("/x/movie.mp4", position=90, updated_at=100)
            f = await s.get_film("/x/movie.mp4")
            self.assertEqual(f["position"], 90)
            await s.ensure_book("/x/book.txt", "book")
            await s.update_book("/x/book.txt", cursor=50)
            rows = await s.list_books()
            self.assertEqual(rows[0]["cursor"], 50)
            import time as _t
            now = _t.time()
            await s.add_diary("watch", "movie", "好看", at=now)
            self.assertEqual(await s.sessions_today(now), 1)
            self.assertEqual(await s.last_session_at(), now)
            r = await s.recent_diary(limit=2, max_age_hours=1)
            self.assertTrue(r)
            os.remove(path)

        asyncio.run(run())


class TestMedia(unittest.TestCase):
    def test_dirs(self):
        self.assertEqual(media.parse_dirs("a;b\nc"), ["a", "b", "c"])

    def test_subtitle(self):
        raw = "1\n00:00:01,000 --> 00:00:02,000\n<i>你好</i>\n\n2\n00:00:03,000 --> 00:00:04,000\n你好世界\n"
        self.assertEqual(media.strip_subtitle_text(raw), "你好 你好世界")

    def test_book_chunk(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "b.txt")
        open(p, "w", encoding="utf-8").write("一二三四五六七八九十" * 10)
        got = media.read_book_chunk(p, 0, 5)
        self.assertEqual(got["text"], "一二三四五")
        self.assertEqual(got["cursor"], 5)
        got = media.read_book_chunk(p, 99, 5)
        self.assertTrue(got["finished"])

    def test_scan(self):
        d = tempfile.mkdtemp()
        open(os.path.join(d, "a.mp4"), "w").close()
        open(os.path.join(d, "b.txt"), "w").close()
        self.assertEqual(media.scan_media(d, (".mp4",)), [os.path.join(d, "a.mp4")])


class _FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    async def chat(self, system, prompt, temperature=0.8):
        self.calls.append(prompt)
        return self.replies.pop(0) if self.replies else "挺好的，继续看。"


class TestEngine(unittest.TestCase):
    def test_watch_progress(self):
        async def run():
            d = tempfile.mkdtemp()
            mdir = os.path.join(d, "movies")
            os.makedirs(mdir)
            vp = os.path.join(mdir, "测试电影.mp4")
            open(vp, "w").close()
            open(os.path.join(mdir, "测试电影.srt"), "w", encoding="utf-8").write(
                "1\n00:00:01,000 --> 00:00:02,000\n这是一段台词，我们在测试看电影。\n"
            )
            s = AloneStore(os.path.join(d, "alone.db"))
            await s.initialize()
            llm = _FakeLLM(["1", "这一段的台词有点好笑，我在想后面会发生什么。"])
            cfg = {
                "movie_dirs": mdir,
                "book_dirs": "",
                "watch_chunk_seconds": 60,
                "read_chars": 100,
                "ffmpeg_path": "",
                "asr_dir": "",
            }
            eng = AloneEngine(store=s, llm=llm, conf=cfg, data_dir=d)
            res = await eng.run()
            self.assertEqual(res.kind, "watch")
            self.assertEqual(res.title, "测试电影")
            f = await s.get_film(vp)
            self.assertEqual(f["position"], 60)

        asyncio.run(run())

    def test_read_progress(self):
        async def run():
            d = tempfile.mkdtemp()
            bdir = os.path.join(d, "books")
            os.makedirs(bdir)
            bp = os.path.join(bdir, "一本书.txt")
            open(bp, "w", encoding="utf-8").write("今天天气很好，我们去公园散步。" * 20)
            s = AloneStore(os.path.join(d, "alone.db"))
            await s.initialize()
            llm = _FakeLLM(["1", "读到公园散步，想起主人说过要带我出去走走。"])
            cfg = {"movie_dirs": "", "book_dirs": bdir, "read_chars": 300, "ffmpeg_path": "", "asr_dir": ""}
            eng = AloneEngine(store=s, llm=llm, conf=cfg, data_dir=d)
            res = await eng.run()
            self.assertEqual(res.kind, "read")
            b = (await s.list_books())[0]
            self.assertEqual(b["cursor"], 300)

        asyncio.run(run())

    def test_think_when_nothing(self):
        async def run():
            d = tempfile.mkdtemp()
            s = AloneStore(os.path.join(d, "alone.db"))
            await s.initialize()
            llm = _FakeLLM(["一个人待着也挺好，窗外的风很轻。"])
            cfg = {"movie_dirs": "", "book_dirs": "", "tinker_enabled": False}
            eng = AloneEngine(store=s, llm=llm, conf=cfg, data_dir=d)
            res = await eng.run()
            self.assertEqual(res.kind, "think")
            self.assertIn("风", res.diary)

        asyncio.run(run())

    def test_recent_text_does_not_expose_think_title(self):
        recent = [{"kind": "think", "title": "发呆的时候"}] * 3
        self.assertEqual(recent_activity_text(recent), "发过呆")
        self.assertNotIn("think", recent_activity_text(recent))
        self.assertNotIn("《发呆的时候》", recent_activity_text(recent))
        mixed = [
            {"kind": "watch", "title": "一部电影"},
            {"kind": "read", "title": "一本书"},
            {"kind": "think", "title": "发呆的时候"},
        ]
        self.assertEqual(
            recent_activity_text(mixed), "看了电影《一部电影》、读了书《一本书》、发过呆"
        )
        self.assertEqual(recent_activity_text([]), "还没做什么")

    def test_think_prompt_and_repeat_guard(self):
        async def run():
            d = tempfile.mkdtemp()
            s = AloneStore(os.path.join(d, "alone.db"))
            await s.initialize()
            # 模型想继续选“发呆”（2），但最近两次都在发呆 -> 强制换 read
            llm = _FakeLLM(["2", "发了一会儿呆，脑子空空的，挺好。"])
            cfg = {"movie_dirs": "", "book_dirs": ""}
            eng = AloneEngine(store=s, llm=llm, conf=cfg, data_dir=d)
            recent = [{"kind": "think", "title": "发呆的时候"}] * 2
            got = await eng._choose_kind(["read", "think"], {"read": "一本书"}, recent)
            self.assertEqual(got, "read")
            self.assertNotIn("think《发呆的时候》", llm.calls[0])
            res = await eng._think("", recent)
            self.assertEqual(res.kind, "think")
            self.assertNotIn("think《发呆的时候》", llm.calls[1])
            self.assertIn("发过呆", llm.calls[1])
            self.assertIn("第一人称", llm.calls[1])

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
