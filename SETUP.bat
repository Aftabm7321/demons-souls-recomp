@echo off
rem Demon's Souls (BLUS-30443) PC port -- one-click setup.
rem Drag your disc image (.iso, Redump .zip, or dumped disc folder) onto this file, or double-click
rem it and it will ask. It extracts the game, recompiles it and builds DemonsSoulsRecomp.exe.
rem Safe to run again: finished steps are skipped.
setlocal EnableExtensions
rem Python tools read and write UTF-8 whatever the Windows code page (on a Japanese cp932 PC the lift failed)
set "PYTHONUTF8=1"
rem In a network folder (\\server\share\..., GitHub #45) cmd cannot cd: pushd gives the share a drive
rem letter while this window is open, and this file runs again from there.
if not "%~d0"=="\\" goto :ds_local
pushd "%~dp0" || goto :ds_unc_failed
call "%CD%\%~nx0" %*
set "DS_RC=%errorlevel%"
popd
exit /b %DS_RC%
:ds_local
cd /d "%~dp0"
set "KIT=%CD%"
rem CMake treats [ ] in a path as a wildcard (its globs then find nothing) and cmd breaks on & in one:
rem stop here with a clear message instead of failing later.
set "DS_P=%CD%"
if not "%DS_P:[=%"=="%DS_P%" goto :bad_path
if not "%DS_P:]=%"=="%DS_P%" goto :bad_path
if not "%DS_P:&=%"=="%DS_P%" goto :bad_path
title Demon's Souls PC port - setup

rem Nothing is installed on this PC (NOTES fixes 82, 242): Python is always the portable one in deps\python
rem (python.org's own build; .venv is made from it, so uninstalling or upgrading another Python never breaks
rem .venv, fix 98), Git the installed one, else a portable MinGit in deps\mingit. pip keeps no cache.
rem DS_TEST_NO_GIT=1 (tests) acts as if no Git were installed.
set "PIP_NO_CACHE_DIR=1"
if not exist "deps" mkdir "deps"
set "PY="
if not exist "deps\python\tools\python.exe" call "%KIT%\setup\get_python.bat"
if exist "deps\python\tools\python.exe" set "PY=deps\python\tools\python.exe"
if not defined PY goto :need_python
if defined DS_TEST_NO_GIT goto :portable_git
where git >nul 2>nul && goto :have_git
:portable_git
if not exist "deps\mingit\cmd\git.exe" call :get_git
if not exist "deps\mingit\cmd\git.exe" goto :need_git
set "PATH=%CD%\deps\mingit\cmd;%PATH%"
:have_git

rem The Python that made .venv may have been removed or upgraded since ("No Python at ..."): make it again.
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "" >nul 2>nul || (
    echo The Python that made .venv is no longer installed: making it again ...
    rmdir /s /q ".venv"
  )
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating the Python environment in .venv ...
  %PY% -m venv .venv || goto :failed
)
".venv\Scripts\python.exe" -m pip install --no-cache-dir --disable-pip-version-check -q -r setup\requirements.txt || goto :failed
rem setup\run.py install: the same steps the launcher runs (setup\setup.py's), here with the questions in this window.
rem It takes logs\setup.lock, so this and the launcher (or a BUILD.bat) never work in this folder at once.
".venv\Scripts\python.exe" setup\run.py install %*
if errorlevel 1 goto :failed
echo.
pause
exit /b 0

:get_git
echo Git is not installed: downloading a portable one (Git for Windows' MinGit, 40 MB) into deps\mingit.
echo Nothing is installed.
pushd "%SystemRoot%"
set "DS_FETCH=%KIT%\setup\fetch.ps1"
set "DS_DEPS=%KIT%\setup\deps.json"
set "DS_DEST=%KIT%\deps\mingit"
powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create([IO.File]::ReadAllText($env:DS_FETCH))) -Dep mingit -DepsFile $env:DS_DEPS -Dest $env:DS_DEST; exit $LASTEXITCODE"
popd
exit /b 0

:need_python
echo The portable Python (python.org's own build, 15 MB, into deps\python) could not be downloaded.
echo Check the internet connection and run SETUP.bat again. Nothing is installed on this PC.
pause
exit /b 1

:need_git
echo The portable Git (Git for Windows' MinGit, 40 MB, into deps\mingit) could not be downloaded.
echo Check the internet connection and run SETUP.bat again. Nothing is installed on this PC.
pause
exit /b 1

:failed
echo.
echo Setup stopped. Fix the problem above and run SETUP.bat again - finished steps are skipped.
pause
exit /b 1

:bad_path
echo This folder's path has a [ ] or ^& in it, which the build tools cannot handle:
echo   "%CD%"
echo Move or rename the folder (for example C:\Games\DemonsSouls) and run this again.
pause
exit /b 1

:ds_unc_failed
echo This network folder could not be given a drive letter: "%~dp0"
echo Map the share to a drive letter (Explorer: This PC - Map network drive) and start from there,
echo or keep this folder on a local disk and only your disc image on the network.
if not defined DES_LAUNCHER pause
exit /b 1
