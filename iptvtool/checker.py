"""Ölü link tarayıcı (M3U Checker).

Her kanal için akış adresine istek atar; HLS (.m3u8) ise yanıtın gerçekten
#EXTM3U ile başladığını da doğrular. Paralel çalışır.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from .m3u import Channel, Playlist
from .net import open_url

SKIP_SCHEMES = ("rtmp://", "rtsp://", "udp://", "rtp://", "mms://")


def check_channel(ch: Channel, timeout: int = 10) -> Channel:
    if ch.url.startswith(SKIP_SCHEMES):
        ch.status = "skipped"  # HTTP dışı protokoller test edilmez
        return ch
    start = time.monotonic()
    try:
        with open_url(ch.url, timeout=timeout, headers=ch.http_headers()) as r:
            chunk = r.read(2048)
            code = r.status
            ctype = (r.headers.get("Content-Type") or "").lower()
        ch.latency_ms = int((time.monotonic() - start) * 1000)
        if code >= 400:
            ch.status = f"dead:{code}"
        elif (".m3u8" in ch.url or "mpegurl" in ctype) and b"#EXTM3U" not in chunk[:512]:
            ch.status = "dead:not-hls"
        elif not chunk:
            ch.status = "dead:empty"
        else:
            ch.status = "ok"
    except Exception as e:  # zaman aşımı, DNS, SSL, 403 vb.
        code = getattr(e, "code", None)
        if code in (401, 403, 451):
            ch.status = f"blocked:{code}"  # çoğunlukla bölge kısıtı; Türkiye'den açılabilir
        else:
            ch.status = f"dead:{code}" if code else f"error:{type(e).__name__}"
    return ch


def check_playlist(
    pl: Playlist,
    workers: int = 30,
    timeout: int = 10,
    progress: Callable[[int, int, Channel], None] | None = None,
) -> Playlist:
    total = len(pl.channels)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(check_channel, ch, timeout) for ch in pl.channels]
        for i, f in enumerate(as_completed(futs), 1):
            if progress:
                progress(i, total, f.result())
    return pl


def split_alive(pl: Playlist, keep_skipped: bool = True,
                keep_blocked: bool = True, keep_errors: bool = False) -> tuple[Playlist, Playlist]:
    """keep_errors=True: zaman aşımı/bağlantı hatalarını silmez (yurt dışı sunucudan
    test ederken bölge kısıtlı yayınlar yanıt vermeyebilir); yalnız kesin ölüler (404 vb.) atılır."""
    alive, dead = Playlist(header_attrs=dict(pl.header_attrs)), Playlist()
    for ch in pl.channels:
        ok = (ch.status == "ok" or (keep_skipped and ch.status == "skipped")
              or (keep_blocked and (ch.status or "").startswith("blocked"))
              or (keep_errors and (ch.status or "").startswith("error")))
        (alive if ok else dead).channels.append(ch)
    return alive, dead
