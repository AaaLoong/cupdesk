@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  where uv >nul 2>&1
  if not errorlevel 1 (
    uv venv --python 3.12 .venv || goto :error
    uv pip install --python .venv\Scripts\python.exe -r requirements.txt || goto :error
  ) else (
    py -3.12 -m venv .venv || goto :error
    .venv\Scripts\python.exe -m pip install -r requirements.txt || goto :error
  )
)
.venv\Scripts\python.exe -m cupdesk serve --open
if errorlevel 1 goto :error
exit /b 0
:error
echo Cupdesk could not start. Check Python 3.12 and requirements.txt.
pause
exit /b 1
