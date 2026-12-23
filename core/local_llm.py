"""只走本机 Ollama 的小模型客户端——她独处时的「脑子」，不花 API 钱。"""
from __future__ import annotations

import ipaddress
import json
import re
from urllib.parse import urlparse

import aiohttp


class LocalLLMError(RuntimeError):
    pass


def is_local_endpoint(url: str) -> bool:
    """只允许 localhost / 回环 / 内网地址，避免偷偷走到付费 API。"""
    try:
        host = (urlparse(str(url)).hostname or "").strip().lower()
        if host in ("localhost", "::1"):
            return True
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private
    except Exception:
        return False


def clean_reply(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"<think>.*?</think>", "", s, flags=re.S | re.I)
    s = s.replace("<|endoftext|>", "")
    return s.strip()


class LocalLLM:
    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "qwen2.5:7b",
        timeout: int = 240,
        num_ctx: int = 4096,
        keep_alive: str = "0s",
    ) -> None:
        self.base_url = str(base_url or "http://127.0.0.1:11434").rstrip("/")
        self.model = str(model or "").strip()
        self.timeout = max(10, int(timeout or 240))
        self.num_ctx = max(1024, int(num_ctx or 4096))
        self.keep_alive = str(keep_alive or "0s")

    def _chat_url(self) -> str:
        return self.base_url + "/api/chat"

    def build_payload(
        self,
        system: str,
        prompt: str,
        *,
        temperature: float = 0.8,
    ) -> dict:
        messages = []
        if system:
            messages.append({"role": "system", "content": str(system)})
        messages.append({"role": "user", "content": str(prompt)})
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "keep_alive": self.keep_alive,
            "options": {"temperature": float(temperature), "num_ctx": self.num_ctx},
        }
        return payload

    async def chat(self, system: str, prompt: str, *, temperature: float = 0.8) -> str:
        if not self.model:
            raise LocalLLMError("还没配置本机模型名")
        if not is_local_endpoint(self.base_url):
            raise LocalLLMError(f"只允许本地 Ollama：{self.base_url}")
        payload = self.build_payload(system, prompt, temperature=temperature)
        timeout = aiohttp.ClientTimeout(total=self.timeout)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(self._chat_url(), json=payload) as r:
                    text = await r.text()
                    if r.status >= 400:
                        raise LocalLLMError(f"Ollama HTTP {r.status}: {text[:300]}")
                    data = json.loads(text)
        except LocalLLMError:
            raise
        except Exception as e:
            raise LocalLLMError(f"本机 Ollama 没响应：{e!r}")
        msg = (data.get("message") or {}).get("content") or ""
        reply = clean_reply(msg)
        if not reply:
            raise LocalLLMError("本机模型回了空话")
        return reply

    async def has_model(self) -> bool:
        try:
            timeout = aiohttp.ClientTimeout(total=8)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(self.base_url + "/api/tags") as r:
                    if r.status >= 400:
                        return False
                    data = await r.json(content_type=None)
            names = [str(x.get("name") or "") for x in data.get("models", [])]
            return any(n == self.model or n.startswith(self.model + ":") for n in names)
        except Exception:
            return False
