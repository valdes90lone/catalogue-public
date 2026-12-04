@echo off
rem Diagnostic en lecture seule : montre quels Python l'ordinateur connait et lesquels fonctionnent.
chcp 65001 >nul
title Diagnostic Python
echo === Lanceur py : installations enregistrees (py -0p) ===
where py >nul 2>nul && py -0p
if errorlevel 1 echo Lanceur py introuvable.
echo.
echo === Commande python du PATH ===
where python 2>nul
echo.
echo === Variables et fichiers de configuration du lanceur py ===
echo PY_PYTHON=%PY_PYTHON%   PY_PYTHON3=%PY_PYTHON3%   CATALOGUE_PYTHON=%CATALOGUE_PYTHON%
if exist "%LOCALAPPDATA%\py.ini" echo Fichier present : %LOCALAPPDATA%\py.ini
if exist "%APPDATA%\py.ini" echo Fichier present : %APPDATA%\py.ini
if exist "%WINDIR%\py.ini" echo Fichier present : %WINDIR%\py.ini
echo.
echo === Test de chaque version (3.15 est teste pour reperer l'ancien chemin) ===
for %%v in (3.15 3.14 3.13 3.12 3.11) do (
  py -%%v -c "import sys; print(sys.executable, sys.version.split()[0])" 2>nul || echo py -%%v : ECHEC, cet interpreteur n'est pas utilisable
)
echo.
echo === Choix retenu par le catalogue ===
call "%~dp0trouver_python.bat"
echo.
pause
