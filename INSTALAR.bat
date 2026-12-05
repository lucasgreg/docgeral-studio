@echo off
chcp 65001 >nul
title Doc Geral Studio - instalacao
cd /d "%~dp0"
echo.
echo  DOC GERAL STUDIO - instalacao
echo  Instala neste computador tudo o que o estudio precisa e ainda nao existe aqui.
echo  Na primeira vez pode levar de 10 a 30 minutos. Nas proximas, so confere.
echo  Se o Windows perguntar se permite alteracoes, clique em SIM.
echo.
call :acha_python
if not defined PY call :instala_python
if not defined PY (
  echo.
  echo  Nao consegui instalar o Python sozinho.
  echo  Instale o Python 3.12 em https://www.python.org/downloads/ e MARQUE a opcao "Add python.exe to PATH".
  echo  Depois rode este INSTALAR.bat de novo.
  echo.
  pause
  exit /b 1
)
echo  Python: %PY%
"%PY%" estudio\instalar.py --completo
echo.
pause
exit /b 0

:instala_python
echo  [Python] nao encontrado: instalando o Python 3.12 (so para este usuario, sem pedir senha)...
where winget >nul 2>nul
if not errorlevel 1 (
  winget install --id Python.Python.3.12 -e --scope user --silent --accept-source-agreements --accept-package-agreements --disable-interactivity
  call :acha_python
)
if defined PY exit /b 0
echo  [Python] baixando o instalador do python.org...
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = 'Tls12'; $f = Join-Path $env:TEMP 'python-3.12.10-amd64.exe'; Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $f; Start-Process -FilePath $f -ArgumentList '/quiet','InstallAllUsers=0','PrependPath=1','Include_launcher=1','Include_test=0' -Wait"
call :acha_python
exit /b 0

:acha_python
rem a real Python 3.10+ (the Microsoft Store shortcut named python prints nothing here and does not count)
set "PY="
for %%C in ("python" "py -3") do if not defined PY for /f "usebackq delims=" %%P in (`%%~C -c "import sys; print(sys.executable if sys.version_info >= (3, 10) else '')" 2^>nul`) do if exist "%%P" set "PY=%%P"
rem ("call" in front: a command that starts with a quoted path loses its quotes inside for /f, and a user name with a space breaks)
if not defined PY for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%~D\python.exe" for /f "usebackq delims=" %%P in (`call "%%~D\python.exe" -c "import sys; print(sys.executable if sys.version_info >= (3, 10) else '')" 2^>nul`) do if exist "%%P" set "PY=%%P"
exit /b 0
