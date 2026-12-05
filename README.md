# iptvtool — Ücretsiz IPTV Liste Araç Seti

GitHub'daki açık kaynak projeleri (iptv-org, Free-TV) temel alan, **yalnızca ücretsiz ve yasal yayınlar** için
M3U listesi toplama, temizleme, test etme, EPG üretme ve Xtream dönüştürme aracı.
Sadece Python 3.11+ standart kütüphanesi kullanır, ek paket kurmaya gerek yoktur (testler için `pytest`).

## Kurulum

```bash
# Windows: setup.bat   |   Linux/macOS: ./setup.sh
python -m iptvtool update        # GitHub depolarını sources/ klasörüne klonlar/günceller
python -m iptvtool build         # config.toml'a göre output/playlist.m3u + output/guide.xml.gz
```

`sources/` klasörüne çekilen depolar:

| Depo | Ne için kullanılıyor |
|---|---|
| `iptv-org/iptv` | Ülke listeleri (`streams/tr.m3u`, `tr_pluto.m3u` …) |
| `iptv-org/database` | Logo, kategori, ülke; NSFW ve DMCA kara listesi |
| `Free-TV/IPTV` | Kalite odaklı ücretsiz liste (`playlist.m3u8`) |
| `iptv-org/awesome-iptv` | Oynatıcı/araç rehberi (başvuru amaçlı) |

## Komutlar

| Komut | Örnek |
|---|---|
| Liste al | `python -m iptvtool fetch iptv-org:country:tr -o output/tr.m3u` |
| Özet | `python -m iptvtool info output/tr.m3u` |
| Ölü link testi | `python -m iptvtool check output/tr.m3u -o output/calisan.m3u -v` |
| Filtre | `python -m iptvtool filter output/tr.m3u --group Haber,Spor --min-quality 720 --sort group,name` |
| Birleştir | `python -m iptvtool merge iptv-org:country:tr freetv:Turkey --by-channel -o output/birlesik.m3u` |
| Zenginleştir | `python -m iptvtool enrich output/tr.m3u -o output/tr_logolu.m3u` |
| EPG | `python -m iptvtool epg --playlist output/playlist.m3u --source https://epgshare01.online/epgshare01/epg_ripper_TR1.xml.gz` |
| Xtream → M3U adresi | `python -m iptvtool xtream to-url --server http://sunucu:8080 --username U --password P` |
| M3U adresi → Xtream | `python -m iptvtool xtream from-url --url "http://sunucu:8080/get.php?username=U&password=P"` |
| Xtream kanallarını indir | `python -m iptvtool xtream download --server … --username … --password …` |
| Tam süreç | `python -m iptvtool build [--no-check] [--no-epg]` |

Kaynak kısaltmaları: `iptv-org:country:tr`, `iptv-org:category:news`, `iptv-org:language:tur`,
`iptv-org:all`, `freetv`, `freetv:Turkey`, yerel dosya yolu veya http(s) adresi.

## Süreç (build)

```
kaynaklar → birleştir → veri tabanıyla zenginleştir (logo/kategori, NSFW+DMCA ayıkla)
→ filtre → URL tekilleştir → link testi (ölüler output/dead.m3u) → kanal tekilleştir (en iyi kalite)
→ sırala → output/playlist.m3u → EPG indir, ada göre eşle, kırp → output/guide.xml.gz → output/report.json
```

## TiviMate / Kodi'ye ekleme

- **Yerel:** `output/playlist.m3u` ve `output/guide.xml.gz` dosyalarını cihaza kopyalayın.
- **Otomatik güncellenen link:** Projeyi kendi GitHub deponuza yükleyin. `.github/workflows/build.yml`
  her gün listeyi yeniden üretir. TiviMate'e şu adresleri girin:
  - Liste: `https://raw.githubusercontent.com/KULLANICI/REPO/main/output/playlist.m3u`
  - EPG: `https://raw.githubusercontent.com/KULLANICI/REPO/main/output/guide.xml.gz`
  (EPG adresini `config.toml` → `output.epg_public_url` alanına da yazın.)
- Plex/Jellyfin için: listeyi Threadfin/xTeVe'ye M3U + XMLTV olarak verin.

## Proje yapısı

```
iptvtool/
  m3u.py        M3U ayrıştırma/yazma, Channel & Playlist
  checker.py    paralel ölü link testi (HLS içeriğini de doğrular)
  filters.py    filtre, tekilleştirme, sıralama, grup yeniden adlandırma
  database.py   iptv-org/database ile logo/kategori, Türkçe grup adları
  epg.py        XMLTV indir/birleştir/kırp, ada göre eşleme, kapsama raporu
  xtream.py     Xtream Codes ⇄ M3U
  sources.py    hazır kaynaklar ve depo güncelleme
  pipeline.py   config.toml'a göre uçtan uca süreç
  cli.py        komut satırı
tests/          pytest testleri
```

## Notlar

- Bu araç ücretli/şifreli yayınları açmaz; kaynak listeler yalnızca kanalların kendi sunduğu ücretsiz yayınlardır.
  Xtream komutlarını yalnızca abonesi olduğunuz servislerle kullanın.
- Bazı yayınlar yurt dışından erişime kapalıdır (`[Geo-blocked]`); test sonucu bulunduğunuz ağa göre değişir.
- `[Not 24/7]` işaretli kanallar her zaman yayında olmayabilir.
