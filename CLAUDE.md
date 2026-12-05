# CLAUDE.md — iptvtool geliştirme notları

Bu dosya, projede ileride değişiklik yapacak Claude Code / Claude oturumları içindir.

## Kurallar
- Yalnızca Python standart kütüphanesi (3.11+, `tomllib` gerekiyor). Yeni bağımlılık eklemeden önce kullanıcıya sor.
- Kullanıcıya yönelik metinler (CLI çıktısı, README, yorumlar) Türkçe.
- Yalnızca ücretsiz/yasal kaynaklar. Ücretli kanal listeleri, şifre kırma, DRM atlatma eklenmez.
- Her değişiklikten sonra: `python -m pytest -q tests` ve `python -m iptvtool build --no-check --no-epg`.

## Mimari
- `m3u.Channel`: `name, url, duration, attrs (tvg-id, tvg-logo, group-title…), extra (#EXTVLCOPT…), status, latency_ms`.
  - `tvg_id` iptv-org biçiminde `Kanal.tr@HD`; `base_id` → `Kanal.tr` (veri tabanı anahtarı).
  - `quality` ve `clean_name` addaki `(1080p)` / `[Not 24/7]` eklerinden türetilir.
- `Playlist.header_attrs["x-tvg-url"]` EPG adreslerini virgülle tutar.
- Yeni komut eklemek: `cli.py` içinde `cmd_<ad>` + `main()` içinde alt-ayrıştırıcı.
- Yeni config alanı: `pipeline.run` içinde okunur, `config.toml`'a yorumlu örnek eklenir.
- `sources/` klasörü git klonlarıdır (`python -m iptvtool update`), elle düzenlenmez ve repoya eklenmez.

## Fikir listesi (henüz yok)
- Stremio eklentisi / basit HTTP sunucusu (listeyi yerel ağda yayınlama)
- Kanal başına alternatif yayın adresleri (yedek URL)
- Web arayüzü (kanal seçme/sıralama)
- ffprobe ile çözünürlük/codec doğrulama
