Unicode true
Name "Vexmate"
OutFile "..\VexmateSetup.exe"
RequestExecutionLevel user
SilentInstall silent
InstallDir "$LOCALAPPDATA\Programs\Vexmate"
Icon "vexmate.ico"
SetCompressor /SOLID lzma
VIProductVersion "1.0.0.0"
VIAddVersionKey "ProductName" "Vexmate"
VIAddVersionKey "FileDescription" "Vexmate Setup"
VIAddVersionKey "FileVersion" "1.0"
VIAddVersionKey "LegalCopyright" "See THIRD_PARTY_NOTICES.txt"
Section
  SetOutPath "$INSTDIR"
  SetOverwrite on
  File /r /x __pycache__ /x engine /x start.bat /x settings.txt /x .git /x .gitignore /x VexmateSetup.exe /x *.log "..\*"
  StrCpy $0 "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  IfFileExists $0 +2
  StrCpy $0 "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
  Exec '"$0" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "$INSTDIR\installer\setup.ps1"'
SectionEnd
