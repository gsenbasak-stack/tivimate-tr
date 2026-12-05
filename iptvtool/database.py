"""iptv-org/database ile zenginleştirme.

Kanal logosu, kategori (group-title), ülke bilgisi ekler; NSFW ve
blocklist'teki (DMCA vb.) kanalları ayıklar. Veri: sources/iptv-org_database/data
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from .m3u import Playlist

# iptv-org kategori adları -> Türkçe grup adı (istediğiniz gibi değiştirin)
CATEGORY_TR = {
    "news": "Haber", "sports": "Spor", "documentary": "Belgesel", "movies": "Sinema",
    "series": "Dizi", "kids": "Çocuk", "music": "Müzik", "general": "Genel",
    "entertainment": "Eğlence", "religious": "Dini", "education": "Eğitim",
    "business": "Ekonomi", "cooking": "Yemek", "travel": "Gezi", "lifestyle": "Yaşam",
    "comedy": "Komedi", "culture": "Kültür", "science": "Bilim", "weather": "Hava Durumu",
    "shop": "Alışveriş", "animation": "Animasyon", "classic": "Klasik", "family": "Aile",
    "legislative": "Meclis", "outdoor": "Doğa", "relax": "Rahatlama", "auto": "Otomobil",
    "public": "Kamu", "undefined": "Diğer",
}


@dataclass
class ChannelDB:
    channels: dict[str, dict] = field(default_factory=dict)
    logos: dict[str, str] = field(default_factory=dict)
    blocked: dict[str, str] = field(default_factory=dict)  # id -> reason

    @classmethod
    def load(cls, data_dir: str | Path) -> "ChannelDB":
        d = Path(data_dir)
        db = cls()
        with open(d / "channels.csv", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                db.channels[row["id"]] = row
        with open(d / "logos.csv", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                # Kanal geneli logo (feed boş) öncelikli
                if row["channel"] not in db.logos or not row.get("feed"):
                    db.logos[row["channel"]] = row["url"]
        bl = d / "blocklist.csv"
        if bl.exists():
            with open(bl, encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    db.blocked[row["channel"]] = row["reason"]
        return db


def enrich(
    pl: Playlist,
    db: ChannelDB,
    add_logo: bool = True,
    set_group: bool = True,
    translate_groups: bool = True,
    drop_nsfw: bool = True,
    drop_blocked: bool = True,
    drop_closed: bool = True,
) -> Playlist:
    out = Playlist(header_attrs=dict(pl.header_attrs))
    for ch in pl.channels:
        cid = ch.base_id
        info = db.channels.get(cid)
        if drop_blocked and cid in db.blocked:
            continue
        if info:
            if drop_nsfw and info.get("is_nsfw", "").upper() == "TRUE":
                continue
            if drop_closed and info.get("closed"):
                continue
            if add_logo and not ch.attrs.get("tvg-logo") and cid in db.logos:
                ch.attrs["tvg-logo"] = db.logos[cid]
            if info.get("country"):
                ch.attrs.setdefault("tvg-country", info["country"])
            if set_group and not ch.group:
                cats = [c for c in info.get("categories", "").split(";") if c] or ["undefined"]
                if translate_groups:
                    cats = [CATEGORY_TR.get(c, c.title()) for c in cats]
                ch.attrs["group-title"] = ";".join(cats)
        elif set_group and not ch.group:
            ch.attrs["group-title"] = "Diğer" if translate_groups else "undefined"
        out.channels.append(ch)
    return out
