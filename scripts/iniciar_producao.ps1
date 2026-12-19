<#
.SYNOPSIS
    Prepara e inicia o Real Box em modo produção (Windows + waitress).

.DESCRIPTION
    1. Aplica as migrations pendentes.
    2. Coleta os arquivos estáticos (obrigatório com DEBUG=False).
    3. Roda as verificações de segurança do Django (check --deploy).
    4. Sobe o servidor waitress (servidor.py), com host/porta do .env.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\iniciar_producao.ps1
#>
$ErrorActionPreference = "Stop"
$Raiz = Split-Path -Parent $PSScriptRoot
Set-Location $Raiz
$Python = Join-Path $Raiz ".venv\Scripts\python.exe"

if (-not (Test-Path $Python)) { throw "Ambiente virtual não encontrado em .venv. Veja o README (Instalação)." }
if (-not (Test-Path (Join-Path $Raiz ".env"))) { throw "Arquivo .env não encontrado. Copie o .env.example e preencha." }

function Invoke-Etapa($Descricao, [string[]]$Argumentos) {
    Write-Host "==> $Descricao" -ForegroundColor Cyan
    & $Python @Argumentos
    if ($LASTEXITCODE -ne 0) { throw "Falhou: $Descricao (código $LASTEXITCODE)" }
}

Invoke-Etapa "Aplicando migrations" @("manage.py", "migrate", "--noinput")
Invoke-Etapa "Coletando arquivos estáticos" @("manage.py", "collectstatic", "--noinput", "-v", "0")

Write-Host "==> Verificações de segurança (check --deploy)" -ForegroundColor Cyan
& $Python manage.py check --deploy --fail-level ERROR
if ($LASTEXITCODE -ne 0) { throw "check --deploy encontrou erros. Corrija o .env antes de subir." }

Write-Host "==> Iniciando o servidor" -ForegroundColor Green
& $Python servidor.py
