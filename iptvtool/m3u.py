"""M3U / M3U8 okuma ve yazma.

Desteklenen satırlar:
  #EXTM3U  (başlık; x-tvg-url / url-tvg özellikleri korunur)
  #EXTINF  (süre, özellikler, kanal adı)
  #EXTVLCOPT / #KODIPROP / #EXTGRP  (kanala ait ek satırlar)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
QUALITY_RE = re.compile(r"\((\d{3,4})[pi]\)")


@dataclass
class Channel:
    name: str
    url: str
    duration: str = "-1"
    attrs: dict[str, str] = field(default_factory=dict)
    extra: list[str] = field(default_factory=list)  # #EXTVLCOPT, #KODIPROP vb.
    status: str | None = None  # checker tarafından doldurulur: ok / dead / error
    latency_ms: int | None = None

    # --- Kolay erişim özellikleri ---
    @property
    def tvg_id(self) -> str:
        return self.attrs.get("tvg-id", "")

    @property
    def base_id(self) -> str:
        """'TRT1.tr@HD' -> 'TRT1.tr' (iptv-org veri tabanı anahtarı)."""
        return self.tvg_id.split("@", 1)[0]

    @property
    def group(self) -> str:
        return self.attrs.get("group-title", "")

    @property
    def quality(self) -> int:
        """Addaki '(1080p)' gibi ifadeden çözünürlük; yoksa 0."""
        m = QUALITY_RE.search(self.name)
        return int(m.group(1)) if m else 0

    @property
    def clean_name(self) -> str:
        """Kalite ve [Not 24/7] gibi ekleri atılmış ad."""
        n = QUALITY_RE.sub("", self.name)
        n = re.sub(r"\[[^\]]*\]", "", n)
        return re.sub(r"\s+", " ", n).strip(" Ⓢ ⓉⓎⒼ+")

    def http_headers(self) -> dict[str, str]:
        """#EXTVLCOPT satırlarından User-Agent / Referer başlıklarını çıkarır."""
        h: dict[str, str] = {}
        for line in self.extra:
            low = line.lower()
            if low.startswith("#extvlcopt:http-user-agent="):
                h["User-Agent"] = line.split("=", 1)[1]
            elif low.startswith("#extvlcopt:http-referrer="):
                h["Referer"] = line.split("=", 1)[1]
        for key, hdr in (("http-user-agent", "User-Agent"), ("http-referrer", "Referer")):
            if key in self.attrs:
                h.setdefault(hdr, self.attrs[key])
        return h

    def to_m3u(self) -> str:
        attr_str = " ".join(f'{k}="{v}"' for k, v in self.attrs.items())
        head = f"#EXTINF:{self.duration}" + (f" {attr_str}" if attr_str else "")
        return "\n".join([f"{head},{self.name}", *self.extra, self.url])


@dataclass
class Playlist:
    channels: list[Channel] = field(default_factory=list)
    header_attrs: dict[str, str] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.channels)

    def __iter__(self):
        return iter(self.channels)

    @property
    def epg_urls(self) -> list[str]:
        raw = self.header_attrs.get("x-tvg-url") or self.header_attrs.get("url-tvg") or ""
        return [u.strip() for u in raw.split(",") if u.strip()]

    def to_m3u(self) -> str:
        attr_str = " ".join(f'{k}="{v}"' for k, v in self.header_attrs.items())
        lines = ["#EXTM3U" + (f" {attr_str}" if attr_str else "")]
        lines += [c.to_m3u() for c in self.channels]
        return "\n".join(lines) + "\n"

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(self.to_m3u(), encoding="utf-8")
        return p


def parse(text: str) -> Playlist:
    pl = Playlist()
    pending: dict | None = None
    extras: list[str] = []

    for raw in text.splitlines():
        line = raw.strip().lstrip("﻿")
        if not line:
            continue
        if line.startswith("#EXTM3U"):
            pl.header_attrs.update(ATTR_RE.findall(line))
        elif line.startswith("#EXTINF"):
            body = line[len("#EXTINF:"):]
            # Ad, tırnak dışındaki ilk virgülden sonra gelir
            in_q, split_at = False, -1
            for i, ch in enumerate(body):
                if ch == '"':
                    in_q = not in_q
                elif ch == "," and not in_q:
                    split_at = i
                    break
            meta, name = (body[:split_at], body[split_at + 1:]) if split_at >= 0 else (body, "")
            duration = meta.split(" ", 1)[0] or "-1"
            pending = {"name": name.strip(), "duration": duration, "attrs": dict(ATTR_RE.findall(meta))}
            extras = []
        elif line.startswith("#EXTGRP:") and pending is not None:
            pending["attrs"].setdefault("group-title", line.split(":", 1)[1].strip())
        elif line.startswith("#"):
            if pending is not None:
                extras.append(line)
        else:
            if pending is None:  # #EXTINF'siz çıplak URL
                pending = {"name": line.rsplit("/", 1)[-1], "duration": "-1", "attrs": {}}
            pl.channels.append(Channel(url=line, extra=extras, **pending))
            pending, extras = None, []
    return pl


def load(path_or_url: str, timeout: int = 30) -> Playlist:
    """Yerel dosya veya http(s) adresinden playlist yükler."""
    if path_or_url.startswith(("http://", "https://")):
        from .net import fetch_text
        return parse(fetch_text(path_or_url, timeout=timeout))
    return parse(Path(path_or_url).read_text(encoding="utf-8", errors="replace"))


def merge(*playlists: Playlist) -> Playlist:
    out = Playlist()
    epg: list[str] = []
    for pl in playlists:
        out.channels.extend(pl.channels)
        for u in pl.epg_urls:
            if u not in epg:
                epg.append(u)
    if epg:
        out.header_attrs["x-tvg-url"] = ",".join(epg)
    return out
