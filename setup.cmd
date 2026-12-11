@echo off
python -B "%~dp0ncr_install.py" %*
exit /b %errorlevel%
