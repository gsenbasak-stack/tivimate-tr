#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
command -v git >/dev/null || { echo "git gerekli"; exit 1; }
python3 -m pip install --quiet pytest 2>/dev/null || python3 -m pip install --quiet --break-system-packages pytest
python3 -m iptvtool update
python3 -m pytest -q tests
python3 -m iptvtool build
echo "Hazır: output/playlist.m3u ve output/guide.xml.gz"
