@echo off
setlocal
pushd "%~dp0" || exit /b 1
".venv\Scripts\python.exe" -B -X utf8 -m app.checked %*
set "result=%errorlevel%"
popd
exit /b %result%
