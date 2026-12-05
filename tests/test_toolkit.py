import gzip
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from iptvtool import checker, filters, parse, xtream
from iptvtool.epg import build_epg, coverage, load_xmltv, save_epg

SAMPLE = '''#EXTM3U x-tvg-url="http://epg.example/a.xml"
#EXTINF:-1 tvg-id="TRT1.tr@HD" tvg-logo="x.png" group-title="General",TRT 1 (1080p)
#EXTVLCOPT:http-user-agent=TestUA
#EXTVLCOPT:http-referrer=http://ref.example/
http://a.example/trt1.m3u8
#EXTINF:-1 tvg-id="TRT1.tr@SD" group-title="General",TRT 1 (720p)
http://a.example/trt1_sd.m3u8
#EXTINF:-1 tvg-id="AHaber.tr" group-title="News",A Haber (720p) [Not 24/7]
http://a.example/ahaber.m3u8
#EXTINF:-1 group-title="Shop;Undefined",Alışveriş, TV
http://a.example/shop.m3u8
http://a.example/ciplak.m3u8
'''


def test_parse_and_roundtrip():
    pl = parse(SAMPLE)
    assert len(pl) == 5
    c = pl.channels[0]
    assert c.base_id == "TRT1.tr" and c.quality == 1080 and c.clean_name == "TRT 1"
    assert c.http_headers() == {"User-Agent": "TestUA", "Referer": "http://ref.example/"}
    assert pl.channels[3].name == "Alışveriş, TV"  # addaki virgül korunur
    assert pl.epg_urls == ["http://epg.example/a.xml"]
    again = parse(pl.to_m3u())
    assert [x.url for x in again] == [x.url for x in pl]


def test_filter_dedupe_sort():
    pl = parse(SAMPLE)
    assert len(filters.filter_playlist(pl, include_groups=["news"])) == 1
    assert len(filters.filter_playlist(pl, exclude_groups=["shop"])) == 4
    assert len(filters.filter_playlist(pl, drop_not_247=True)) == 4
    assert len(filters.filter_playlist(pl, min_quality=1080)) == 3  # kalitesi bilinmeyenler kalır
    d = filters.dedupe(pl, by="id")
    trt = [c for c in d if c.base_id == "TRT1.tr"]
    assert len(trt) == 1 and trt[0].quality == 1080
    s = filters.sort_playlist(pl, ["name"], priority_names=["A Haber"])
    assert s.channels[0].base_id == "AHaber.tr"


def test_xtream():
    c = xtream.m3u_url_to_creds("http://h.example:8080/get.php?username=u&password=p&type=m3u_plus")
    assert (c.server, c.username, c.password) == ("http://h.example:8080", "u", "p")
    c2 = xtream.m3u_url_to_creds("http://h.example:8080/live/u/p/123.ts")
    assert c2.username == "u"
    assert "get.php?username=u&password=p" in c.m3u_url()


class _H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/ok.m3u8":
            body, code = b"#EXTM3U\n#EXT-X-VERSION:3\n", 200
        elif self.path == "/html.m3u8":
            body, code = b"<html>blocked</html>", 200
        else:
            body, code = b"no", 404
        self.send_response(code)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    srv = HTTPServer(("127.0.0.1", 0), _H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_checker(server, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    pl = parse(f"""#EXTM3U
#EXTINF:-1,Ok
{server}/ok.m3u8
#EXTINF:-1,Html
{server}/html.m3u8
#EXTINF:-1,Yok
{server}/yok.m3u8
#EXTINF:-1,Rtmp
rtmp://x/y
""")
    checker.check_playlist(pl, workers=4, timeout=5)
    st = {c.name: c.status for c in pl}
    assert st == {"Ok": "ok", "Html": "dead:not-hls", "Yok": "dead:404", "Rtmp": "skipped"}
    alive, dead = checker.split_alive(pl)
    assert len(alive) == 2 and len(dead) == 2


def test_epg(tmp_path):
    t = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y%m%d%H%M%S +0000")
    old = "20200101000000 +0000"
    xml = f'''<?xml version="1.0"?><tv>
<channel id="TRT1.tr"><display-name>TRT 1</display-name></channel>
<channel id="ahaber.epg"><display-name>A Haber HD</display-name></channel>
<channel id="Other.us"><display-name>Other</display-name></channel>
<programme channel="TRT1.tr" start="{t}" stop="{t}"><title>Haber</title></programme>
<programme channel="TRT1.tr" start="{old}" stop="{old}"><title>Eski</title></programme>
<programme channel="ahaber.epg" start="{t}" stop="{t}"><title>Gündem</title></programme>
<programme channel="Other.us" start="{t}" stop="{t}"><title>X</title></programme>
</tv>'''
    src = tmp_path / "g.xml.gz"
    src.write_bytes(gzip.compress(xml.encode()))
    pl = parse(SAMPLE)
    root = build_epg([str(src)], pl, days=2, log=lambda *_: None)
    ids = {c.get("id") for c in root.findall("channel")}
    assert ids == {"TRT1.tr", "ahaber.epg"}           # A Haber ada göre eşlendi
    assert len(root.findall("programme")) == 2         # eski ve ilgisiz program atıldı
    assert pl.channels[2].tvg_id == "ahaber.epg"
    out = save_epg(root, tmp_path / "o.xml.gz")
    assert len(load_xmltv(str(out)).findall("channel")) == 2
    have, total, _ = coverage(pl, root)
    assert (have, total) == (3, 5)
