@echo off
setlocal
title Keepsake - Local Memories
pushd "%~dp0"
if not exist "runtime\python.exe" (
  echo Please extract the whole Windows download, then start Keepsake again.
  echo If this is the source code, see README.md for build instructions.
  pause
  exit /b 1
)
"runtime\python.exe" -B "src\desktop.py"
if errorlevel 1 pause
popd
