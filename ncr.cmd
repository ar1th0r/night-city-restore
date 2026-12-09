@echo off
python -B "%~dp0ncr.py" %*
exit /b %errorlevel%
