@echo off
setlocal DisableDelayedExpansion
python -B "%~dp0src\ncr\setup" %*
exit /b %errorlevel%
