"""本机媒体工具：ffmpeg / 本地 ASR / 字幕 / 电子书切块。只用本机文件和程序。"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
VIDEO_EXTS = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".wmv", ".flv", ".ts")
BOOK_EXTS = (".txt", ".md", ".epub", ".pdf")


def parse_dirs(spec) -> list[str]:
    if isinstance(spec, (list, tuple)):
        parts = [str(x) for x in spec]
    else:
        parts = re.split(r"[\n;；]+", str(spec or ""))
    return [p.strip().strip('"') for p in parts if p and p.strip().strip('"')]


def parse_exts(spec, default) -> tuple[str, ...]:
    parts = re.split(r"[,;\s]+", str(spec or "")) if not isinstance(spec, (list, tuple)) else list(spec)
    out = []
    for p in parts:
        p = str(p).strip().lower()
        if not p:
            continue
        if not p.startswith("."):
            p = "." + p
        out.append(p)
    return tuple(out) or tuple(default)


def find_ffmpeg(configured: str = "") -> str:
    if configured and os.path.isfile(configured):
        return configured
    which = shutil.which("ffmpeg")
    if which:
        return which
    local = os.environ.get("LOCALAPPDATA")
    if local:
        cand = os.path.join(local, "Microsoft", "WinGet", "Links", "ffmpeg.exe")
        if os.path.isfile(cand):
            return cand
    return configured or ""


def find_asr(configured: str, ffmpeg: str) -> str:
    need = ("sherpa-onnx-offline.exe", "model.int8.onnx", "tokens.txt")
    cands = []
    if configured:
        cands.append(configured)
    if ffmpeg and os.path.isfile(ffmpeg):
        root = os.path.dirname(os.path.dirname(os.path.dirname(ffmpeg)))  # <root>/ffmpeg/bin/ffmpeg.exe
        cands.append(os.path.join(root, "asr"))
        cands.append(os.path.join(os.path.dirname(ffmpeg), "asr"))
    for c in cands:
        if c and all(os.path.isfile(os.path.join(c, n)) for n in need):
            return c
    return ""


def scan_media(dirs, exts, *, max_depth: int = 4) -> list[str]:
    out: list[str] = []
    for root in parse_dirs(dirs):
        if not os.path.isdir(root):
            continue
        base_depth = root.rstrip("\\/").count(os.sep)
        for dp, dn, fn in os.walk(root):
            depth = dp.rstrip("\\/").count(os.sep) - base_depth
            if depth >= max_depth:
                dn[:] = []
            dn[:] = [d for d in dn if not d.startswith(".")]
            for f in fn:
                if f.lower().endswith(tuple(exts)):
                    out.append(os.path.join(dp, f))
    # 去重、按文件名稳定排序
    return sorted(dict.fromkeys(out), key=lambda p: (os.path.basename(p).lower(), p))


def strip_subtitle_text(text: str) -> str:
    text = re.sub(r"\{[^}]*\}", "", str(text or ""))
    text = re.sub(r"<[^>]+>", "", text)
    lines = []
    for line in text.replace("\r", "\n").split("\n"):
        s = line.strip()
        if not s or s.isdigit() or "-->" in s or s.startswith("NOTE"):
            continue
        lines.append(s)
    # 去掉重复的相邻字幕
    dedup = []
    for s in lines:
        if not dedup or dedup[-1] != s:
            dedup.append(s)
    return " ".join(dedup).strip()


def find_subtitle(video_path: str) -> str:
    stem, _ = os.path.splitext(video_path)
    for ext in (".srt", ".ass", ".ssa", ".vtt", ".txt"):
        cand = stem + ext
        if os.path.isfile(cand):
            return cand
    # 同目录同名的其他语言字幕，比如 movie.zh.srt
    d = os.path.dirname(video_path)
    base = os.path.splitext(os.path.basename(video_path))[0]
    try:
        for f in os.listdir(d):
            low = f.lower()
            if low.startswith(base.lower()) and low.rsplit(".", 1)[-1] in ("srt", "ass", "ssa", "vtt"):
                return os.path.join(d, f)
    except OSError:
        pass
    return ""


def subtitle_excerpt(video_path: str, start: float, seconds: float, duration: float) -> str:
    sub = find_subtitle(video_path)
    if not sub:
        return ""
    try:
        text = strip_subtitle_text(open(sub, encoding="utf-8", errors="ignore").read())
    except Exception:
        return ""
    if not text:
        return ""
    total = max(1, len(text))
    if duration and duration > 0:
        frac = max(0.0, min(0.99, float(start) / float(duration)))
        span = max(0.02, min(0.5, float(seconds) / float(duration)))
        a = int(total * frac)
        b = min(total, a + int(total * span))
        return text[a:b] or text[:1200]
    # 没时长信息：按 start/seconds 粗切成线性段
    a = int(total * (start % 3600) / 3600.0)
    return text[a : a + 1200] or text[:1200]


def _run(args, *, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        capture_output=True,
        timeout=timeout,
        creationflags=NO_WINDOW,
    )


def probe_duration(ffmpeg: str, video_path: str) -> float:
    exe = os.path.join(os.path.dirname(ffmpeg), "ffprobe.exe") if ffmpeg else ""
    if not os.path.isfile(exe):
        exe = shutil.which("ffprobe") or ""
    if not exe:
        return 0.0
    try:
        p = _run(
            [exe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", video_path],
            timeout=30,
        )
        return float(p.stdout.decode("utf-8", "ignore").strip().splitlines()[0])
    except Exception:
        return 0.0


def transcribe_window(
    ffmpeg: str, asr_dir: str, video_path: str, start: float, seconds: float, tmp_dir: str
) -> str:
    """把视频这一段的声音转成文字（本机 SenseVoice）。"""
    if not ffmpeg or not asr_dir:
        return ""
    os.makedirs(tmp_dir, exist_ok=True)
    work = tempfile.mkdtemp(prefix="alone_asr_", dir=tmp_dir)
    try:
        wav = os.path.join(work, "seg.wav")
        r = _run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", str(max(0.0, float(start))),
             "-t", str(max(1.0, float(seconds))), "-i", video_path, "-vn",
             "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-y", wav],
            timeout=max(60, int(seconds) * 2 + 30),
        )
        if r.returncode != 0 or not os.path.isfile(wav):
            return ""
        args = [
            os.path.join(asr_dir, "sherpa-onnx-offline.exe"),
            "--num-threads=%d" % max(1, min(4, os.cpu_count() or 1)),
            "--tokens=%s" % os.path.join(asr_dir, "tokens.txt"),
            "--sense-voice-model=%s" % os.path.join(asr_dir, "model.int8.onnx"),
            "--sense-voice-use-itn=1",
            "--sense-voice-language=zh",
            wav,
        ]
        p = _run(args, timeout=60 + 3 * min(float(seconds), 300.0))
        out = (p.stdout or b"").decode("utf-8", "replace") + (p.stderr or b"").decode("utf-8", "replace")
        text = ""
        for line in out.splitlines():
            if not line.startswith("{"):
                continue
            try:
                payload = json.loads(line)
            except ValueError:
                continue
            seg = re.sub(r"<\|[^|>]*\|>", "", str(payload.get("text") or "")).strip()
            if seg:
                text += ("" if not text or text[-1] in "，。！？、,.!?…" else "，") + seg
        return text.strip()
    except Exception:
        return ""
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _epub_text(path: str) -> str:
    """简易 EPUB 抽文本：container → opf → spine。"""
    import xml.etree.ElementTree as ET

    try:
        import bs4
    except Exception:
        return ""
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            try:
                root = ET.fromstring(z.read("META-INF/container.xml"))
            except Exception:
                return ""
            opf_path = ""
            for el in root.iter():
                if el.tag.lower().endswith("rootfile"):
                    opf_path = el.attrib.get("full-path", "")
                    break
            if not opf_path or opf_path not in names:
                return ""
            base = os.path.dirname(opf_path).replace("\\", "/")
            opf = ET.fromstring(z.read(opf_path))
            manifest = {}
            for el in opf.iter():
                if el.tag.lower().endswith("item"):
                    manifest[el.attrib.get("id", "")] = (
                        el.attrib.get("href", ""), el.attrib.get("media-type", "")
                    )
            spine = []
            for el in opf.iter():
                if el.tag.lower().endswith("itemref"):
                    spine.append(el.attrib.get("idref", ""))
            parts = []
            for idref in spine:
                href, mt = manifest.get(idref, ("", ""))
                if not href or "html" not in (mt or "html"):
                    continue
                hp = os.path.normpath(os.path.join(base, href.replace("/", os.sep))).replace("\\", "/")
                if hp not in names:
                    continue
                try:
                    html = z.read(hp).decode("utf-8", "ignore")
                    parts.append(bs4.BeautifulSoup(html, "html.parser").get_text("\n"))
                except Exception:
                    continue
            text = "\n".join(parts)
            text = re.sub(r"[ \t]+", " ", text)
            text = re.sub(r"\n{3,}", "\n\n", text)
            return text.strip()
    except Exception:
        return ""


def _pdf_text(path: str) -> str:
    try:
        import fitz  # type: ignore

        doc = fitz.open(path)
        try:
            return "\n".join(page.get_text() for page in doc)
        finally:
            doc.close()
    except Exception:
        return ""


def book_text(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in (".txt", ".md"):
            return open(path, encoding="utf-8", errors="ignore").read()
        if ext == ".epub":
            return _epub_text(path)
        if ext == ".pdf":
            return _pdf_text(path)
    except Exception:
        return ""
    return ""


def read_book_chunk(path: str, cursor: int, max_chars: int) -> dict:
    text = book_text(path)
    total = len(text)
    cur = max(0, min(int(cursor or 0), total))
    # 跳过空白的开头
    while cur < total and text[cur].isspace():
        cur += 1
    if cur >= total:
        return {"text": "", "cursor": total, "total": total, "finished": True}
    chunk = text[cur : cur + max(1, int(max_chars))]
    new_cur = cur + len(chunk)
    finished = new_cur >= total
    return {"text": chunk, "cursor": new_cur, "total": total, "finished": finished}
