"""Xtream Codes <-> M3U dönüştürücü.

- creds_to_m3u_url: sunucu + kullanıcı + şifre -> get.php M3U adresi
- m3u_url_to_creds: get.php / kanal adresinden kimlik bilgilerini çıkarır
- fetch_live: player_api.php ile canlı kanalları çekip Playlist üretir

Yalnızca hesap sahibi olduğunuz / yetkili olduğunuz servislerle kullanın.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, urlparse

from .m3u import Channel, Playlist
from .net import fetch_text


@dataclass
class XtreamCreds:
    server: str  # http://host:port
    username: str
    password: str

    def m3u_url(self, output: str = "ts", type_: str = "m3u_plus") -> str:
        return (f"{self.server.rstrip('/')}/get.php?username={quote(self.username)}"
                f"&password={quote(self.password)}&type={type_}&output={output}")

    def epg_url(self) -> str:
        return (f"{self.server.rstrip('/')}/xmltv.php?username={quote(self.username)}"
                f"&password={quote(self.password)}")

    def api(self, action: str | None = None, **params) -> str:
        u = (f"{self.server.rstrip('/')}/player_api.php?username={quote(self.username)}"
             f"&password={quote(self.password)}")
        if action:
            u += f"&action={action}"
        for k, v in params.items():
            u += f"&{k}={quote(str(v))}"
        return u


def creds_to_m3u_url(server: str, username: str, password: str, output: str = "ts") -> str:
    return XtreamCreds(server, username, password).m3u_url(output=output)


def m3u_url_to_creds(url: str) -> XtreamCreds | None:
    """get.php?username=..&password=.. veya /live/user/pass/123.ts biçimlerini çözer."""
    p = urlparse(url)
    server = f"{p.scheme}://{p.netloc}"
    q = parse_qs(p.query)
    if "username" in q and "password" in q:
        return XtreamCreds(server, q["username"][0], q["password"][0])
    m = re.match(r"^/(?:live|movie|series)/([^/]+)/([^/]+)/", p.path) or \
        re.match(r"^/([^/]+)/([^/]+)/\d+(?:\.\w+)?$", p.path)
    if m:
        return XtreamCreds(server, m.group(1), m.group(2))
    return None


def fetch_live(creds: XtreamCreds, output: str = "ts", timeout: int = 30) -> Playlist:
    cats = json.loads(fetch_text(creds.api("get_live_categories"), timeout=timeout)) or []
    cat_name = {str(c["category_id"]): c.get("category_name", "") for c in cats}
    streams = json.loads(fetch_text(creds.api("get_live_streams"), timeout=timeout)) or []
    pl = Playlist(header_attrs={"x-tvg-url": creds.epg_url()})
    base = creds.server.rstrip("/")
    for s in streams:
        sid = s.get("stream_id")
        attrs = {
            "tvg-id": s.get("epg_channel_id") or "",
            "tvg-name": s.get("name", ""),
            "tvg-logo": s.get("stream_icon") or "",
            "group-title": cat_name.get(str(s.get("category_id")), ""),
        }
        url = f"{base}/live/{creds.username}/{creds.password}/{sid}.{output}"
        pl.channels.append(Channel(name=s.get("name", str(sid)), url=url,
                                   attrs={k: v for k, v in attrs.items() if v}))
    return pl
