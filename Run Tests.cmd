@echo off
setlocal
pushd "%~dp0"
"runtime\python.exe" -B "tests\selftest.py" --portable
set "result=%errorlevel%"
popd
if /i not "%~1"=="--ci" pause
exit /b %result%
