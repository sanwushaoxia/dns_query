@echo off
setlocal
set "runtime=%~dp0.runtime\windows-3.12.16"
set "vendor=%~dp0vendor"
if exist "%runtime%\ready" goto run
if not exist "%runtime%" mkdir "%runtime%" || exit /b 1
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; Get-Content -LiteralPath (Join-Path $env:vendor 'SHA256SUMS') | ForEach-Object { $hash,$file = $_ -split '  '; if ($file -notlike '*linux*' -and [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes((Join-Path $env:vendor $file)))).Replace('-','') -ne $hash) { throw $file } }" || exit /b 1
"%SystemRoot%\System32\tar.exe" -xzf "%vendor%\pc-windows-msvc.tar.gz" -C "%runtime%" || exit /b 1
echo ok>"%runtime%\ready"
:run
"%runtime%\python\python.exe" -I -S -X utf8 "%~dp0launch.py" %*
exit /b %errorlevel%
