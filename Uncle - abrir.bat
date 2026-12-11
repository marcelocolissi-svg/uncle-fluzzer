@echo off
rem Abre o Uncle Fluzzer sem deixar janela preta aberta. O mesmo que clicar no icone "Uncle Fluzzer".
set "PYW=%LOCALAPPDATA%\UncleFluzzer\.venv\Scripts\pythonw.exe"
if not exist "%PYW%" (
    echo O Uncle ainda nao foi instalado. Rode antes o "Uncle - instalar.bat".
    pause
    exit /b 1
)
pushd "%~dp0"
start "" "%PYW%" -X utf8 -m uncle app
popd
exit /b 0
