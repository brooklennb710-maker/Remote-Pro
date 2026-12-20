@echo off
setlocal
cd /d "%~dp0"
set "ENV=%LOCALAPPDATA%\RemotePro\env"
if not exist "%ENV%\Scripts\pythonw.exe" (
  python -m venv "%ENV%" || goto failed
)
if not exist "%ENV%\remote-pro-v1.ready" (
  "%ENV%\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto failed
  "%ENV%\Scripts\python.exe" -c "import remote, bluetooth_hid" || goto failed
  echo ready>"%ENV%\remote-pro-v1.ready"
)
start "" "%ENV%\Scripts\pythonw.exe" "%~dp0remote.py"
exit /b 0
:failed
echo Remote Pro setup failed. Check your internet connection and Python 3.14 installation.
pause
exit /b 1

