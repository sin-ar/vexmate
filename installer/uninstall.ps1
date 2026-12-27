Add-Type -AssemblyName PresentationFramework
$root = Split-Path -Parent $PSScriptRoot
if ([System.Windows.MessageBox]::Show('Remove Vexmate and everything it downloaded?', 'Vexmate', 'YesNo') -ne 'Yes') { exit }
Get-Process pythonw, python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$root\*" } | Stop-Process -Force
foreach ($place in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
    Remove-Item (Join-Path $place 'Vexmate.lnk') -ErrorAction SilentlyContinue
}
Remove-Item -Recurse -Force 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Vexmate' -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force (Join-Path $env:LOCALAPPDATA 'Vexmate') -ErrorAction SilentlyContinue
Start-Process cmd.exe -WindowStyle Hidden -WorkingDirectory $env:TEMP -ArgumentList "/c timeout /t 2 >nul & rmdir /s /q `"$root`""
