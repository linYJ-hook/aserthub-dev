@echo off
"%~dp0..\python.exe" -I -B "%~dp0assethub.py" %*
exit /b %errorlevel%
