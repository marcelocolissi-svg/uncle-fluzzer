$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Set-Location -LiteralPath $PSScriptRoot

function Passo($texto) { Write-Host "`n>> $texto" -ForegroundColor Cyan }

# O Uncle tem ambiente Python proprio em %LOCALAPPDATA%\UncleFluzzer e reaproveita o uv e o Python 3.12
# que o Isaac ou o Diarizador ja baixaram. Nao precisa de biblioteca nenhuma: so a biblioteca padrao do Python.
$dados = Join-Path $env:LOCALAPPDATA 'UncleFluzzer'
New-Item -ItemType Directory -Force -Path $dados | Out-Null
try { Start-Transcript -LiteralPath (Join-Path $dados 'instalar-log.txt') -Force | Out-Null } catch {}

try {
    $uv = $null
    foreach ($base in @('IsaacFluzzer', 'DiarizadorColissel', 'UncleFluzzer')) {
        $c = Join-Path $env:LOCALAPPDATA "$base\ferramentas\uv.exe"
        if (Test-Path -LiteralPath $c) { $uv = $c; $env:UV_PYTHON_INSTALL_DIR = Join-Path $env:LOCALAPPDATA "$base\ferramentas\python"; $env:UV_CACHE_DIR = Join-Path $env:LOCALAPPDATA "$base\ferramentas\cache"; break }
    }
    if (-not $uv) {
        Passo 'Baixando o gerenciador de Python (uv)'
        $pastaFerr = Join-Path $dados 'ferramentas'
        New-Item -ItemType Directory -Force -Path $pastaFerr | Out-Null
        $zip = Join-Path $env:TEMP 'uv-uncle.zip'
        Invoke-WebRequest 'https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip' -OutFile $zip -UseBasicParsing
        Expand-Archive -LiteralPath $zip -DestinationPath $pastaFerr -Force
        Remove-Item -LiteralPath $zip -Force
        $uv = Join-Path $pastaFerr 'uv.exe'
        if (-not (Test-Path -LiteralPath $uv)) {
            $achado = Get-ChildItem -Path $pastaFerr -Recurse -Filter 'uv.exe' | Select-Object -First 1
            Move-Item -LiteralPath $achado.FullName -Destination $uv -Force
        }
        $env:UV_PYTHON_INSTALL_DIR = Join-Path $pastaFerr 'python'
        $env:UV_CACHE_DIR = Join-Path $pastaFerr 'cache'
    }
    $env:UV_LINK_MODE = 'copy'

    $venv = Join-Path $dados '.venv'
    $python = Join-Path $venv 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        Passo 'Preparando o Python 3.12 do Uncle'
        & $uv venv --python 3.12 $venv
        if ($LASTEXITCODE -ne 0) { throw 'Nao consegui criar o ambiente Python.' }
    }

    Passo 'Conferindo o Uncle (teste rapido, sem internet e sem IA)'
    & $python -X utf8 (Join-Path $PSScriptRoot 'testes\teste_inventario.py')
    if ($LASTEXITCODE -ne 0) { throw 'O teste do inventario falhou.' }
    & $python -X utf8 (Join-Path $PSScriptRoot 'testes\teste_cartografo.py')
    if ($LASTEXITCODE -ne 0) { throw 'O teste do cartografo falhou.' }
    & $python -X utf8 (Join-Path $PSScriptRoot 'testes\teste_banco.py')
    if ($LASTEXITCODE -ne 0) { throw 'O teste da foto do banco falhou.' }
    & $python -X utf8 (Join-Path $PSScriptRoot 'testes\teste_heranca.py')
    if ($LASTEXITCODE -ne 0) { throw 'O teste da heranca falhou.' }
    & $python -X utf8 (Join-Path $PSScriptRoot 'testes\teste_auditor.py')
    if ($LASTEXITCODE -ne 0) { throw 'O teste do auditor e do rastreador falhou.' }

    $git = Get-Command git -ErrorAction SilentlyContinue
    $clone = Join-Path $dados 'repos\trilo'
    if (-not $git) {
        Write-Host "`nO Git nao foi encontrado. O painel abre, mas para baixar o Trilo instale o Git (git-scm.com) e rode este instalador de novo." -ForegroundColor Yellow
    } elseif (-not (Test-Path -LiteralPath (Join-Path $clone '.git'))) {
        Passo 'Baixando o repositorio do Trilo (se o GitHub pedir login, entre com a conta marcelocolissi-svg)'
        New-Item -ItemType Directory -Force -Path (Split-Path $clone) | Out-Null
        & git clone 'https://github.com/marcelocolissi-svg/remix-of-remix-of-subido-flow-crm.git' $clone
        if ($LASTEXITCODE -ne 0) { Write-Host 'Nao consegui baixar o Trilo agora; o painel tenta de novo no botao Atualizar e inventariar.' -ForegroundColor Yellow }
    } else {
        Passo 'Atualizando o clone do Trilo'
        & git -C $clone pull --ff-only
    }

    if (-not $env:ANTHROPIC_API_KEY -and -not [Environment]::GetEnvironmentVariable('ANTHROPIC_API_KEY', 'User')) {
        Write-Host "`nA variavel ANTHROPIC_API_KEY nao esta definida. O inventario roda sem ela; o cartografo precisa dela." -ForegroundColor Yellow
        Write-Host "Para definir: Configuracoes do Windows > Sistema > Sobre > Configuracoes avancadas do sistema > Variaveis de Ambiente > Novo (no usuario)." -ForegroundColor Yellow
    }

    Passo 'Criando o icone Uncle Fluzzer na area de trabalho e no menu Iniciar'
    $pythonw = Join-Path $venv 'Scripts\pythonw.exe'
    $ws = New-Object -ComObject WScript.Shell
    $pastas = @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))
    foreach ($pasta in $pastas) {
        $lnk = $ws.CreateShortcut((Join-Path $pasta 'Uncle Fluzzer.lnk'))
        $lnk.TargetPath = $pythonw
        $lnk.Arguments = '-X utf8 -m uncle app'
        $lnk.WorkingDirectory = $PSScriptRoot
        $lnk.IconLocation = (Join-Path $PSScriptRoot 'uncle\painel\uncle.ico') + ',0'
        $lnk.Description = 'Uncle Fluzzer'
        $lnk.Save()
        Write-Host "  icone em $pasta"
    }

    Passo 'Abrindo o Uncle'
    Start-Process -FilePath $pythonw -ArgumentList '-X utf8 -m uncle app' -WorkingDirectory $PSScriptRoot

    Write-Host "`nPronto. Daqui em diante, abra pelo icone 'Uncle Fluzzer'. Esta janela pode ser fechada." -ForegroundColor Green
    exit 0
} catch {
    Write-Host "`nNao deu certo: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "O registro completo esta em $dados\instalar-log.txt"
    exit 1
}
