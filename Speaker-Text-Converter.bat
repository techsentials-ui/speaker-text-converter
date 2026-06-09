@echo off
title Speaker-Text Converter
cd /d "%~dp0"
venv\Scripts\python.exe speaker_text_converter.py %*
pause