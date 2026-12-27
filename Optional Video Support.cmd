@echo off
setlocal
pushd "%~dp0"
echo Optional video rendering support for Keepsake
echo This downloads the pinned imageio-ffmpeg Windows package from PyPI.
echo No personal files are read. This step uses an internet connection.
echo Close this window to cancel or press a key to continue.
pause
"runtime\python.exe" -B "package_app.py" video
pause
popd
