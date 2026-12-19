@echo off
rem Copia o banco de dados para a pasta backups (pode usar com o sistema aberto).
cd /d "%~dp0app"
"%~dp0python\python.exe" manage.py backup_banco
echo.
pause
