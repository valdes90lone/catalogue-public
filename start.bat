@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Catalogue public
echo === Catalogue public ===
call "%~dp0trouver_python.bat"
if errorlevel 1 (
  pause
  exit /b 1
)

rem Le site (dist\) est RECONSTRUIT a chaque lancement, pour qu'il corresponde toujours aux sources
rem (src\). Sinon un ancien dist\ reste servi et les pages ajoutees (ex. /admin) n'existent pas.
where npm >nul 2>nul
if errorlevel 1 goto :sans_node

if not exist node_modules (
  echo Installation des dependances du site ^(une seule fois^)...
  call npm install
  if errorlevel 1 (
    echo Echec de npm install.
    pause
    exit /b 1
  )
)

echo Construction du site a partir des sources...
call npm run build
if errorlevel 1 goto :echec_build
goto :lancer

:sans_node
if exist "dist\index.html" (
  echo Node.js est introuvable : le site deja construit est utilise tel quel.
  echo Il peut ne pas correspondre aux dernieres modifications ; installez Node.js LTS pour le reconstruire.
  goto :lancer
)
echo Node.js est introuvable. Installez la version LTS depuis https://nodejs.org puis relancez.
pause
exit /b 1

:echec_build
if exist "dist\index.html" (
  echo Avertissement : la construction du site a echoue. L'ancienne version est utilisee.
  goto :lancer
)
echo Echec de la construction du site.
pause
exit /b 1

:lancer
%PY% catalogue.py demarrer
pause
