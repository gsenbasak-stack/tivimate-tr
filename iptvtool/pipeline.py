"""config.toml'a göre uçtan uca liste üretimi:
kaynakları topla -> zenginleştir -> filtrele -> tekilleştir -> test et -> sırala -> yaz -> EPG
"""
from __future__ import annotations

import copy
import json
import tomllib
from datetime import datetime
from pathlib import Path

from . import checker, filters, sources
from .database import ChannelDB, enrich
from .epg import build_epg, coverage, save_epg
from .m3u import merge


def run(config_path: str | Path, log=print, skip_check: bool = False, skip_epg: bool = False) -> dict:
    cfg = tomllib.loads(Path(config_path).read_text(encoding="utf-8"))
    out_cfg = cfg.get("output", {})
    out_dir = Path(out_cfg.get("dir", "output"))
    stats: dict = {"started": datetime.now().isoformat(timespec="seconds")}

    # 1) Kaynaklar + 2) zenginleştirme + 3) filtre
    ecfg = cfg.get("enrich", {})
    db_dir = sources.SOURCES_DIR / "iptv-org_database" / "data"
    db = ChannelDB.load(db_dir) if ecfg.get("enabled", True) and db_dir.exists() else None
    cache: dict[str, object] = {}
    lists = []

    def collect(specs):
        got = []
        for spec in specs:
            if spec not in cache:
                try:
                    pl_ = sources.resolve(spec)
                    if db is not None:
                        pl_ = enrich(pl_, db, translate_groups=ecfg.get("translate_groups", True),
                                     drop_nsfw=ecfg.get("drop_nsfw", True))
                    log(f"Kaynak: {spec} -> {len(pl_)} kanal")
                    cache[spec] = pl_
                    lists.append(pl_)
                except Exception as e:
                    log(f"! Kaynak alınamadı: {spec} ({e})")
                    continue
            got.append(cache[spec])
        return merge(*got)

    def apply_filter(pl_, f):
        return filters.filter_playlist(
            pl_,
            include_groups=f.get("include_groups"), exclude_groups=f.get("exclude_groups"),
            include_names=f.get("include_names"), exclude_names=f.get("exclude_names"),
            countries=f.get("countries"), min_quality=f.get("min_quality", 0),
            drop_not_247=f.get("drop_not_247", False), drop_geo_blocked=f.get("drop_geo_blocked", False),
            include_ids=f.get("include_ids"), exclude_ids=f.get("exclude_ids"),
        )

    f = cfg.get("filter", {})
    sections = cfg.get("section", [])
    if sections:
        # Her bölüm kendi kaynak/filtresiyle seçilir ve kendi grup adını alır
        parts = []
        for sec in sections:
            part = apply_filter(collect(sec.get("sources", [])), sec)
            # Kaynak listeler bölümler arasında paylaşılır; grubu kopyada değiştir
            part.channels = [copy.deepcopy(ch) for ch in part.channels]
            if sec.get("group"):
                for ch in part:
                    if not sec.get("keep_group_prefix"):
                        ch.attrs["group-title"] = sec["group"]
                    else:
                        ch.attrs["group-title"] = f"{sec['group']} | {ch.group.split(';')[0]}"
            log(f"Bölüm '{sec.get('group', '?')}': {len(part)} kanal")
            parts.append(part)
        # Önceki bölümde seçilen kanal sonraki bölümde tekrar edilmez
        pl, seen = merge(), set()
        for part in parts:
            for ch in part:
                if ch.url not in seen:
                    seen.add(ch.url)
                    pl.channels.append(ch)
    else:
        pl = collect(cfg.get("sources", {}).get("playlists", []))
    stats["raw"] = sum(len(x) for x in lists)

    pl = apply_filter(pl, f)
    if f.get("rename_groups"):
        filters.rename_groups(pl, f["rename_groups"])
    pl = filters.dedupe(pl, by="url")
    stats["filtered"] = len(pl)
    log(f"Filtre sonrası: {len(pl)}")

    # 4) Link testi
    c = cfg.get("check", {})
    if c.get("enabled", True) and not skip_check:
        def prog(i, total, ch):
            if i % 25 == 0 or i == total:
                log(f"  test {i}/{total}")
        checker.check_playlist(pl, workers=c.get("workers", 30), timeout=c.get("timeout", 10), progress=prog)
        total = len(pl)
        alive, dead = checker.split_alive(pl, keep_errors=c.get("keep_errors", False))
        ratio = len(alive) / total if total else 1
        if ratio < c.get("min_alive_ratio", 0.15):
            # İnternet yoksa her şey ölü görünür; mevcut listeyi boşaltmamak için dur.
            raise SystemExit(f"Çalışan oranı çok düşük (%{ratio*100:.0f}); bağlantınızı kontrol edin. "
                             "Liste yazılmadı. (config: check.min_alive_ratio)")
        pl = alive
        stats["alive"], stats["dead"] = len(pl), len(dead)
        dead.save(out_dir / "dead.m3u")
        log(f"Çalışan: {len(pl)}  Ölü: {len(dead)}")

    if f.get("dedupe_channels", True):
        pl = filters.dedupe(pl, by="id")

    # 5) Sırala ve yaz
    s = cfg.get("sort", {})
    for ch in pl:  # TiviMate tek grup gösterir: "Eğitim;Kültür" -> "Eğitim"
        if ";" in ch.group:
            ch.attrs["group-title"] = ch.group.split(";")[0]
    pl = filters.sort_playlist(pl, s.get("keys"), s.get("priority_names"))
    epg_out = out_cfg.get("epg_file", "guide.xml.gz")
    # Oynatıcıya tek ve kısa bir EPG adresi verilir (kaynak listelerdeki uzun x-tvg-url listesi atılır)
    epg_header = out_cfg.get("epg_public_url") or ",".join(cfg.get("epg", {}).get("sources", []))
    pl.header_attrs = {"x-tvg-url": epg_header} if epg_header else {}
    playlist_path = pl.save(out_dir / out_cfg.get("playlist_file", "playlist.m3u"))
    stats["final"] = len(pl)
    log(f"Yazıldı: {playlist_path} ({len(pl)} kanal)")

    # 6) EPG
    ep = cfg.get("epg", {})
    if ep.get("enabled", True) and not skip_epg:
        srcs = list(ep.get("sources", []))
        if ep.get("use_playlist_headers", False):
            for ls in lists:
                srcs += [u for u in ls.epg_urls if u not in srcs]
        if srcs:
            root = build_epg(srcs, pl, days=ep.get("days", 3),
                             match_names=ep.get("match_names", True), log=log)
            save_epg(root, out_dir / epg_out)
            pl.save(playlist_path)  # ada göre eşlenen tvg-id'ler listeye yazılsın
            have, total, _ = coverage(pl, root)
            stats["epg_coverage"] = f"{have}/{total}"
            log(f"EPG: {out_dir / epg_out}  kapsama {have}/{total}")

    stats["finished"] = datetime.now().isoformat(timespec="seconds")
    (out_dir / "report.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats
