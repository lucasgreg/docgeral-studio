@echo off
chcp 65001 >nul
title Doc Geral Studio
cd /d "%~dp0"
call :acha_python
if not defined PY (
  echo  O Python nao foi encontrado. Rode primeiro o INSTALAR.bat.
  pause
  exit /b 1
)
rem a new version that needs a library this computer does not have yet installs it here, once, by itself
rem (find_spec only looks for it: importing scipy/playwright took minutes on a busy PC)
"%PY%" -c "import importlib.util as u, sys; sys.exit(any(u.find_spec(m) is None for m in ('PIL', 'numpy', 'scipy', 'playwright', 'yt_dlp', 'num2words', 'websocket')))" >nul 2>nul
if errorlevel 1 (
  echo.
  echo  Esta versao do estudio usa pecas novas. Instalando o que falta, so desta vez...
  echo.
  "%PY%" estudio\instalar.py --rapido
  echo.
)
echo.
echo  Doc Geral Studio abrindo no navegador...
echo  Deixe esta janela aberta enquanto usa o estudio. Para fechar o estudio, feche esta janela.
echo.
"%PY%" estudio\studio.py
rem 3 = the studio was already open: its screen was brought up, nothing to read here
if errorlevel 3 exit /b 0
pause
exit /b 0

:acha_python
rem a real Python 3.10+ (the Microsoft Store shortcut named python prints nothing here and does not count)
set "PY="
for %%C in ("python" "py -3") do if not defined PY for /f "usebackq delims=" %%P in (`%%~C -c "import sys; print(sys.executable if sys.version_info >= (3, 10) else '')" 2^>nul`) do if exist "%%P" set "PY=%%P"
rem ("call" in front: a command that starts with a quoted path loses its quotes inside for /f, and a user name with a space breaks)
if not defined PY for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%~D\python.exe" for /f "usebackq delims=" %%P in (`call "%%~D\python.exe" -c "import sys; print(sys.executable if sys.version_info >= (3, 10) else '')" 2^>nul`) do if exist "%%P" set "PY=%%P"
exit /b 0
