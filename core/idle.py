"""什么时候算「电脑空着，她可以自己待一会儿」。"""
from __future__ import annotations

import ctypes
import sys


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def idle_seconds() -> float:
    """Windows：距离上一次键鼠输入多少秒；拿不到返回 0（宁可不动）。"""
    if sys.platform != "win32":
        return 0.0
    try:
        info = _LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        tick = int(ctypes.windll.kernel32.GetTickCount64())
        elapsed = (tick - int(info.dwTime)) & 0xFFFFFFFF
        return elapsed / 1000.0
    except Exception:
        return 0.0


def should_rest(
    idle: float,
    chat_age: float,
    *,
    idle_minutes: int = 20,
    chat_quiet_minutes: int = 15,
) -> tuple[bool, str]:
    """空闲有两个条件：键鼠停了够久，而且她没在跟人说话。"""
    idle_need = max(1, int(idle_minutes or 20)) * 60
    chat_need = max(1, int(chat_quiet_minutes or 15)) * 60
    if float(idle) < idle_need:
        return False, "还在动"
    if float(chat_age) < chat_need:
        return False, "还在聊天"
    return True, "电脑空着"
