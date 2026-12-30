@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "UV_PROJECT_ENVIRONMENT=%CD%\.venv"
set "AM_PY=%CD%\.venv\Scripts\python.exe"
if not "%~1"=="" if /i not "%~1"=="--check" (
  echo Usage: install.cmd [--check]
  goto fail
)
uv --version
if errorlevel 1 (
  echo Please install uv with: winget install --id astral-sh.uv -e
  echo Open a new terminal and run install.cmd again.
  goto fail
)
uv sync --locked --extra web --python 3.12
if errorlevel 1 goto fail
"%AM_PY%" -X utf8 -B -m unittest discover -s tests
if errorlevel 1 goto fail
"%AM_PY%" -X utf8 -B check_server.py
if errorlevel 1 goto fail
if /i "%~1"=="--check" goto done
set "AM_OPTIONS="
if "%AM_CN_BROWSER%"=="chrome" set "AM_OPTIONS=--env AM_CN_BROWSER=chrome"
if "%AM_CN_BROWSER%"=="msedge" set "AM_OPTIONS=--env AM_CN_BROWSER=msedge"
call codex mcp add am-cn %AM_OPTIONS% -- "%AM_PY%" -X utf8 -B "%CD%\server.py"
if errorlevel 1 goto fail
call codex mcp get am-cn
if errorlevel 1 goto fail
echo Registration complete. Run login.cmd to connect Apple Music.
:done
popd
exit /b 0
:fail
echo Setup failed. See README.md for troubleshooting.
if "%~1"=="" pause
popd
exit /b 1
