@echo off
chcp 65001 >nul
cd /d "%~dp0"
title ????
python -I -X utf8 run.py
pause
