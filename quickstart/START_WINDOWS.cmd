@echo off
setlocal
pushd "%~dp0" || exit /b 2
py -3.11 -I -S -B -X utf8 -V >nul 2>nul
if not errorlevel 1 goto py311
py -3 -I -S -B -X utf8 -V >nul 2>nul
if not errorlevel 1 goto py3
python -I -S -B -X utf8 -V >nul 2>nul
if not errorlevel 1 goto plain
echo Python 3.11 or newer is required. Check the installation and try again.
set "rc=2"
goto done
:py311
py -3.11 -I -S -B -X utf8 quickstart.py
goto result
:py3
py -3 -I -S -B -X utf8 quickstart.py
goto result
:plain
python -I -S -B -X utf8 quickstart.py
:result
set "rc=%errorlevel%"
:done
popd
echo.
if "%rc%"=="0" echo Open summary.html in the result folder shown above.
pause
exit /b %rc%
