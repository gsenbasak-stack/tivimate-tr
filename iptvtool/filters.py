"""Filtreleme, tekilleştirme ve sıralama."""
from __future__ import annotations

import re
import unicodedata

from .m3u import Channel, Playlist


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _match_any(value: str, needles: list[str] | None) -> bool:
    if not needles:
        return True
    v = value.lower()
    return any(n.lower() in v for n in needles)


def filter_playlist(
    pl: Playlist,
    include_groups: list[str] | None = None,
    exclude_groups: list[str] | None = None,
    include_names: list[str] | None = None,  # regex
    exclude_names: list[str] | None = None,  # regex
    countries: list[str] | None = None,      # tvg-id sonekine göre: tr, de ...
    min_quality: int = 0,
    drop_not_247: bool = False,
    drop_geo_blocked: bool = False,
    include_ids: list[str] | None = None,    # regex, tvg-id (feed'siz) ile tam eşleşme
    exclude_ids: list[str] | None = None,
) -> Playlist:
    out = Playlist(header_attrs=dict(pl.header_attrs))
    inc_re = [re.compile(p, re.I) for p in include_names or []]
    exc_re = [re.compile(p, re.I) for p in exclude_names or []]
    cset = {c.lower() for c in countries or []}
    inc_id = [re.compile(p, re.I) for p in include_ids or []]
    exc_id = [re.compile(p, re.I) for p in exclude_ids or []]

    for ch in pl.channels:
        if inc_id and not any(r.fullmatch(ch.base_id) for r in inc_id):
            continue
        if any(r.fullmatch(ch.base_id) for r in exc_id):
            continue
        groups = ch.group.split(";") if ch.group else [""]
        if include_groups and not any(_match_any(g, include_groups) for g in groups):
            continue
        if exclude_groups and any(g and _match_any(g, exclude_groups) for g in groups):
            continue
        if inc_re and not any(r.search(ch.name) for r in inc_re):
            continue
        if any(r.search(ch.name) for r in exc_re):
            continue
        if cset:
            suffix = ch.base_id.rsplit(".", 1)[-1].lower() if "." in ch.base_id else ""
            country_attr = ch.attrs.get("tvg-country", "").lower()
            if suffix not in cset and not (cset & set(country_attr.split(";"))):
                continue
        if min_quality and 0 < ch.quality < min_quality:
            continue
        if drop_not_247 and "[not 24/7]" in ch.name.lower():
            continue
        if drop_geo_blocked and "[geo-blocked]" in ch.name.lower():
            continue
        out.channels.append(ch)
    return out


def dedupe(pl: Playlist, by: str = "url", prefer_quality: bool = True) -> Playlist:
    """by='url' aynı adresi, by='id' aynı kanalı (tvg-id / normalize ad) tekilleştirir.
    by='id' modunda en yüksek kaliteli ve (varsa) çalışan sürüm tutulur."""
    if by == "url":
        seen, out = set(), Playlist(header_attrs=dict(pl.header_attrs))
        for ch in pl.channels:
            key = ch.url.strip()
            if key not in seen:
                seen.add(key)
                out.channels.append(ch)
        return out

    best: dict[str, Channel] = {}
    order: list[str] = []
    for ch in pl.channels:
        key = ch.base_id.lower() or _norm(ch.clean_name)
        cur = best.get(key)
        if cur is None:
            best[key] = ch
            order.append(key)
            continue
        score_new = ((ch.status in (None, "ok")), ch.quality if prefer_quality else 0)
        score_cur = ((cur.status in (None, "ok")), cur.quality if prefer_quality else 0)
        if score_new > score_cur:
            best[key] = ch
    return Playlist(channels=[best[k] for k in order], header_attrs=dict(pl.header_attrs))


def sort_playlist(pl: Playlist, keys: list[str] | None = None,
                  priority_names: list[str] | None = None) -> Playlist:
    """keys: 'group', 'name', 'quality'. priority_names listedeki kanallar en üste."""
    keys = keys or ["group", "name"]
    prio = [p.lower() for p in priority_names or []]

    def key(ch: Channel):
        cn = ch.clean_name.lower()
        p = next((i for i, n in enumerate(prio) if n == cn), len(prio))
        parts: list = [p]
        for k in keys:
            if k == "group":
                parts.append(ch.group.lower())
            elif k == "name":
                parts.append(_norm(ch.clean_name))
            elif k == "quality":
                parts.append(-ch.quality)
        return parts

    return Playlist(channels=sorted(pl.channels, key=key), header_attrs=dict(pl.header_attrs))


def rename_groups(pl: Playlist, mapping: dict[str, str]) -> Playlist:
    """Grup adlarını değiştirir: {'News': 'Haber', 'Sports': 'Spor'}"""
    low = {k.lower(): v for k, v in mapping.items()}
    for ch in pl.channels:
        if ch.group:
            parts = [low.get(g.lower(), g) for g in ch.group.split(";")]
            ch.attrs["group-title"] = ";".join(parts)
    return pl
