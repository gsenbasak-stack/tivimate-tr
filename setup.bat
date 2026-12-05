@echo off
chcp 65001 >nul
where git >nul 2>nul || (echo Git bulunamadi: https://git-scm.com/download/win & exit /b 1)
where python >nul 2>nul || (echo Python bulunamadi: https://www.python.org/downloads/ & exit /b 1)
python -m pip install --quiet pytest
python -m iptvtool update
python -m pytest -q tests
python -m iptvtool build
echo.
echo Hazir: output\playlist.m3u ve output\guide.xml.gz
pause
