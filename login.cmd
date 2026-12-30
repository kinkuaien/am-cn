@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Please run install.cmd first.
  goto fail
)
echo Please sign in only on Apple's website in the dedicated browser window.
".venv\Scripts\python.exe" -X utf8 -B webplayer.py login
if errorlevel 1 goto fail
echo Login verified. Open a new Codex session.
popd
exit /b 0
:fail
echo Login could not be verified. See README.md.
pause
popd
exit /b 1
