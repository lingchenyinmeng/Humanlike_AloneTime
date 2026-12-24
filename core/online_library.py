"""从开源网络自己找下一本书 / 下一部电影。

只用**公版书与开源授权电影**，不去抓盗版站：
- 书：Project Gutenberg 公版书（Gutendex 目录；失败时用内置 Gutenberg 公版书目）
- 电影：Blender Studio 开源电影 / W3C 开放媒体（W3C 直链 + NLUUG Blender 镜像）
  都是 CC-BY 或公版，允许下载与观看。

找到后下载到 plugin_data/Humanlike_AloneTime/online/{books,movies}/，
并在旁边写一个 *.info.json（标题、简介、来源、授权），
独处引擎会把它加入本地片库/书库；`_watch` 在没字幕时会用简介兜底。
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import re
import shutil
import time
import urllib.request
import zipfile
from urllib.parse import urljoin, urlparse

from astrbot.api import logger

USER_AGENT = "Humanlike_AloneTime/2.1 (public-domain/open-media library)"
GUTENDEX_API = "https://gutendex.com/books/"
NLUUG_MOVIES = "https://ftp.nluug.nl/pub/graphics/blender/demo/movies/"
ALLOWED_HOSTS = {
    "gutendex.com",
    "www.gutenberg.org",
    "gutenberg.org",
    "ftp.nluug.nl",
    "media.w3.org",
}
ALLOWED_IMAGE = (".jpg", ".jpeg", ".png")
ALLOWED_VIDEO = (".mp4", ".webm", ".mkv", ".mov", ".m4v", ".avi")
ALLOWED_BOOK = (".txt", ".epub")

# ---------- 内置兜底：Project Gutenberg 公版中文/英文小说 ----------

SEED_BOOKS: list[dict] = [
    {"id": "23962", "title": "西遊記", "author": "吳承恩", "language": "zh", "subjects": "中国古典神魔小说"},
    {"id": "24264", "title": "紅樓夢", "author": "曹雪芹", "language": "zh", "subjects": "中国古典世情小说"},
    {"id": "23950", "title": "三國志演義", "author": "羅貫中", "language": "zh", "subjects": "中国古典历史小说"},
    {"id": "23863", "title": "水滸傳", "author": "施耐庵", "language": "zh", "subjects": "中国古典英雄传奇"},
    {"id": "23818", "title": "鏡花緣", "author": "李汝珍", "language": "zh", "subjects": "中国古典神怪小说"},
    {"id": "23850", "title": "老殘遊記", "author": "劉鶚", "language": "zh", "subjects": "晚清谴责小说"},
    {"id": "23835", "title": "隋唐演義", "author": "褚人穫", "language": "zh", "subjects": "中国古典历史演义"},
    {"id": "23824", "title": "說唐", "author": "羅貫中", "language": "zh", "subjects": "中国古典历史演义"},
    {"id": "23877", "title": "玉嬌梨", "author": "天花藏主人", "language": "zh", "subjects": "中国古典才子佳人小说"},
    {"id": "23825", "title": "施公案", "author": "佚名", "language": "zh", "subjects": "中国古典公案小说"},
    {"id": "23867", "title": "斬鬼傳", "author": "劉璋", "language": "zh", "subjects": "中国古典神怪小说"},
    {"id": "23865", "title": "恨海", "author": "吳趼人", "language": "zh", "subjects": "晚清言情小说"},
    {"id": "23843", "title": "明月台", "author": "翁桂", "language": "zh", "subjects": "清代小说"},
    {"id": "23878", "title": "人間樂", "author": "天花藏主人", "language": "zh", "subjects": "清代才子佳人小说"},
    {"id": "1342", "title": "Pride and Prejudice", "author": "Jane Austen", "language": "en", "subjects": "English fiction; romance"},
    {"id": "11", "title": "Alice's Adventures in Wonderland", "author": "Lewis Carroll", "language": "en", "subjects": "English fiction; fantasy"},
    {"id": "2701", "title": "Moby-Dick", "author": "Herman Melville", "language": "en", "subjects": "English fiction; adventure"},
    {"id": "84", "title": "Frankenstein", "author": "Mary Shelley", "language": "en", "subjects": "English fiction; horror"},
    {"id": "1661", "title": "The Adventures of Sherlock Holmes", "author": "Arthur Conan Doyle", "language": "en", "subjects": "English fiction; mystery"},
    {"id": "345", "title": "Dracula", "author": "Bram Stoker", "language": "en", "subjects": "English fiction; horror"},
    {"id": "98", "title": "A Tale of Two Cities", "author": "Charles Dickens", "language": "en", "subjects": "English fiction; historical"},
    {"id": "174", "title": "The Picture of Dorian Gray", "author": "Oscar Wilde", "language": "en", "subjects": "English fiction"},
    {"id": "1260", "title": "Jane Eyre", "author": "Charlotte Brontë", "language": "en", "subjects": "English fiction; romance"},
    {"id": "1184", "title": "The Count of Monte Cristo", "author": "Alexandre Dumas", "language": "en", "subjects": "English fiction; adventure"},
]

# ---------- 内置兜底：开源动画/电影（Blender Studio 等） ----------

SEED_MOVIES: list[dict] = [
    {
        "id": "sintel_trailer",
        "title": "Sintel（预告）",
        "url": "https://media.w3.org/2010/05/sintel/trailer.mp4",
        "size_mb": 5,
        "license": "CC BY 3.0",
        "source": "Blender Studio / W3C 开放媒体",
        "description": "一个少女在荒凉世界里寻找她的小龙伙伴，一路上打斗、受伤，也遇见了一个古怪的老人。",
    },
    {
        "id": "big_buck_bunny_trailer",
        "title": "Big Buck Bunny（预告）",
        "url": "https://media.w3.org/2010/05/bunny/trailer.mp4",
        "size_mb": 12,
        "license": "CC BY 3.0",
        "source": "Blender Studio / W3C 开放媒体",
        "description": "一只温和的大兔子在森林里被三只小动物欺负，决定用自己的方式回敬它们。Blender 基金会的搞笑开源动画。",
    },
    {
        "id": "elephants_dream_teaser",
        "title": "Elephants Dream（预告）",
        "url": "https://ftp.nluug.nl/pub/graphics/blender/demo/movies/elephantsdream_teaser.mp4.zip",
        "size_mb": 30,
        "license": "CC BY 2.5",
        "source": "Blender Studio / NLUUG 开源镜像",
        "description": "两个男人在一座不断变换的巨大机械世界里探索：一个相信一切都能按图纸理解，另一个看见了更多异样。Blender 第一部开源电影。",
    },
    {
        "id": "caminandes_gran_dillama",
        "title": "Caminandes: Gran Dillama",
        "url": "https://ftp.nluug.nl/pub/graphics/blender/demo/movies/caminandes_gran_dillama.mp4.zip",
        "size_mb": 121,
        "license": "CC BY 4.0",
        "source": "Blender Studio / NLUUG 开源镜像",
        "description": "羊驼科罗在荒漠里想越过围栏吃到对岸的草，一路上被各种障碍捉弄。",
    },
    {
        "id": "tears_of_steel_teaser",
        "title": "Tears of Steel（预告）",
        "url": "https://ftp.nluug.nl/pub/graphics/blender/demo/movies/tears-of-steel_teaser.mp4.zip",
        "size_mb": 264,
        "license": "CC BY 3.0",
        "source": "Blender Studio / NLUUG 开源镜像",
        "description": "近未来阿姆斯特丹，一群人试图用回忆和旧技术阻止失控的机器人。Blender 真人加 CG 科幻短片。",
    },
    {
        "id": "big_buck_bunny_full",
        "title": "Big Buck Bunny（完整版 1080p）",
        "url": "https://ftp.nluug.nl/pub/graphics/blender/demo/movies/BBB/bbb_sunflower_1080p_30fps_normal.mp4.zip",
        "size_mb": 264,
        "license": "CC BY 3.0",
        "source": "Blender Studio / NLUUG 开源镜像",
        "description": "一只温和的大兔子在森林里被三只小动物欺负，决定用自己的方式回敬它们。Blender 基金会的搞笑开源动画。",
    },
    {
        "id": "tears_of_steel_full",
        "title": "Tears of Steel（720p 完整版）",
        "url": "https://ftp.nluug.nl/pub/graphics/blender/demo/movies/ToS/tears_of_steel_720p.mov",
        "size_mb": 356,
        "license": "CC BY 3.0",
        "source": "Blender Studio / NLUUG 开源镜像",
        "description": "近未来阿姆斯特丹，一群人试图用回忆和旧技术阻止失控的机器人。Blender 真人加 CG 科幻短片。",
    },
    {
        "id": "sintel_full",
        "title": "Sintel（完整版 720p）",
        "url": "https://ftp.nluug.nl/pub/graphics/blender/demo/movies/Sintel.2010.720p.mkv.zip",
        "size_mb": 644,
        "license": "CC BY 3.0",
        "source": "Blender Studio / NLUUG 开源镜像",
        "description": "一个少女在荒凉世界里寻找她的小龙伙伴，一路上打斗、受伤，也遇见了一个古怪的老人。",
    },
]

_MOVIE_HINTS: dict[str, tuple[str, str, str]] = {
    "elephantsdream": (
        "Elephants Dream（预告）",
        "两个男人在一座不断变换的巨大机械世界里探索：一个相信一切都能按图纸理解，另一个看见了更多异样。Blender 第一部开源电影。",
        "CC BY 2.5",
    ),
    "caminandes": (
        "Caminandes: Gran Dillama",
        "羊驼科罗在荒漠里想越过围栏吃到对岸的草，一路上被各种障碍捉弄。",
        "CC BY 4.0",
    ),
    "tears-of-steel": (
        "Tears of Steel",
        "近未来阿姆斯特丹，一群人试图用回忆和旧技术阻止失控的机器人。Blender 真人加 CG 科幻短片。",
        "CC BY 3.0",
    ),
    "tears_of_steel": (
        "Tears of Steel",
        "近未来阿姆斯特丹，一群人试图用回忆和旧技术阻止失控的机器人。Blender 真人加 CG 科幻短片。",
        "CC BY 3.0",
    ),
    "sintel": (
        "Sintel",
        "一个少女在荒凉世界里寻找她的小龙伙伴，一路上打斗、受伤，也遇见了一个古怪的老人。",
        "CC BY 3.0",
    ),
    "bigbuckbunny": (
        "Big Buck Bunny",
        "一只温和的大兔子在森林里被三只小动物欺负，决定用自己的方式回敬它们。",
        "CC BY 3.0",
    ),
    "bbb_sunflower": (
        "Big Buck Bunny",
        "一只温和的大兔子在森林里被三只小动物欺负，决定用自己的方式回敬它们。",
        "CC BY 3.0",
    ),
}


def _truthy(v, default: bool = False) -> bool:
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("1", "true", "yes", "on"):
            return True
        if s in ("0", "false", "no", "off", ""):
            return False
    if v is None:
        return default
    return bool(v)


def read_sidecar(path: str) -> dict:
    p = str(path or "") + ".info.json"
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _check_url(url: str) -> str:
    url = str(url or "").strip()
    p = urlparse(url)
    host = (p.hostname or "").lower()
    if not url or p.scheme != "https" or host not in ALLOWED_HOSTS:
        raise ValueError(f"不在开源来源白名单里: {url[:120]}")
    return url


def _http_open(url: str, timeout: float):
    _check_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    return urllib.request.urlopen(req, timeout=timeout)


def _get_text_sync(url: str, timeout: float, max_bytes: int = 3_000_000) -> str:
    with _http_open(url, timeout) as r:
        _check_url(r.geturl())
        raw = r.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("响应太大")
    return raw.decode("utf-8", "replace")


def _size_mb(value: str) -> float:
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*([KMGT]?i?B|B)", str(value or ""), re.I)
    if not m:
        return 0.0
    n = float(m.group(1))
    unit = m.group(2).upper()
    if unit.startswith("G"):
        return n * 1024
    if unit.startswith("M"):
        return n
    if unit.startswith("K"):
        return n / 1024
    return n / (1024 * 1024)


def _parse_gutendex_candidate(b: dict, language: str) -> dict | None:
    try:
        gid = int(b.get("id") or 0)
    except (TypeError, ValueError):
        return None
    if not gid:
        return None
    formats = b.get("formats") if isinstance(b.get("formats"), dict) else {}
    url, ext = "", ""
    for mime in (
        "text/plain; charset=utf-8",
        "text/plain; charset=us-ascii",
        "text/plain",
    ):
        if formats.get(mime):
            url, ext = str(formats[mime]), ".txt"
            break
    if not url and formats.get("application/epub+zip"):
        url, ext = str(formats["application/epub+zip"]), ".epub"
    if not url:
        return None
    try:
        url = _check_url(url)
    except Exception:
        return None
    title = " ".join(str(b.get("title") or "").split())[:120] or f"Gutenberg #{gid}"
    authors = b.get("authors") if isinstance(b.get("authors"), list) else []
    author = ""
    for a in authors:
        if isinstance(a, dict) and a.get("name"):
            author = " ".join(str(a["name"]).split())[:60]
            break
    subs = b.get("subjects") if isinstance(b.get("subjects"), list) else []
    subjects = "；".join(str(s) for s in subs[:4])
    return {
        "id": f"gutenberg_{gid}",
        "title": title,
        "author": author or "佚名",
        "url": url,
        "ext": ext,
        "language": language,
        "subjects": subjects or "公版小说",
        "source": "Project Gutenberg / Gutendex",
        "license": "Public Domain",
    }


def _is_fiction(c: dict) -> bool:
    s = (str(c.get("subjects") or "") + " " + str(c.get("title") or "")).lower()
    if str(c.get("language")) == "zh":
        return any(k in s for k in ("fiction", "novel", "tale", "故事", "演义", "演義", "小說", "小说", "遊記", "游記", "传奇", "傳奇", "遊記", "記"))
    return any(k in s for k in ("fiction", "novel", "tale", "story", "romance", "fantasy", "adventure", "horror", "mystery"))


class OnlineLibrary:
    def __init__(self, store, conf: dict | None, data_dir: str) -> None:
        self.store = store
        self.conf = dict(conf or {})
        self.data_dir = str(data_dir)
        self.movie_dir = os.path.join(self.data_dir, "online", "movies")
        self.book_dir = os.path.join(self.data_dir, "online", "books")

    # ---------- 开关 ----------

    @property
    def enabled(self) -> bool:
        return _truthy(self.conf.get("online_enabled", False), False)

    @property
    def movies_enabled(self) -> bool:
        return self.enabled and _truthy(self.conf.get("online_movies_enabled", True), True)

    @property
    def books_enabled(self) -> bool:
        return self.enabled and _truthy(self.conf.get("online_books_enabled", True), True)

    def _timeout(self) -> float:
        try:
            return max(5.0, min(120.0, float(self.conf.get("online_timeout_sec", 25) or 25)))
        except (TypeError, ValueError):
            return 25.0

    def _retry_sec(self) -> float:
        try:
            return max(60.0, float(self.conf.get("online_retry_minutes", 30) or 30) * 60.0)
        except (TypeError, ValueError):
            return 1800.0

    def _book_max_bytes(self) -> int:
        try:
            return max(1, int(self.conf.get("online_book_max_mb", 12) or 12)) * 1024 * 1024
        except (TypeError, ValueError):
            return 12 * 1024 * 1024

    def _movie_max_bytes(self) -> int:
        try:
            return max(5, int(self.conf.get("online_movie_max_mb", 60) or 60)) * 1024 * 1024
        except (TypeError, ValueError):
            return 60 * 1024 * 1024

    def _languages(self) -> list[str]:
        raw = str(self.conf.get("online_book_languages", "zh,en") or "zh,en")
        out = [x.strip().lower() for x in re.split(r"[,;\s]+", raw) if x.strip()]
        return out or ["zh", "en"]

    # ---------- kv：看过/失败退避 ----------

    async def _seen(self, kind: str) -> set[str]:
        try:
            raw = await self.store.kv_get(f"online_{kind}_seen", "[]")
            data = json.loads(raw or "[]")
            return {str(x) for x in data} if isinstance(data, list) else set()
        except Exception:
            return set()

    async def _mark_seen(self, kind: str, item_id: str) -> None:
        try:
            seen = list(await self._seen(kind))
            if item_id not in seen:
                seen.append(item_id)
            await self.store.kv_set(f"online_{kind}_seen", json.dumps(seen[-300:], ensure_ascii=False))
        except Exception:
            pass

    async def _in_backoff(self, kind: str) -> bool:
        try:
            raw = await self.store.kv_get(f"online_{kind}_fail_at", "0")
            return bool(raw and time.time() - float(raw) < self._retry_sec())
        except Exception:
            return False

    async def _fail(self, kind: str) -> None:
        try:
            await self.store.kv_set(f"online_{kind}_fail_at", str(time.time()))
        except Exception:
            pass

    async def _ok(self, kind: str) -> None:
        try:
            await self.store.kv_set(f"online_{kind}_fail_at", "0")
        except Exception:
            pass

    # ---------- 书目：Gutendex + 兜底 ----------

    def _gutendex_payload_sync(self, language: str, page: int = 1) -> dict:
        url = f"{GUTENDEX_API}?languages={language}&page={int(page)}"
        text = _get_text_sync(url, self._timeout(), max_bytes=2_500_000)
        d = json.loads(text)
        return d if isinstance(d, dict) else {}

    async def _discover_gutendex(self, language: str) -> list[dict]:
        payload = await asyncio.to_thread(self._gutendex_payload_sync, language, 1)
        rows = payload.get("results") if isinstance(payload.get("results"), list) else []
        out: list[dict] = []
        for b in rows:
            if not isinstance(b, dict):
                continue
            c = _parse_gutendex_candidate(b, language)
            if c:
                out.append(c)
        return out

    def seed_book_candidates(self) -> list[dict]:
        langs = self._languages()
        out: list[dict] = []
        for lang in langs:
            for s in SEED_BOOKS:
                if s.get("language") != lang:
                    continue
                out.append(
                    {
                        "id": f"gutenberg_{s['id']}",
                        "title": s["title"],
                        "author": s["author"],
                        "url": f"https://www.gutenberg.org/ebooks/{s['id']}.txt.utf-8",
                        "ext": ".txt",
                        "language": lang,
                        "subjects": s["subjects"],
                        "source": "Project Gutenberg",
                        "license": "Public Domain",
                    }
                )
        return out

    async def discover_books(self) -> list[dict]:
        """先查 Gutendex 在线目录，失败就用内置公版书目兜底。"""
        seen = await self._seen("books")
        found: list[dict] = []
        for lang in self._languages():
            try:
                got = await self._discover_gutendex(lang)
                if got:
                    found.extend(got)
                    break
            except Exception as e:
                logger.debug(f"[alone] Gutendex 查询失败（{lang}）: {e!r}")
        if found:
            fiction = [c for c in found if _is_fiction(c)]
            if fiction:
                found = fiction
        if not found:
            found = self.seed_book_candidates()
        # 去重 + 未见过的优先
        uniq: dict[str, dict] = {}
        for c in found:
            uniq.setdefault(str(c["id"]), c)
        cands = [c for c in uniq.values() if c["id"] not in seen]
        if not cands:
            cands = list(uniq.values())
        random.shuffle(cands)
        return cands[:12]

    # ---------- 电影：Blender/W3C 开源片库 + NLUUG 镜像目录 ----------

    def seed_movie_candidates(self) -> list[dict]:
        max_mb = self._movie_max_bytes() / (1024 * 1024)
        out = []
        for m in SEED_MOVIES:
            if float(m.get("size_mb") or 0) <= max_mb + 0.01:
                out.append(dict(m))
        return out

    def _nluug_candidates_sync(self) -> list[dict]:
        timeout = self._timeout()
        h = _get_text_sync(NLUUG_MOVIES, timeout, max_bytes=1_500_000)
        max_mb = self._movie_max_bytes() / (1024 * 1024)
        out: list[dict] = []
        for m in re.finditer(
            r'<a href="([^"]+)"[^>]*>([^<]+)</a>.*?<td class="size">([^<]+)</td>',
            h,
            re.S,
        ):
            href, name, size_txt = m.group(1), m.group(2), m.group(3)
            low = str(name).lower()
            ext = os.path.splitext(low)[1]
            if ext not in ALLOWED_VIDEO and not low.endswith(".mp4.zip") and not low.endswith(".mkv.zip") and not low.endswith(".avi.zip") and not low.endswith(".mov.zip"):
                continue
            hint = next((k for k in _MOVIE_HINTS if k in low), "")
            if not hint:
                continue
            title, desc, lic = _MOVIE_HINTS[hint]
            full = urljoin(NLUUG_MOVIES, str(href))
            try:
                _check_url(full)
            except Exception:
                continue
            mb = _size_mb(size_txt)
            if mb > max_mb + 0.01:
                continue
            cid = "nluug_" + re.sub(r"[^a-z0-9]+", "_", low).strip("_")[:70]
            out.append(
                {
                    "id": cid,
                    "title": title,
                    "url": full,
                    "size_mb": mb,
                    "license": lic,
                    "source": "Blender Studio / NLUUG 开源镜像",
                    "description": desc,
                }
            )
        return out

    async def discover_movies(self) -> list[dict]:
        seen = await self._seen("movies")
        found: list[dict] = []
        try:
            got = await asyncio.to_thread(self._nluug_candidates_sync)
            found.extend(got)
            logger.debug(f"[alone] NLUUG 开源电影目录：{len(got)} 个候选")
        except Exception as e:
            logger.debug(f"[alone] NLUUG 目录查询失败，使用内置片库: {e!r}")
        found.extend(self.seed_movie_candidates())
        uniq: dict[str, dict] = {}
        for c in found:
            key = str(c.get("url") or c.get("id"))
            if key in {str(x.get("url") or x.get("id")) for x in uniq.values()}:
                continue
            uniq[str(c["id"])] = c
        cands = [c for c in uniq.values() if c["id"] not in seen]
        if not cands:
            cands = list(uniq.values())
        # 先给较短的，免得第一次就下几百 MB
        cands.sort(key=lambda c: float(c.get("size_mb") or 0))
        return cands[:10]

    # ---------- 下载 ----------

    async def _choose(self, chooser, cands: list[dict]) -> int:
        if len(cands) <= 1:
            return 0
        if chooser is not None:
            try:
                idx = await chooser(cands)
                if isinstance(idx, int) and 0 <= idx < len(cands):
                    return idx
            except Exception as e:
                logger.debug(f"[alone] 让本机模型选开源作品失败: {e!r}")
        return random.randrange(len(cands))

    def _download_file_sync(self, url: str, dest: str, *, max_bytes: int) -> int:
        _check_url(url)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = dest + ".part"
        try:
            with _http_open(url, self._timeout()) as r:
                _check_url(r.geturl())
                try:
                    cl = int(r.headers.get("Content-Length") or 0)
                except (TypeError, ValueError):
                    cl = 0
                if cl and cl > max_bytes:
                    raise ValueError(f"文件太大 {cl / 1048576:.1f}MB > {max_bytes / 1048576:.0f}MB")
                total = 0
                with open(tmp, "wb") as f:
                    while True:
                        chunk = r.read(128 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > max_bytes:
                            raise ValueError("下载超过大小上限")
                        f.write(chunk)
            if total <= 0:
                raise ValueError("下载到空文件")
            if _looks_like_html(tmp):
                raise ValueError("服务器返回了网页而不是文件")
            os.replace(tmp, dest)
            return total
        finally:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass

    def _download_book_sync(self, cand: dict) -> str:
        ext = str(cand.get("ext") or ".txt").lower()
        if ext not in ALLOWED_BOOK:
            ext = ".txt"
        safe_id = re.sub(r"[^a-zA-Z0-9_]+", "_", str(cand.get("id") or "book"))[:80]
        dest = os.path.join(self.book_dir, safe_id + ext)
        size = self._download_file_sync(cand["url"], dest, max_bytes=self._book_max_bytes())
        if size < 500:
            try:
                os.remove(dest)
            except OSError:
                pass
            raise ValueError("书太小，可能不是正文")
        if ext == ".txt":
            try:
                head = open(dest, encoding="utf-8", errors="ignore").read(300).lstrip().lower()
                if head.startswith("<!doctype") or head.startswith("<html"):
                    os.remove(dest)
                    raise ValueError("文本内容其实是网页")
            except ValueError:
                raise
            except Exception:
                pass
            _strip_gutenberg_boilerplate(dest)
        self._write_sidecar(dest, cand)
        return dest

    def _extract_video_sync(self, zip_path: str, dest_base: str, max_bytes: int) -> str:
        best = None
        with zipfile.ZipFile(zip_path) as z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                ext = os.path.splitext(info.filename)[1].lower()
                if ext not in ALLOWED_VIDEO:
                    continue
                if info.file_size <= 0 or info.file_size > max_bytes:
                    continue
                if best is None or info.file_size > best.file_size:
                    best = info
            if best is None:
                raise ValueError("zip 里没有可用的视频文件")
            ext = os.path.splitext(best.filename)[1].lower()
            dest = dest_base + ext
            tmp = dest + ".part"
            total = 0
            try:
                with z.open(best) as src, open(tmp, "wb") as f:
                    while True:
                        chunk = src.read(128 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > max_bytes:
                            raise ValueError("解压后视频超过大小上限")
                        f.write(chunk)
                os.replace(tmp, dest)
                return dest
            finally:
                try:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                except OSError:
                    pass

    def _download_movie_sync(self, cand: dict) -> str:
        safe_id = re.sub(r"[^a-zA-Z0-9_]+", "_", str(cand.get("id") or "movie"))[:80]
        url = str(cand.get("url") or "")
        ext = os.path.splitext(urlparse(url).path.lower())[1]
        if ext == ".zip":
            zip_dest = os.path.join(self.movie_dir, safe_id + ".zip")
            self._download_file_sync(url, zip_dest, max_bytes=self._movie_max_bytes())
            dest_base = os.path.join(self.movie_dir, safe_id)
            try:
                dest = self._extract_video_sync(zip_dest, dest_base, self._movie_max_bytes())
            finally:
                try:
                    if os.path.exists(zip_dest):
                        os.remove(zip_dest)
                except OSError:
                    pass
        elif ext in ALLOWED_VIDEO:
            dest = os.path.join(self.movie_dir, safe_id + ext)
            self._download_file_sync(url, dest, max_bytes=self._movie_max_bytes())
        else:
            raise ValueError(f"不认识的开源视频格式: {ext}")
        self._write_sidecar(dest, cand)
        return dest

    @staticmethod
    def _write_sidecar(path: str, cand: dict) -> None:
        info = {k: cand.get(k) for k in ("id", "title", "url", "license", "source", "description")}
        try:
            with open(path + ".info.json", "w", encoding="utf-8") as f:
                json.dump(info, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    # ---------- 对外：需要时找一本 / 一部 ----------

    async def ensure_book(self, chooser=None) -> str | None:
        if not self.books_enabled:
            return None
        if await self._in_backoff("books"):
            return None
        try:
            cands = await self.discover_books()
            if not cands:
                return None
            idx = await self._choose(chooser, cands)
            order = [cands[idx]] + [c for i, c in enumerate(cands) if i != idx]
            for cand in order:
                try:
                    path = await asyncio.to_thread(self._download_book_sync, cand)
                    await self.store.ensure_book(path, cand["title"], os.path.getsize(path))
                    await self._mark_seen("books", cand["id"])
                    await self._ok("books")
                    logger.info(
                        f"[alone] 从开源网络找来一本书：《{cand['title']}》"
                        f"（{cand.get('source') or 'Project Gutenberg'}，{cand.get('license') or 'Public Domain'}）"
                    )
                    return path
                except Exception as e:
                    logger.debug(f"[alone] 下载开源书失败 {cand.get('title')}: {e!r}")
            await self._fail("books")
        except Exception as e:
            logger.debug(f"[alone] 找开源书失败: {e!r}")
            await self._fail("books")
        return None

    async def ensure_movie(self, chooser=None) -> str | None:
        if not self.movies_enabled:
            return None
        if await self._in_backoff("movies"):
            return None
        try:
            cands = await self.discover_movies()
            if not cands:
                return None
            idx = await self._choose(chooser, cands)
            order = [cands[idx]] + [c for i, c in enumerate(cands) if i != idx]
            for cand in order:
                try:
                    path = await asyncio.to_thread(self._download_movie_sync, cand)
                    await self.store.ensure_film(path, cand["title"])
                    await self._mark_seen("movies", cand["id"])
                    await self._ok("movies")
                    logger.info(
                        f"[alone] 从开源网络找来一部电影：《{cand['title']}》"
                        f"（{cand.get('source') or '开源电影'}，{cand.get('license') or 'CC'}）"
                    )
                    return path
                except Exception as e:
                    logger.debug(f"[alone] 下载开源电影失败 {cand.get('title')}: {e!r}")
            await self._fail("movies")
        except Exception as e:
            logger.debug(f"[alone] 找开源电影失败: {e!r}")
            await self._fail("movies")
        return None


def _looks_like_html(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(300).lstrip().lower()
        return head.startswith(b"<!doctype html") or head.startswith(b"<html")
    except Exception:
        return False


def _strip_gutenberg_boilerplate(path: str) -> None:
    """去掉 Project Gutenberg 的授权声明，留正文给阅读器。"""
    try:
        text = open(path, encoding="utf-8", errors="ignore").read()
        m1 = re.search(
            r"\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*",
            text,
            re.I | re.S,
        )
        if m1:
            text = text[m1.end():]
        m2 = re.search(
            r"\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*",
            text,
            re.I | re.S,
        )
        if m2:
            text = text[: m2.start()]
        text = text.strip()
        if len(text) >= 500:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
    except Exception:
        pass
