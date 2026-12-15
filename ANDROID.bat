@echo off
rem Demon's Souls on Android -- one-click setup for Windows. Double-click it after SETUP.bat has finished:
rem it gets the Android tools that are missing (it asks first), builds the app from your own game and, with
rem a phone or handheld connected by USB (USB debugging on), installs it and copies your game files over.
rem Safe to run again: finished steps are skipped. The work is done by android\setup.sh, which needs bash:
rem Git for Windows' (not WSL's). Installed Git for Windows is used when there is one, else Git for Windows'
rem portable build (PortableGit, pinned SHA-256) is downloaded into deps\portablegit: nothing is installed, and
rem the Android tools all go into deps\android (NOTES fix 242).
setlocal EnableExtensions
cd /d "%~dp0"
title Demon's Souls - Android setup
set "DS_P=%CD%"
if not "%DS_P:[=%"=="%DS_P%" goto :bad_path
if not "%DS_P:]=%"=="%DS_P%" goto :bad_path
if not "%DS_P:&=%"=="%DS_P%" goto :bad_path
if not exist "port\.lifted" goto :need_setup

set "BASH="
if exist "%ProgramFiles%\Git\bin\bash.exe" set "BASH=%ProgramFiles%\Git\bin\bash.exe"
if not defined BASH if exist "%ProgramFiles(x86)%\Git\bin\bash.exe" set "BASH=%ProgramFiles(x86)%\Git\bin\bash.exe"
if not defined BASH if exist "%LocalAppData%\Programs\Git\bin\bash.exe" set "BASH=%LocalAppData%\Programs\Git\bin\bash.exe"
if not defined BASH for /f "delims=" %%G in ('where git 2^>nul') do if not defined BASH if exist "%%~dpG..\bin\bash.exe" set "BASH=%%~dpG..\bin\bash.exe"
if not defined BASH if not exist "deps\portablegit\bin\bash.exe" call :get_bash
if not defined BASH if exist "deps\portablegit\bin\bash.exe" set "BASH=%CD%\deps\portablegit\bin\bash.exe"
if not defined BASH goto :need_bash

"%BASH%" --login -c "cd \"$(cygpath -u \"$DS_P\")\" && android/setup.sh %*"
if errorlevel 1 goto :failed
echo.
pause
exit /b 0

:need_setup
echo This folder has not been through SETUP.bat yet. Run SETUP.bat with your disc image first,
echo then this again.
pause
exit /b 1

:get_bash
echo Git for Windows' bash runs the Android scripts and is not installed: downloading its portable build
echo (PortableGit 2.56.0.4, 60 MB) into deps\portablegit. Nothing is installed.
if not exist "deps" mkdir "deps"
set "DS_FETCH=%CD%\setup\fetch.ps1"
set "DS_DEST=%CD%\deps\portablegit"
pushd "%SystemRoot%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create([IO.File]::ReadAllText($env:DS_FETCH))) -Url 'https://github.com/git-for-windows/git/releases/download/v2.56.0.windows.4/PortableGit-2.56.0.4-64-bit.7z.exe' -Sha256 b1f3e52216e2ed6882d1bebfd4d3fdf319bec40d2edbbf9fd26ec4fd3fce7ed1 -Dest $env:DS_DEST -Name 'PortableGit 2.56.0.4' -Sfx; exit $LASTEXITCODE"
popd
exit /b 0

:need_bash
echo The portable Git for Windows (its bash runs the Android scripts) could not be downloaded into
echo deps\portablegit. Check the internet connection and run this again. Nothing is installed on this PC.
pause
exit /b 1

:failed
echo.
echo Android setup stopped. Fix the problem above and run ANDROID.bat again - finished steps are skipped.
pause
exit /b 1

:bad_path
echo This folder's path has a [ ] or ^& in it, which the build tools cannot handle:
echo   "%CD%"
echo Move or rename the folder (for example C:\Games\DemonsSouls) and run this again.
pause
exit /b 1
