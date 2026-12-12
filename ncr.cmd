@echo off
setlocal DisableDelayedExpansion
python -B "%~dp0ncr.py" %*
exit /b %errorlevel%
