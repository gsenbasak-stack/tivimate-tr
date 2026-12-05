"""Basit HTTP yardımcıları (yalnızca standart kütüphane)."""
from __future__ import annotations

import gzip
import urllib.request

DEFAULT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) iptvtool/1.0"


def open_url(url: str, timeout: int = 15, headers: dict | None = None, method: str = "GET"):
    h = {"User-Agent": DEFAULT_UA, **(headers or {})}
    req = urllib.request.Request(url, headers=h, method=method)
    return urllib.request.urlopen(req, timeout=timeout)


def fetch_bytes(url: str, timeout: int = 60, headers: dict | None = None) -> bytes:
    with open_url(url, timeout=timeout, headers=headers) as r:
        data = r.read()
    if data[:2] == b"\x1f\x8b":  # gzip
        data = gzip.decompress(data)
    return data


def fetch_text(url: str, timeout: int = 60, headers: dict | None = None) -> str:
    return fetch_bytes(url, timeout, headers).decode("utf-8", errors="replace")
