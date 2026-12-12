@echo off
setlocal DisableDelayedExpansion
python -B "%~dp0ncr-vortex.py" %*
exit /b %errorlevel%
