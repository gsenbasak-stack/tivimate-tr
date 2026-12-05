"""EPG (XMLTV) indirme, birleştirme ve playlist'e göre kırpma.

TiviMate / Kodi gibi oynatıcılar tek bir guide.xml(.gz) adresini sever.
Bu modül birden fazla kaynağı indirir, yalnızca playlist'teki tvg-id'lere ait
kanal ve programları tutar, sonucu sıkıştırılmış tek dosyaya yazar.
"""
from __future__ import annotations

import gzip
import io
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .m3u import Playlist
from .net import fetch_bytes


def _parse_time(s: str) -> datetime | None:
    # XMLTV: 20261205143000 +0300
    try:
        return datetime.strptime(s.strip(), "%Y%m%d%H%M%S %z")
    except ValueError:
        try:
            return datetime.strptime(s.strip()[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def load_xmltv(src: str, timeout: int = 120) -> ET.Element:
    if src.startswith(("http://", "https://")):
        data = fetch_bytes(src, timeout=timeout)
    else:
        data = Path(src).read_bytes()
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
    return ET.parse(io.BytesIO(data)).getroot()


def _norm(s: str) -> str:
    import re
    import unicodedata
    s = unicodedata.normalize("NFKD", s.replace("ı", "i")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(hd|fhd|uhd|sd|tv|tr|turkey|turkiye)\b", "", s)
    return re.sub(r"[^a-z0-9]", "", s)


def build_epg(
    sources: list[str],
    playlist: Playlist | None = None,
    days: int = 3,
    match_names: bool = True,
    log=print,
) -> ET.Element:
    """Kaynakları birleştirir. playlist verilirse yalnızca onun kanalları tutulur.
    match_names: tvg-id EPG'de yoksa kanal adını EPG'deki display-name ile eşleyip
                 playlist'teki tvg-id'yi EPG kimliğine günceller (playlist'i yeniden kaydedin).
    days: şu andan itibaren kaç günlük program tutulacağı (dosya boyutunu küçültür)."""
    now = datetime.now(timezone.utc)
    start_limit, end_limit = now - timedelta(hours=6), now + timedelta(days=days)

    all_ch: dict[str, ET.Element] = {}
    progs: list[ET.Element] = []
    for src in sources:
        try:
            tree = load_xmltv(src)
        except Exception as e:
            log(f"  ! EPG alınamadı: {src} ({type(e).__name__}: {e})")
            continue
        n0, p0 = len(all_ch), len(progs)
        for ch in tree.findall("channel"):
            all_ch.setdefault(ch.get("id", ""), ch)
        for pr in tree.findall("programme"):
            st = _parse_time(pr.get("start", ""))
            if st and not (start_limit <= st <= end_limit):
                continue
            progs.append(pr)
        log(f"  + {src}: {len(all_ch) - n0} kanal, {len(progs) - p0} program")

    wanted: set[str] | None = None
    if playlist is not None:
        wanted = set()
        by_name: dict[str, str] = {}
        if match_names:
            for cid, el in all_ch.items():
                for dn in el.findall("display-name"):
                    by_name.setdefault(_norm(dn.text or ""), cid)
        mapped = 0
        for c in playlist:
            if c.tvg_id in all_ch:
                wanted.add(c.tvg_id)
            elif c.base_id in all_ch:
                wanted.add(c.base_id)
            elif match_names and (cid := by_name.get(_norm(c.clean_name))):
                c.attrs["tvg-id"] = cid
                wanted.add(cid)
                mapped += 1
        if mapped:
            log(f"  ~ {mapped} kanal ada göre EPG ile eşlendi (tvg-id güncellendi)")

    root = ET.Element("tv", {"generator-info-name": "iptvtool"})
    for cid, el in all_ch.items():
        if wanted is None or cid in wanted:
            root.append(el)
    for pr in progs:
        if wanted is None or pr.get("channel", "") in wanted:
            root.append(pr)
    return root


def save_epg(root: ET.Element, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    if p.suffix == ".gz":
        with gzip.open(p, "wb") as f:
            f.write(data)
    else:
        p.write_bytes(data)
    return p


def coverage(playlist: Playlist, root: ET.Element) -> tuple[int, int, list[str]]:
    """(EPG'si olan kanal sayısı, toplam, EPG'si olmayan kanal adları)"""
    ids = {c.get("id") for c in root.findall("channel")}
    missing = [c.name for c in playlist if not ({c.tvg_id, c.base_id} & ids)]
    return len(playlist) - len(missing), len(playlist), missing
