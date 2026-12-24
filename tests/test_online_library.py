"""开源网络找书/找片：候选解析、下载入库、zip 安全解压、无字幕简介兜底。"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(ROOT))
sys.path.insert(0, ROOT)

from Humanlike_AloneTime.core import online_library as OL  # noqa: E402
from Humanlike_AloneTime.core.engine import AloneEngine  # noqa: E402
from Humanlike_AloneTime.core.media import find_ffmpeg  # noqa: E402
from Humanlike_AloneTime.core.store import AloneStore  # noqa: E402


class _FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    async def chat(self, system, prompt, temperature=0.8):
        self.calls.append(prompt)
        return self.replies.pop(0) if self.replies else "嗯。"


class TestOnlinePrimitives(unittest.TestCase):
    def test_url_allowlist(self):
        self.assertEqual(OL._check_url("https://media.w3.org/a.mp4"), "https://media.w3.org/a.mp4")
        for bad in ("http://media.w3.org/a.mp4", "https://example.com/x.mp4", "file:///C:/x"):
            with self.assertRaises(ValueError):
                OL._check_url(bad)

    def test_gutendex_candidate_picks_text(self):
        b = {
            "id": 23962,
            "title": "西遊記",
            "authors": [{"name": "Wu, Cheng'en"}],
            "subjects": ["Chinese fiction"],
            "formats": {
                "text/html": "https://www.gutenberg.org/ebooks/23962.html",
                "text/plain; charset=utf-8": "https://www.gutenberg.org/ebooks/23962.txt.utf-8",
                "application/epub+zip": "https://www.gutenberg.org/ebooks/23962.epub3.images",
            },
        }
        c = OL._parse_gutendex_candidate(b, "zh")
        self.assertEqual(c["id"], "gutenberg_23962")
        self.assertEqual(c["ext"], ".txt")
        self.assertTrue(c["url"].endswith(".txt.utf-8"))
        self.assertEqual(c["title"], "西遊記")

    def test_gutendex_epub_fallback(self):
        b = {
            "id": 7,
            "title": "x",
            "formats": {"application/epub+zip": "https://www.gutenberg.org/ebooks/7.epub3.images"},
        }
        c = OL._parse_gutendex_candidate(b, "en")
        self.assertEqual(c["ext"], ".epub")

    def test_seed_books_and_movies(self):
        self.assertTrue(any(x["language"] == "zh" for x in OL.SEED_BOOKS))
        self.assertTrue(any(x["id"] == "sintel_trailer" for x in OL.SEED_MOVIES))
        self.assertIn("西遊記", [x["title"] for x in OL.SEED_BOOKS])

    def test_strip_gutenberg_boilerplate(self):
        p = os.path.join(tempfile.mkdtemp(), "book.txt")
        body = "正文第一段。" + "这是一本公版小说的正文。" * 100
        with open(p, "w", encoding="utf-8") as f:
            f.write(
                "The Project Gutenberg eBook of 某书\n\n"
                "*** START OF THE PROJECT GUTENBERG EBOOK 某书 ***\n"
                + body
                + "\n*** END OF THE PROJECT GUTENBERG EBOOK 某书 ***\n"
                "License text"
            )
        OL._strip_gutenberg_boilerplate(p)
        got = open(p, encoding="utf-8").read()
        self.assertTrue(got.startswith("正文第一段。"))
        self.assertNotIn("Project Gutenberg", got)
        self.assertNotIn("License text", got)


class TestOnlineLibrary(unittest.TestCase):
    def test_discover_books_falls_back_to_seeds(self):
        async def run():
            d = tempfile.mkdtemp()
            s = AloneStore(os.path.join(d, "alone.db"))
            await s.initialize()
            lib = OL.OnlineLibrary(s, {"online_enabled": True, "online_book_languages": "zh"}, d)

            async def boom(lang):
                raise TimeoutError("blocked")

            lib._discover_gutendex = boom
            cands = await lib.discover_books()
            self.assertTrue(cands)
            self.assertTrue(all(c["id"].startswith("gutenberg_") for c in cands))
            self.assertTrue(all(c["ext"] == ".txt" for c in cands))

        asyncio.run(run())

    def test_ensure_book_with_mocked_download(self):
        async def run():
            d = tempfile.mkdtemp()
            s = AloneStore(os.path.join(d, "alone.db"))
            await s.initialize()
            lib = OL.OnlineLibrary(s, {"online_enabled": True}, d)
            cands = [
                {"id": "gutenberg_1", "title": "测试书一", "url": "https://www.gutenberg.org/ebooks/1.txt.utf-8", "ext": ".txt"},
                {"id": "gutenberg_2", "title": "测试书二", "url": "https://www.gutenberg.org/ebooks/2.txt.utf-8", "ext": ".txt"},
            ]
            lib.discover_books = lambda: asyncio.sleep(0, result=cands)

            def fake_download(cand):
                p = os.path.join(lib.book_dir, cand["id"] + ".txt")
                os.makedirs(lib.book_dir, exist_ok=True)
                open(p, "w", encoding="utf-8").write("正文" * 1000)
                return p

            lib._download_book_sync = fake_download
            chosen = []

            async def chooser(list_):
                chosen.append([c["id"] for c in list_])
                return 1

            got = await lib.ensure_book(chooser=chooser)
            self.assertTrue(got and os.path.isfile(got))
            self.assertEqual(chosen[0], ["gutenberg_1", "gutenberg_2"])
            rows = await s.list_books()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["title"], "测试书二")
            seen = await lib._seen("books")
            self.assertIn("gutenberg_2", seen)

        asyncio.run(run())

    def test_ensure_movie_with_mocked_download(self):
        async def run():
            d = tempfile.mkdtemp()
            s = AloneStore(os.path.join(d, "alone.db"))
            await s.initialize()
            lib = OL.OnlineLibrary(s, {"online_enabled": True}, d)
            cands = [
                {"id": "sintel_trailer", "title": "Sintel（预告）", "url": "https://media.w3.org/2010/05/sintel/trailer.mp4", "size_mb": 5},
            ]

            async def get_movies():
                return cands

            lib.discover_movies = get_movies

            def fake_download(cand):
                os.makedirs(lib.movie_dir, exist_ok=True)
                p = os.path.join(lib.movie_dir, "sintel_trailer.mp4")
                open(p, "wb").write(b"fake video")
                OL.OnlineLibrary._write_sidecar(p, cand)
                return p

            lib._download_movie_sync = fake_download
            got = await lib.ensure_movie()
            self.assertTrue(got and os.path.isfile(got))
            rows = await s.list_films()
            self.assertEqual(rows[0]["title"], "Sintel（预告）")
            self.assertEqual(OL.read_sidecar(got)["id"], "sintel_trailer")

        asyncio.run(run())

    def test_zip_extract_ignores_traversal(self):
        d = tempfile.mkdtemp()
        zp = os.path.join(d, "src.zip")
        with zipfile.ZipFile(zp, "w") as z:
            z.writestr("../evil.mp4", b"x" * 100)
            z.writestr("folder/good.mp4", b"y" * 1000)
            z.writestr("readme.txt", "not video")
        lib = OL.OnlineLibrary(None, {}, d)
        out_base = os.path.join(d, "out", "movie")
        os.makedirs(os.path.dirname(out_base), exist_ok=True)
        got = lib._extract_video_sync(zp, out_base, 2000)
        self.assertEqual(got, out_base + ".mp4")
        self.assertEqual(os.path.getsize(got), 1000)
        self.assertFalse(os.path.exists(os.path.join(d, "out", "evil.mp4")))
        self.assertFalse(os.path.exists(os.path.join(d, "evil.mp4")))

    def test_watch_uses_description_fallback(self):
        async def run():
            d = tempfile.mkdtemp()
            s = AloneStore(os.path.join(d, "alone.db"))
            await s.initialize()
            md = os.path.join(d, "online", "movies")
            os.makedirs(md, exist_ok=True)
            vp = os.path.join(md, "sintel_trailer.mp4")
            open(vp, "wb").write(b"not a real video")
            with open(vp + ".info.json", "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "title": "Sintel（预告）",
                        "description": "一个少女在荒凉世界里寻找她的小龙伙伴。",
                        "license": "CC BY 3.0",
                        "source": "Blender Studio / W3C 开放媒体",
                    },
                    f,
                    ensure_ascii=False,
                )
            await s.ensure_film(vp, "Sintel（预告）", duration=40)
            film = (await s.list_films())[0]
            llm = _FakeLLM(["看完这段介绍，我想起自己也丢过很重要的东西。\n收获：别等失去了才去找。"])
            cfg = {
                "movie_dirs": "",
                "book_dirs": "",
                "tinker_enabled": False,
                "online_enabled": False,
                "player_enabled": False,
                "watch_chunk_seconds": 20,
            }
            eng = AloneEngine(store=s, llm=llm, conf=cfg, data_dir=d)
            with patch.object(OL, "read_sidecar", OL.read_sidecar), patch(
                "Humanlike_AloneTime.core.engine.media.find_ffmpeg", lambda *_: ""
            ), patch(
                "Humanlike_AloneTime.core.engine.media.find_asr", lambda *_: ""
            ):
                res = await eng._watch({"films": [film]}, "")
            self.assertIsNotNone(res)
            self.assertEqual(res.kind, "watch")
            self.assertIn("丢过", res.diary)
            self.assertIn("别等失去", res.lesson)
            self.assertIn("从简介里看到", llm.calls[0])
            self.assertIn("少女", llm.calls[0])
            self.assertIn("CC BY 3.0", llm.calls[0])

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
