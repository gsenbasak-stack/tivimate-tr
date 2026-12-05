"""Hazır kaynaklar: iptv-org ve Free-TV.

Önce yerel klonu (sources/ klasörü) kullanır; yoksa internetten indirir.
Yerel klonları güncellemek için: python -m iptvtool update
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from .m3u import Playlist, load, merge

ROOT = Path(__file__).resolve().parent.parent
SOURCES_DIR = ROOT / "sources"

REPOS = {
    "iptv-org_iptv": "https://github.com/iptv-org/iptv",
    "iptv-org_database": "https://github.com/iptv-org/database",
    "iptv-org_awesome-iptv": "https://github.com/iptv-org/awesome-iptv",
    "Free-TV_IPTV": "https://github.com/Free-TV/IPTV",
}

# iptv-org'un yayınladığı hazır listeler (GitHub Pages)
IPTV_ORG = "https://iptv-org.github.io/iptv"
URLS = {
    "all": f"{IPTV_ORG}/index.m3u",
    "country": f"{IPTV_ORG}/countries/{{code}}.m3u",       # tr, de, us ...
    "category": f"{IPTV_ORG}/categories/{{code}}.m3u",     # news, sports, documentary ...
    "language": f"{IPTV_ORG}/languages/{{code}}.m3u",      # tur, eng ...
    "freetv": "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8",
}

EPG_DEFAULTS = {
    "tr": ["https://epgshare01.online/epgshare01/epg_ripper_TR1.xml.gz"],
}


def update_repos(names: list[str] | None = None, log=print) -> None:
    SOURCES_DIR.mkdir(exist_ok=True)
    for name, url in REPOS.items():
        if names and name not in names:
            continue
        dest = SOURCES_DIR / name
        if (dest / ".git").exists():
            log(f"Güncelleniyor: {name}")
            subprocess.run(["git", "-C", str(dest), "pull", "--ff-only", "-q"], check=False)
        else:
            log(f"Klonlanıyor: {name}")
            subprocess.run(["git", "clone", "--depth", "1", "-q", url, str(dest)], check=False)


def iptv_org_country(code: str) -> Playlist:
    """Ülke listesi. Yerel klonda streams/<kod>.m3u + <kod>_*.m3u (pluto, samsung...) birleştirilir."""
    code = code.lower()
    local = SOURCES_DIR / "iptv-org_iptv" / "streams"
    if local.exists():
        files = sorted(local.glob(f"{code}.m3u")) + sorted(local.glob(f"{code}_*.m3u"))
        if files:
            return merge(*(load(str(f)) for f in files))
    return load(URLS["country"].format(code=code))


def iptv_org_all_local() -> Playlist:
    local = SOURCES_DIR / "iptv-org_iptv" / "streams"
    return merge(*(load(str(f)) for f in sorted(local.glob("*.m3u"))))


def iptv_org_category(code: str) -> Playlist:
    return load(URLS["category"].format(code=code.lower()))


def iptv_org_language(code: str) -> Playlist:
    return load(URLS["language"].format(code=code.lower()))


def freetv(country_group: str | None = None) -> Playlist:
    """Free-TV listesi. country_group: 'Turkey', 'Germany' gibi group-title değeri."""
    local = SOURCES_DIR / "Free-TV_IPTV" / "playlist.m3u8"
    pl = load(str(local)) if local.exists() else load(URLS["freetv"])
    if country_group:
        pl.channels = [c for c in pl.channels if c.group.lower() == country_group.lower()]
        for c in pl.channels:  # grup ülke adıdır; kategoriyi veri tabanı versin
            c.attrs.pop("group-title", None)
    return pl


def resolve(spec: str) -> Playlist:
    """Kısa kaynak tanımı çözer:
       iptv-org:country:tr | iptv-org:category:news | iptv-org:language:tur
       iptv-org:all | freetv | freetv:Turkey | <dosya yolu> | <http adresi>"""
    if Path(spec).exists() or spec.startswith(("http://", "https://")):
        return load(spec)
    parts = spec.split(":")
    if parts[0] == "iptv-org":
        kind = parts[1]
        if kind == "all":
            local = SOURCES_DIR / "iptv-org_iptv" / "streams"
            return iptv_org_all_local() if local.exists() else load(URLS["all"])
        return {"country": iptv_org_country, "category": iptv_org_category,
                "language": iptv_org_language}[kind](parts[2])
    if parts[0] == "freetv":
        return freetv(parts[1] if len(parts) > 1 else None)
    return load(spec)
