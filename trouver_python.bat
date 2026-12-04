@echo off
rem ============================================================================
rem  Choisit un interpreteur Python FONCTIONNEL (3.11 ou plus recent).
rem  Usage : call "%~dp0trouver_python.bat"   puis   %PY% catalogue.py ...
rem  Resultat : variable PY (ex. "py -3.14" ou "C:\...\python.exe") ;
rem             errorlevel 1 si aucun interpreteur utilisable n'est trouve.
rem
rem  Chaque candidat est TESTE : il doit s'executer et repondre avec une version
rem  suffisante. Un lanceur qui pointe vers une installation supprimee (ex. un
rem  ancien Python 3.15 encore enregistre) est donc ignore, au lieu d'etre utilise.
rem  Les versions sont demandees explicitement (py -3.14 ...) : le lanceur ne
rem  choisit plus la version la plus haute enregistree. Aucun chemin n'est code en dur.
rem ============================================================================
set "PY="
set "PY_MIN=3, 11"

rem 1) Choix explicite de l'utilisateur (facultatif) : set CATALOGUE_PYTHON=C:\...\python.exe
if defined CATALOGUE_PYTHON call :essai_exe "%CATALOGUE_PYTHON%"
if defined PY goto :trouve

rem 2) Lanceur py, versions explicites (les plus recentes d'abord)
call :essai_py 3.14
if defined PY goto :trouve
call :essai_py 3.13
if defined PY goto :trouve
call :essai_py 3.12
if defined PY goto :trouve
call :essai_py 3.11
if defined PY goto :trouve

rem 3) Commandes du PATH
call :essai_exe python
if defined PY goto :trouve
call :essai_exe python3
if defined PY goto :trouve

rem 4) Dernier recours : n'importe quel Python 3 enregistre
call :essai_py 3
if defined PY goto :trouve

echo.
echo Python 3.11 ou plus recent est introuvable ou inutilisable sur cet ordinateur.
echo Installez Python depuis https://www.python.org (lanceur "py" recommande),
echo puis relancez. Pour forcer un interpreteur precis :
echo     set CATALOGUE_PYTHON=C:\chemin\vers\python.exe
exit /b 1

:trouve
echo Python utilise : %PY%
exit /b 0

rem ---------------------------------------------------------------- sous-routines
:essai_py
rem %1 = version demandee au lanceur py (ex. 3.14)
py -%~1 -c "import sys; sys.exit(0 if sys.version_info >= (%PY_MIN%) else 1)" >nul 2>nul
if errorlevel 1 exit /b 0
set "PY=py -%~1"
exit /b 0

:essai_exe
rem %1 = executable (nom dans le PATH ou chemin complet)
"%~1" -c "import sys; sys.exit(0 if sys.version_info >= (%PY_MIN%) else 1)" >nul 2>nul
if errorlevel 1 exit /b 0
set "PY="%~1""
exit /b 0
