"""独处时做什么：看一点电影 / 读一点书 / 发会儿呆。

所有「想」都靠本机 LLM，不调用任何付费 provider。
节奏故意慢：一次只推进一小段（watch_chunk_seconds / read_chars），
没看完的下次接着来。
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass

from astrbot.api import logger

from . import media


@dataclass
class ActivityResult:
    kind: str
    title: str
    diary: str
    lesson: str = ""


def split_diary_and_lesson(raw: str) -> tuple[str, str]:
    """把本机模型的回答拆成（感想, 收获）。没有「收获：」就只当感想。"""
    text = str(raw or "").strip()
    if not text:
        return "", ""
    m = re.search(r"(?m)^\s*(?:收获|心得|启发|学到)\s*[:：]\s*(.*?)\s*$", text)
    if m:
        lesson = m.group(1).strip().strip('"“”「」')
        diary = text[: m.start()].strip() or text[m.end() :].strip()
    else:
        m2 = re.search(r"(?:收获|心得|启发)\s*[:：]\s*(.+)$", text)
        if m2:
            lesson = m2.group(1).strip().strip('"“”「」')
            diary = text[: m2.start()].strip()
        else:
            diary, lesson = text, ""
    if lesson.strip(" 。.") in ("无", "没有", "暂无", "没什么"):
        lesson = ""
    diary = (diary or text).strip().strip('"')[:300]
    lesson = lesson.strip()[:80]
    return diary, lesson


def recent_activity_text(recent: list[dict] | None) -> str:
    """给本机模型的「最近做过」要像人话，不能把内部 kind 和发呆标题塞进去。

    之前 think《发呆的时候》会重复三次，小模型会误当成一首叫《发呆的时候》的歌。
    发呆就是发呆，不配标题；看电影/读书才带片名书名；重复的只留一次。
    """
    labels = {"watch": "看了电影", "read": "读了书", "think": "发过呆", "study": "学了点东西", "tinker": "瞎摆弄了一阵"}
    parts: list[str] = []
    for r in (recent or [])[:3]:
        kind = str((r or {}).get("kind") or "")
        title = str((r or {}).get("title") or "").strip()
        if kind == "think":
            s = "发过呆"
        elif kind == "study" and title:
            s = f"学了点东西「{title}」"
        elif kind in ("watch", "read") and title:
            s = f"{labels[kind]}《{title}》"
        elif kind in labels:
            s = labels[kind]
        else:
            continue
        if s not in parts:
            parts.append(s)
    return "、".join(parts) or "还没做什么"


def mmss(sec: float) -> str:
    sec = int(max(0, sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


class AloneEngine:
    def __init__(self, *, store, llm, conf: dict, data_dir: str, get_persona=None) -> None:
        self.store = store
        self.llm = llm
        self.conf = conf or {}
        self.data_dir = data_dir
        self.get_persona = get_persona
        self._player_proc = None
        self._online = None

    def _cfg(self, key: str, default):
        return self.conf.get(key, default)

    def _base_system(self, persona: str = "") -> str:
        s = (
            "你在写自己的私人小日记，不是写给别人看的信。用第一人称「我」，口语、短句；"
            "不要把名字当成第三个人来叫，也不要写成在等谁、对谁喊话——这是你自己的独处时间。"
            "不要列点、不要说教、不要总结腔、不要用破折号；不要说自己是AI。"
        )
        if persona:
            s += "\n你的人设片段（只当语气参考，不用照搬）：\n" + str(persona)[:900]
        return s

    async def _persona(self, get_persona) -> str:
        try:
            fn = get_persona or self.get_persona
            if fn is None:
                return ""
            got = fn()
            if asyncio.iscoroutine(got):
                got = await got
            return str(got or "")[:1800]
        except Exception:
            return ""


    def _find_player(self) -> str:
        """本地播放器：优先配置的路径，其次 PATH 里的 mpv / ffplay。"""
        cfg = str(self._cfg("player_path", "") or "").strip()
        if cfg and os.path.isfile(cfg):
            return cfg
        for name in ("mpv", "ffplay"):
            found = shutil.which(name)
            if found:
                return found
        return ""

    def stop_player(self) -> None:
        """立刻停掉正在放的片（主人回来 / 插件卸载时）。"""
        proc = getattr(self, "_player_proc", None)
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    async def _play_clip(
        self, player: str, path: str, start: float, seconds: float, still_idle, title: str = ""
    ) -> tuple[float, bool]:
        """用本地播放器放这一小段。返回 (实际放了多少秒, 是否被打断)。"""
        percent = max(0, min(100, int(self._cfg("player_volume", 50) or 50)))
        is_mpv = os.path.basename(player).lower().startswith("mpv")
        if is_mpv:
            args = [
                player, "--no-terminal", "--really-quiet", "--force-window=yes",
                f"--start={max(0.0, float(start)):.3f}",
                f"--length={max(1.0, float(seconds)):.3f}",
                f"--volume={percent}", f"--title=正在看 · {title or '电影'}", path,
            ]
        else:
            args = [
                player, "-hide_banner", "-loglevel", "error",
                "-ss", str(max(0.0, float(start))), "-t", str(max(1.0, float(seconds))),
                "-autoexit", "-volume", str(percent),
                "-window_title", f"正在看 · {title or '电影'}", path,
            ]
        try:
            proc = subprocess.Popen(
                args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        except Exception:
            return 0.0, False
        self._player_proc = proc
        started = time.time()
        interrupted = False
        try:
            while proc.poll() is None:
                if time.time() - started > float(seconds) + 20:
                    break
                if still_idle is not None:
                    try:
                        if not still_idle():
                            interrupted = True
                            break
                    except Exception:
                        pass
                await asyncio.sleep(0.5)
        finally:
            if proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
                try:
                    await asyncio.to_thread(proc.wait, 3)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            self._player_proc = None
        elapsed = max(0.0, min(float(seconds), time.time() - started))
        return elapsed, interrupted

    # ---------- 准备候选 ----------

    def _get_online(self):
        if self._online is None:
            from .online_library import OnlineLibrary

            self._online = OnlineLibrary(self.store, self.conf, self.data_dir)
        return self._online

    async def _refresh_library(self) -> dict:
        movie_exts = media.parse_exts(self._cfg("movie_exts", ""), media.VIDEO_EXTS)
        book_exts = media.parse_exts(self._cfg("book_exts", ""), media.BOOK_EXTS)
        online = self._get_online()
        movie_dirs = media.parse_dirs(self._cfg("movie_dirs", ""))
        book_dirs = media.parse_dirs(self._cfg("book_dirs", ""))
        for d in (online.movie_dir,):
            if d and d not in movie_dirs:
                movie_dirs.append(d)
        for d in (online.book_dir,):
            if d and d not in book_dirs:
                book_dirs.append(d)
        movies = media.scan_media(movie_dirs, movie_exts)
        books = media.scan_media(book_dirs, book_exts)
        for p in movies:
            await self.store.ensure_film(p, os.path.splitext(os.path.basename(p))[0])
        for p in books:
            await self.store.ensure_book(p, os.path.splitext(os.path.basename(p))[0])
        films = await self.store.list_films()
        brows = await self.store.list_books()
        open_films = [f for f in films if not int(f.get("finished") or 0)]
        open_books = [b for b in brows if not int(b.get("finished") or 0)]
        # 本地看完了（或本来就没书/片）——自己去开源网络找下一本 / 下一部。
        if online.enabled:
            if not open_films and online.movies_enabled:
                try:
                    got = await online.ensure_movie()
                    if got:
                        logger.info(f"[alone] 开源电影已就位：{got}")
                except Exception as e:
                    logger.debug(f"[alone] 在线找电影失败: {e!r}")
            if not open_books and online.books_enabled:
                try:
                    got = await online.ensure_book()
                    if got:
                        logger.info(f"[alone] 开源书已就位：{got}")
                except Exception as e:
                    logger.debug(f"[alone] 在线找书失败: {e!r}")
            if (not open_films and online.movies_enabled) or (not open_books and online.books_enabled):
                films = await self.store.list_films()
                brows = await self.store.list_books()
                open_films = [f for f in films if not int(f.get("finished") or 0)]
                open_books = [b for b in brows if not int(b.get("finished") or 0)]
        return {"films": open_films, "books": open_books, "all_films": films, "all_books": brows}

    # ---------- 选一个 ----------

    async def _choose_kind(self, options: list[str], sugg: dict, recent: list[dict]) -> str:
        if len(options) == 1:
            return options[0]
        labels = {
            "watch": "看一点电影",
            "read": "读一点书",
            "study": "学点东西，弄明白一件最近好奇的事",
            "tinker": "瞎摆弄，翻翻自己的插件和旧文件",
            "think": "发会儿呆，写两句心里话",
        }
        lines = []
        for i, k in enumerate(options, 1):
            t = sugg.get(k) or ""
            lines.append(f"{i}. {labels[k]}《{t}》" if t else f"{i}. {labels[k]}")
        recent_txt = recent_activity_text(recent)
        prompt = (
            "电脑现在空着，主人不在。你自己待一会儿，想干点什么？\n"
            + "\n".join(lines)
            + f"\n最近做过：{recent_txt}。\n"
            + "这几件尽量换着来；如果最近两次都是同一件，这次不要选它。只回一个数字。"
        )
        try:
            raw = await self.llm.chat("你替一个独处的女孩做选择，只回一个数字。", prompt, temperature=0.7)
            m = re.search(r"[1-9]", raw)
            if m:
                idx = int(m.group(0)) - 1
                if 0 <= idx < len(options):
                    picked = options[idx]
                    # 已经连着两次同一件，模型还选它 -> 强制换一件，别让发呆刷屏
                    if (
                        len(options) > 1
                        and len(recent) >= 2
                        and all(str(r.get("kind") or "") == picked for r in recent[:2])
                    ):
                        for k in ("watch", "read", "study", "tinker", "think"):
                            if k in options and k != picked:
                                return k
                    return picked
        except Exception:
            pass
        # 回退：避开上一次做的，按顺序轮
        order = ["watch", "read", "study", "think"]
        last = (recent or [{}])[0].get("kind") if recent else ""
        if last in order:
            order = order[order.index(last) + 1 :] + order[: order.index(last) + 1]
        for k in order:
            if k in options:
                return k
        return options[0]

    # ---------- 三个活动 ----------

    async def _pick_film(self, lib: dict) -> dict | None:
        films = lib["films"]
        if not films:
            return None
        # 优先接着上次没看完的（updated_at > 0）
        cont = [f for f in films if float(f.get("updated_at") or 0) > 0]
        cont.sort(key=lambda f: float(f.get("updated_at") or 0), reverse=True)
        return cont[0] if cont else films[0]

    async def _watch(self, lib: dict, persona: str, still_idle=None) -> ActivityResult | None:
        ffmpeg = media.find_ffmpeg(str(self._cfg("ffmpeg_path", "") or ""))
        asr = media.find_asr(str(self._cfg("asr_dir", "") or ""), ffmpeg)
        chunk = max(20, int(self._cfg("watch_chunk_seconds", 90) or 90))
        films = list(lib["films"])
        # 最多试 3 个（避免第一个没字幕/识别不了时永远卡住）
        for _ in range(min(3, len(films))):
            film = await self._pick_film({"films": films})
            if not film:
                return None
            path = str(film["path"])
            duration = float(film.get("duration") or 0)
            if duration <= 0:
                duration = media.probe_duration(ffmpeg, path) if ffmpeg else 0.0
            start = float(film.get("position") or 0)
            if duration and start >= duration - 5:
                await self.store.update_film(path, finished=1, updated_at=time.time())
                films.remove(film)
                continue
            meta = {}
            try:
                from .online_library import read_sidecar

                meta = read_sidecar(path)
            except Exception:
                meta = {}
            excerpt = media.subtitle_excerpt(path, start, chunk, duration)
            notes_from = "字幕"
            desc = str(meta.get("description") or "").strip()
            if not excerpt and desc:
                # 开源短片通常没有字幕、对白也少：片库简介就是这一段的「内容」
                excerpt = desc[:1500]
                notes_from = "从简介里看到"
            if not excerpt and asr:
                excerpt = await asyncio.to_thread(
                    media.transcribe_window, ffmpeg, asr, path, start, chunk,
                    os.path.join(self.data_dir, "cache"),
                )
                notes_from = "听来的"
            if not excerpt:
                # 这个没法看，换下一个
                films.remove(film)
                continue
            title = str(film.get("title") or os.path.splitext(os.path.basename(path))[0])
            used = float(chunk)
            played_by_player = False
            if bool(self._cfg("player_enabled", True)):
                player = self._find_player()
                if player:
                    if still_idle is not None:
                        try:
                            if not still_idle():
                                return None
                        except Exception:
                            pass
                    played, interrupted = await self._play_clip(
                        player, path, start, chunk, still_idle, title
                    )
                    played_by_player = True
                    used = max(0.0, min(float(chunk), float(played)))
                    if interrupted and used < 0.5:
                        # 主人刚回来，没看成，不算看过
                        return None
                    if (not interrupted) and used < 0.5:
                        # 播放器没起来：退回原来只读字幕/听写的做法
                        played_by_player = False
            source_note = ""
            if meta.get("license") or meta.get("source"):
                source_note = (
                    f"\n（这是开源电影，来源：{meta.get('source') or '开源片库'}；"
                    f"授权：{meta.get('license') or 'CC'}。）"
                )
            prompt = (
                f"你正在自己看《{title}》，看到 {mmss(start)} 这一段。\n"
                f"这一段你{notes_from}的内容：\n{excerpt[:1500]}\n"
                f"{source_note}\n"
                "写一两句你此刻的感想，像随手记的：30~80 字，第一人称，不要复述剧情，不要列点。"
                "另起一行写「收获：」加上你从这一段里悟到的道理或想成为的样子（10~30字，第一人称，比如「遇事要有一颗平常心」）；没有感悟就写「收获：无」。"
                + (
                    "\n（这段只有简介，没有字幕；就写看完简介后的感觉。）"
                    if notes_from == "从简介里看到"
                    else ""
                )
            )
            raw = await self.llm.chat(self._base_system(persona), prompt, temperature=0.85)
            diary, lesson = split_diary_and_lesson(raw)
            new_pos = start + (used if played_by_player else chunk)
            finished = 1 if duration and new_pos >= duration - 5 else 0
            await self.store.update_film(
                path, position=new_pos, finished=finished, duration=duration,
                last_diary=diary, updated_at=time.time(),
            )
            return ActivityResult("watch", title, diary, lesson=lesson)
        return None

    async def _read(self, lib: dict, persona: str) -> ActivityResult | None:
        books = list(lib["books"])
        if not books:
            return None
        cont = [b for b in books if int(b.get("cursor") or 0) > 0]
        cont.sort(key=lambda b: float(b.get("updated_at") or 0), reverse=True)
        for _ in range(min(3, len(books))):
            book = cont[0] if cont else books[0]
            path = str(book["path"])
            max_chars = max(300, int(self._cfg("read_chars", 1800) or 1800))
            got = await asyncio.to_thread(
                media.read_book_chunk, path, int(book.get("cursor") or 0), max_chars
            )
            if not got.get("text"):
                if got.get("finished"):
                    await self.store.update_book(path, finished=1, updated_at=time.time())
                try:
                    books.remove(book)
                except ValueError:
                    pass
                try:
                    cont.remove(book)
                except ValueError:
                    pass
                continue
            title = str(book.get("title") or os.path.splitext(os.path.basename(path))[0])
            prompt = (
                f"你正在读《{title}》，刚读到这一段：\n{got['text'][:1800]}\n\n"
                "写一两句看到这里的想法或学到的东西：30~80 字，第一人称，口语，不要复述原文。"
                "另起一行写「收获：」加上你从这一段里悟到的道理或想成为的样子（10~30字，第一人称，比如「遇事要有一颗平常心」）；没有感悟就写「收获：无」。"
            )
            raw = await self.llm.chat(self._base_system(persona), prompt, temperature=0.8)
            diary, lesson = split_diary_and_lesson(raw)
            await self.store.update_book(
                path, cursor=int(got.get("cursor") or 0), size=int(got.get("total") or 0),
                finished=1 if got.get("finished") else 0, last_diary=diary,
                updated_at=time.time(),
            )
            return ActivityResult("read", title, diary, lesson=lesson)
        return None

    async def _tinker(self, persona: str, recent: list[dict]) -> ActivityResult | None:
        """瞎摆弄：翻自己的插件、工具、旧文件，挑一样看看，写两句。"""
        prompt = (
            "电脑空着，你自己待着。最近做过：{rec}。\n"
            "你不干正事，就想翻翻自己身上的东西：插件目录、工具列表、旧日记、记忆库里的旧事，"
            "或者随便哪个能翻的地方。挑一样你想看的，说说你想看什么、为什么，以及你翻到了什么。\n"
            "写两三句，30~80 字，第一人称口语。不要列点，不要写成汇报，不要说自己在写日记。"
        )
        prompt = prompt.format(rec=recent_activity_text(recent))
        diary = await self.llm.chat(self._base_system(persona), prompt, temperature=0.95)
        diary = diary.strip().strip('"')[:300]
        if not diary:
            return None
        return ActivityResult("tinker", "瞎摆弄", diary)

    async def _think(self, persona: str, recent: list[dict]) -> ActivityResult | None:
        rec = recent_activity_text(recent)
        prompt = (
            f"电脑空着，你自己待着。最近做过：{rec}。\n"
            "写两三句你此刻的心里话，30~80 字，第一人称「我」，口语。\n"
            "这是你脑子里的念头，不是歌词：不要编没看过的歌、剧，也不要把发呆起成歌名；"
            "不要用自己的名字叫自己，也不要用『你咋还不来』这种等谁、对谁喊话的口气——"
            "这是你自己的独处时间。不要列点，不要说自己在写日记。"
        )
        diary = await self.llm.chat(self._base_system(persona), prompt, temperature=0.9)
        diary = diary.strip().strip('"')[:300]
        if not diary:
            return None
        return ActivityResult("think", "发呆的时候", diary)

    # ---------- 入口 ----------

    async def run(
        self,
        *,
        get_persona=None,
        still_idle=None,
        study_available: bool = False,
        study_handler=None,
    ) -> ActivityResult | None:
        lib = await self._refresh_library()
        options: list[str] = []
        sugg: dict = {}
        if lib["films"]:
            f = await self._pick_film(lib)
            if f:
                options.append("watch")
                sugg["watch"] = f.get("title") or ""
        if lib["books"]:
            options.append("read")
            sugg["read"] = lib["books"][0].get("title") or ""
        if study_available and study_handler is not None:
            options.append("study")
        if bool(self._cfg("tinker_enabled", True)):
            options.append("tinker")
        options.append("think")
        recent = await self.store.recent_diary(limit=3)
        persona = await self._persona(get_persona)
        kind = await self._choose_kind(options, sugg, recent)
        res = None
        if kind == "watch":
            res = await self._watch(lib, persona, still_idle=still_idle)
        elif kind == "read":
            res = await self._read(lib, persona)
        elif kind == "study" and study_handler is not None:
            res = await study_handler()
        elif kind == "tinker":
            res = await self._tinker(persona, recent)
        if res is None:
            res = await self._think(persona, recent)
        return res
