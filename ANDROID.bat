@echo off
rem Demon's Souls on Android -- one-click setup for Windows. Double-click it after SETUP.bat has finished:
rem it gets the Android tools that are missing (it asks first), builds the app from your own game and, with
rem a phone or handheld connected by USB (USB debugging on), installs it and copies your game files over.
rem Safe to run again: finished steps are skipped. The work is done by android\setup.sh, which needs bash:
rem Git for Windows' (https://git-scm.com/download/win), not WSL's.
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

:need_bash
echo Git for Windows is needed (its bash runs the Android scripts) and was not found.
echo Get it from https://git-scm.com/download/win (the default choices are fine), then run this again.
where winget >nul 2>nul || goto :need_bash_end
set "ANS="
set /p "ANS=Install it now with winget? [Y/n] "
if /i "%ANS%"=="n" goto :need_bash_end
winget install -e --id Git.Git --accept-package-agreements --accept-source-agreements
echo.
echo When it is installed, close this window and run ANDROID.bat again.
:need_bash_end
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
