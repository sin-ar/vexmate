@echo off
cd /d "%~dp0app"
where pyw >nul 2>nul && (start "" pyw "Vexmate.pyw") || (start "" pythonw "Vexmate.pyw")
