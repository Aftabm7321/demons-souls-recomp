@echo off
rem Rebuilds DemonsSoulsRecomp.exe after you change code (incremental; SETUP.bat must have run once).
rem   BUILD.bat [--jobs N] [ninja targets...]
setlocal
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
rem CMake treats [ ] in a path as a wildcard (its globs then find nothing) and cmd breaks on & in one:
rem stop here with a clear message instead of failing later.
set "DS_P=%CD%"
if not "%DS_P:[=%"=="%DS_P%" goto :bad_path
if not "%DS_P:]=%"=="%DS_P%" goto :bad_path
if not "%DS_P:&=%"=="%DS_P%" goto :bad_path
if not exist ".venv\Scripts\python.exe" (
  echo Run SETUP.bat first.
  pause
  exit /b 1
)
rem Nothing is installed on this PC (NOTES fix 242); pip keeps no cache.
set "PIP_NO_CACHE_DIR=1"
rem Git from SETUP.bat's portable copy when it fetched one (updates re-apply patches with git apply). The Git
rem SETUP found installed may have been uninstalled since: then the same portable MinGit, fetched now.
if exist "deps\mingit\cmd\git.exe" set "PATH=%CD%\deps\mingit\cmd;%PATH%"
where git >nul 2>nul || call :get_git
if exist "deps\mingit\cmd\git.exe" set "PATH=%CD%\deps\mingit\cmd;%PATH%"
rem The Python that made .venv may have been removed or upgraded since ("No Python at ..."): then make
rem .venv again with the Python installed now.
".venv\Scripts\python.exe" -c "" >nul 2>nul || call :remake_venv || exit /b 1
rem An Asian / Japanese setup from before update 1.04 was supported: asked once whether to install it (exit code 3:
rem yes; then the setup installs it, decrypts and recompiles, and builds).
".venv\Scripts\python.exe" setup\setup.py --offer-update
if errorlevel 3 goto :update104
rem setup\run.py build: patches re-applied, then setup\build.py's build and cleanup (the launcher runs the same). It
rem takes logs\setup.lock: a setup or build already running in this folder is said, not run twice.
".venv\Scripts\python.exe" setup\run.py build %*
exit /b %errorlevel%

:update104
".venv\Scripts\python.exe" setup\setup.py --with-update
exit /b %errorlevel%

:remake_venv
echo The Python that made .venv is no longer there: making the Python environment again ...
rem Always the portable one SETUP.bat downloads (python.org's own build in deps\python): nothing installed.
set "PY="
if not exist "deps\python\tools\python.exe" call "%CD%\setup\get_python.bat"
if exist "deps\python\tools\python.exe" set "PY=deps\python\tools\python.exe"
if not defined PY goto :no_python
rmdir /s /q ".venv"
%PY% -m venv .venv || goto :venv_failed
".venv\Scripts\python.exe" -m pip install --no-cache-dir --disable-pip-version-check -q -r setup\requirements.txt || goto :venv_failed
exit /b 0
:no_python
echo The portable Python (python.org's own build, 15 MB, into deps\python) could not be downloaded:
echo check the internet connection and run this again. Nothing is installed on this PC.
pause
exit /b 1
:get_git
rem The same pinned MinGit as SETUP.bat (setup\fetch.ps1 checks its SHA-256); nothing is installed.
echo Git is not installed any more: downloading the portable one (Git for Windows' MinGit, 40 MB) into deps\mingit.
set "DS_FETCH=%CD%\setup\fetch.ps1"
set "DS_DEPS=%CD%\setup\deps.json"
set "DS_DEST=%CD%\deps\mingit"
if not exist "deps" mkdir "deps"
pushd "%SystemRoot%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create([IO.File]::ReadAllText($env:DS_FETCH))) -Dep mingit -DepsFile $env:DS_DEPS -Dest $env:DS_DEST; exit $LASTEXITCODE"
popd
exit /b 0
:venv_failed
echo Making the Python environment failed: run SETUP.bat.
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
