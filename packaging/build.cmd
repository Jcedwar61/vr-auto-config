@echo off
rem Builds VR Auto-Config: tests, then the .exe (PyInstaller), then the installer (Inno Setup).
setlocal
cd /d "%~dp0.."
rem Python 3.12 through the py launcher if there is one, else any python 3.11+ on PATH.
set "PY="
py -3.12 -c "" >nul 2>nul && set "PY=py -3.12"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=python"
if not defined PY (echo Python 3.11 or newer is needed: winget install Python.Python.3.12 & exit /b 1)
if not exist .venv %PY% -m venv .venv || exit /b 1
call .venv\Scripts\activate.bat
python -m pip install -q -r requirements.txt || exit /b 1
set PYTHONPATH=%CD%\app
python -m pytest -q app\tests || exit /b 1
rem The version lives only in app\vrautoconfig\__init__.py.
for /f "delims=" %%v in ('python -c "import vrautoconfig; print(vrautoconfig.__version__)"') do set "VER=%%v"
if not defined VER (echo Couldn't read the version from app\vrautoconfig\__init__.py & exit /b 1)
pyinstaller --noconfirm --clean --windowed --noupx --name VRAutoConfig --icon packaging\app.ico --paths app --add-data "app\vrautoconfig\resources;vrautoconfig\resources" --add-data "app\vrautoconfig\catalog;vrautoconfig\catalog" --distpath dist --workpath build app\vrautoconfig\__main__.py || exit /b 1
set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (echo Inno Setup 6 is needed: winget install JRSoftware.InnoSetup & exit /b 1)
"%ISCC%" /Qp /DAppVersion=%VER% packaging\installer.iss || exit /b 1
echo.
echo Installer ready: %CD%\dist\VRAutoConfig-Setup-%VER%.exe
