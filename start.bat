@echo off
rem Startet Backend und Frontend und oeffnet den Browser. Die Arbeit macht start.ps1.
start "Finanzterminal" powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
