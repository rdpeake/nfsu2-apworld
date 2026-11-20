@echo off
rem Build dist\nfsu2-offline.exe exactly as .github/workflows/offline-exe.yml does:
rem a venv under build\, PyInstaller into it, then tools\build_offline.py --exe.
rem Needs Python 3.10 or later on PATH (the "py" launcher or "python").
rem UNTESTED: written without a Windows machine to run it on.
setlocal
cd /d "%~dp0.."
set PY=py -3
%PY% --version >nul 2>&1 || set PY=python
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || (echo Python 3.10 or later is needed. & exit /b 1)
if not exist build mkdir build
if not exist build\exe-venv\Scripts\python.exe %PY% -m venv build\exe-venv || exit /b 1
build\exe-venv\Scripts\python.exe -m pip install --upgrade pip pyinstaller || exit /b 1
build\exe-venv\Scripts\python.exe tools\build_offline.py --exe || exit /b 1
rem windowed: "start /wait" waits for it and passes its exit code back
start /wait "" dist\nfsu2-offline.exe --help || exit /b 1
echo.
echo Built dist\nfsu2-offline.exe and dist\README-OFFLINE.txt
