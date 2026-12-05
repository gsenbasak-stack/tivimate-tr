"""Komut satırı arayüzü:  python -m iptvtool <komut> ...

Komutlar:
  update      GitHub kaynak depolarını klonla / güncelle
  fetch       Hazır kaynaktan liste indir   (iptv-org:country:tr, freetv:Turkey ...)
  info        Listeyi özetle (grup, kalite, EPG adresleri)
  check       Ölü linkleri ayıkla
  filter      Grup / ad / ülke / kalite filtresi
  merge       Birden çok listeyi birleştir ve tekilleştir
  enrich      iptv-org veri tabanından logo, kategori ekle; NSFW/DMCA kanalları çıkar
  epg         EPG kaynaklarını birleştirip listeye göre kırp
  xtream      Xtream Codes <-> M3U dönüşümleri
  build       config.toml'a göre tam süreç
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter

from . import checker, filters, sources
from .database import ChannelDB, enrich
from .epg import build_epg, coverage, save_epg
from .m3u import load, merge


def _csv(s: str | None) -> list[str] | None:
    return [x.strip() for x in s.split(",") if x.strip()] if s else None


def cmd_update(a):
    sources.update_repos(_csv(a.only))


def cmd_fetch(a):
    pl = sources.resolve(a.source)
    pl.save(a.output)
    print(f"{len(pl)} kanal -> {a.output}")


def cmd_info(a):
    pl = load(a.input)
    print(f"Toplam kanal: {len(pl)}")
    epg = pl.epg_urls
    print(f"EPG adresleri ({len(epg)}): {', '.join(epg[:3]) or '-'}{' ...' if len(epg) > 3 else ''}")
    groups = Counter(g for c in pl for g in (c.group.split(';') if c.group else ['(grupsuz)']))
    print("\nGruplar:")
    for g, n in groups.most_common(a.top):
        print(f"  {n:5d}  {g}")
    q = Counter(c.quality for c in pl)
    print("\nKalite:", ", ".join(f"{k or '?'}p:{v}" for k, v in sorted(q.items(), reverse=True)))
    print("tvg-id olmayan:", sum(1 for c in pl if not c.tvg_id))


def cmd_check(a):
    pl = load(a.input)
    print(f"{len(pl)} kanal test ediliyor (workers={a.workers}, timeout={a.timeout}s)...")

    def prog(i, total, ch):
        mark = "✓" if ch.status == "ok" else ("-" if ch.status == "skipped" else "✗")
        if a.verbose:
            print(f"[{i}/{total}] {mark} {ch.name}  {ch.status}  {ch.latency_ms or ''}")
        elif i % 50 == 0 or i == total:
            print(f"  {i}/{total}")

    checker.check_playlist(pl, workers=a.workers, timeout=a.timeout, progress=prog)
    alive, dead = checker.split_alive(pl)
    alive.save(a.output)
    if a.dead:
        dead.save(a.dead)
    print(f"Çalışan: {len(alive)}  Ölü: {len(dead)}  -> {a.output}")
    reasons = Counter(c.status for c in dead)
    for r, n in reasons.most_common(8):
        print(f"  {n:5d}  {r}")


def cmd_filter(a):
    pl = load(a.input)
    out = filters.filter_playlist(
        pl, include_groups=_csv(a.group), exclude_groups=_csv(a.exclude_group),
        include_names=_csv(a.name), exclude_names=_csv(a.exclude_name),
        countries=_csv(a.country), min_quality=a.min_quality,
        drop_not_247=a.no_not247, drop_geo_blocked=a.no_geo,
    )
    if a.sort:
        out = filters.sort_playlist(out, _csv(a.sort))
    out.save(a.output)
    print(f"{len(pl)} -> {len(out)} kanal -> {a.output}")


def cmd_merge(a):
    pl = merge(*(sources.resolve(s) for s in a.inputs))
    n = len(pl)
    pl = filters.dedupe(pl, by="url")
    if a.by_channel:
        pl = filters.dedupe(pl, by="id")
    pl.save(a.output)
    print(f"{n} -> {len(pl)} kanal (tekilleştirildi) -> {a.output}")


def cmd_enrich(a):
    db = ChannelDB.load(a.db)
    pl = load(a.input)
    out = enrich(pl, db, translate_groups=not a.english, drop_nsfw=not a.keep_nsfw)
    out.save(a.output)
    print(f"{len(pl)} -> {len(out)} kanal -> {a.output}")


def cmd_epg(a):
    pl = load(a.playlist) if a.playlist else None
    srcs = list(a.source or [])
    if pl and not srcs:
        srcs = pl.epg_urls
    if not srcs:
        sys.exit("EPG kaynağı yok: --source verin veya listede x-tvg-url olsun.")
    root = build_epg(srcs, pl, days=a.days, match_names=not a.no_name_match)
    save_epg(root, a.output)
    if pl and not a.no_name_match:
        pl.save(a.playlist)  # eşlenen tvg-id'leri listeye yaz
    if pl:
        have, total, missing = coverage(pl, root)
        print(f"Kapsama: {have}/{total}")
        if a.verbose:
            for m in missing:
                print("  EPG yok:", m)
    print(f"-> {a.output}")


def cmd_xtream(a):
    from . import xtream
    if a.action == "to-url":
        print(xtream.creds_to_m3u_url(a.server, a.username, a.password, a.format))
    elif a.action == "from-url":
        c = xtream.m3u_url_to_creds(a.url)
        if not c:
            sys.exit("Adres Xtream biçiminde değil.")
        print(f"Sunucu: {c.server}\nKullanıcı: {c.username}\nŞifre: {c.password}\nEPG: {c.epg_url()}")
    elif a.action == "download":
        pl = xtream.fetch_live(xtream.XtreamCreds(a.server, a.username, a.password), output=a.format)
        pl.save(a.output)
        print(f"{len(pl)} kanal -> {a.output}")


def cmd_build(a):
    from .pipeline import run
    stats = run(a.config, skip_check=a.no_check, skip_epg=a.no_epg)
    print("Özet:", stats)


def main(argv=None):
    p = argparse.ArgumentParser(prog="iptvtool", description="Ücretsiz/yasal IPTV listeleri için araç seti")
    sp = p.add_subparsers(dest="cmd", required=True)

    s = sp.add_parser("update", help="Kaynak depoları klonla/güncelle")
    s.add_argument("--only", help="virgüllü: iptv-org_iptv,iptv-org_database,Free-TV_IPTV")
    s.set_defaults(fn=cmd_update)

    s = sp.add_parser("fetch", help="Hazır kaynaktan liste al")
    s.add_argument("source", help="iptv-org:country:tr | iptv-org:category:news | freetv:Turkey | URL")
    s.add_argument("-o", "--output", default="output/fetched.m3u")
    s.set_defaults(fn=cmd_fetch)

    s = sp.add_parser("info", help="Liste özeti")
    s.add_argument("input")
    s.add_argument("--top", type=int, default=25)
    s.set_defaults(fn=cmd_info)

    s = sp.add_parser("check", help="Ölü link tarayıcı")
    s.add_argument("input")
    s.add_argument("-o", "--output", default="output/alive.m3u")
    s.add_argument("--dead", default="output/dead.m3u")
    s.add_argument("-w", "--workers", type=int, default=30)
    s.add_argument("-t", "--timeout", type=int, default=10)
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=cmd_check)

    s = sp.add_parser("filter", help="Filtrele")
    s.add_argument("input")
    s.add_argument("-o", "--output", default="output/filtered.m3u")
    s.add_argument("--group", help="dahil gruplar (virgüllü, içerir eşleşmesi)")
    s.add_argument("--exclude-group")
    s.add_argument("--name", help="ad regex (virgüllü)")
    s.add_argument("--exclude-name")
    s.add_argument("--country", help="tr,de ... (tvg-id soneki / tvg-country)")
    s.add_argument("--min-quality", type=int, default=0, help="ör. 720")
    s.add_argument("--no-not247", action="store_true", help="[Not 24/7] kanalları çıkar")
    s.add_argument("--no-geo", action="store_true", help="[Geo-blocked] kanalları çıkar")
    s.add_argument("--sort", help="group,name,quality")
    s.set_defaults(fn=cmd_filter)

    s = sp.add_parser("merge", help="Birleştir")
    s.add_argument("inputs", nargs="+")
    s.add_argument("-o", "--output", default="output/merged.m3u")
    s.add_argument("--by-channel", action="store_true", help="aynı kanalın en iyi sürümünü tut")
    s.set_defaults(fn=cmd_merge)

    s = sp.add_parser("enrich", help="Logo/kategori ekle")
    s.add_argument("input")
    s.add_argument("-o", "--output", default="output/enriched.m3u")
    s.add_argument("--db", default=str(sources.SOURCES_DIR / "iptv-org_database" / "data"))
    s.add_argument("--english", action="store_true", help="grup adlarını çevirme")
    s.add_argument("--keep-nsfw", action="store_true")
    s.set_defaults(fn=cmd_enrich)

    s = sp.add_parser("epg", help="EPG birleştir/kırp")
    s.add_argument("--playlist", help="tvg-id'lere göre kırpmak için liste")
    s.add_argument("--source", action="append", help="XMLTV adresi/dosyası (birden çok verilebilir)")
    s.add_argument("--days", type=int, default=3)
    s.add_argument("--no-name-match", action="store_true", help="ada göre tvg-id eşlemesi yapma")
    s.add_argument("-o", "--output", default="output/guide.xml.gz")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=cmd_epg)

    s = sp.add_parser("xtream", help="Xtream Codes dönüşümleri")
    s.add_argument("action", choices=["to-url", "from-url", "download"])
    s.add_argument("--server")
    s.add_argument("--username")
    s.add_argument("--password")
    s.add_argument("--url")
    s.add_argument("--format", default="ts", choices=["ts", "m3u8"])
    s.add_argument("-o", "--output", default="output/xtream.m3u")
    s.set_defaults(fn=cmd_xtream)

    s = sp.add_parser("build", help="config.toml ile tam süreç")
    s.add_argument("-c", "--config", default="config.toml")
    s.add_argument("--no-check", action="store_true")
    s.add_argument("--no-epg", action="store_true")
    s.set_defaults(fn=cmd_build)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
