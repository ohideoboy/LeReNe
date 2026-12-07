@echo off
REM Run the MySQL-backed LeReNe app against UniServerZ MySQL.
REM Edit the values below if your MySQL user/password/port differ.
cd /d "%~dp0"
set LERENE_MYSQL_HOST=127.0.0.1
set LERENE_MYSQL_PORT=3306
set LERENE_MYSQL_USER=root
set LERENE_MYSQL_PASSWORD=Admin@2025
REM Bootstrap admin secret (change this to your own strong value!)
set APP_BOOTSTRAP_SECRET=LeReNe-Bootstrap-2026!
set LERENE_MYSQL_DATABASE=lerene
set LERENE_PORT=5008
python lerene_v12a_mysql.py
pause
