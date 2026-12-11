@echo off
setlocal
title Uncle Fluzzer - instalacao
chcp 65001 >nul
pushd "%~dp0"
echo Instala o Uncle Fluzzer 0.1 nesta maquina:
echo   - ambiente Python proprio em %LOCALAPPDATA%\UncleFluzzer (nao mexe no Isaac)
echo   - nenhuma biblioteca extra: so o Python 3.12
echo   - baixa o repositorio do Trilo em %LOCALAPPDATA%\UncleFluzzer\repos\trilo, fora do OneDrive
echo Nenhuma IA e chamada na instalacao. Pode fechar a qualquer momento e rodar de novo.
echo.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1"
set "RESULTADO=%ERRORLEVEL%"
popd
pause
exit /b %RESULTADO%
