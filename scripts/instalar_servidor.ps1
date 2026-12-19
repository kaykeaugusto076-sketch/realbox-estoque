<#
.SYNOPSIS
    Instala o Real Box em um servidor Windows (uso por Remote Desktop).

.DESCRIPTION
    Faz, em ordem, tudo o que é preciso depois de instalar Python e PostgreSQL:
      1. Cria o ambiente Python (.venv) e instala as dependências.
      2. Cria o arquivo .env com chave secreta e senha do banco geradas na hora.
      3. Cria o usuário e o banco no PostgreSQL.
      4. (Opcional) Restaura um backup com os dados atuais (-Backup).
      5. Aplica as migrations e coleta os arquivos estáticos.
      6. Cria o usuário administrador, se o banco ainda não tiver usuários.
      7. Faz o sistema iniciar com o Windows e agenda o backup diário.
      8. Cria o atalho "Real Box" na área de trabalho de todos os usuários.

    Pode ser executado de novo sem problema: o que já existe é mantido.
    Rode em um PowerShell aberto como Administrador.

.PARAMETER Backup
    Caminho de um .dump gerado por scripts\backup.ps1 (dados do computador antigo).
.PARAMETER Porta
    Porta do sistema. Padrão: 8000.
.PARAMETER HorarioBackup
    Horário do backup diário. Padrão: 23:00.
.PARAMETER NomeBanco
    Nome do banco no PostgreSQL. Padrão: realbox_estoque.
.PARAMETER UsuarioBanco
    Usuário do banco no PostgreSQL. Padrão: realbox.
.PARAMETER SemServico
    Não registra o início automático nem o backup agendado (útil para testes).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\instalar_servidor.ps1
    powershell -ExecutionPolicy Bypass -File scripts\instalar_servidor.ps1 -Backup C:\Temp\realbox_estoque_20261219.dump
#>
param(
    [string]$Backup,
    [int]$Porta = 8000,
    [string]$HorarioBackup = "23:00",
    [string]$NomeBanco = "realbox_estoque",
    [string]$UsuarioBanco = "realbox",
    [switch]$SemServico
)
$ErrorActionPreference = "Stop"
$Raiz = Split-Path -Parent $PSScriptRoot
Set-Location $Raiz

function Write-Etapa($Texto) { Write-Host "`n==> $Texto" -ForegroundColor Cyan }
function Write-Ok($Texto) { Write-Host "    $Texto" -ForegroundColor Green }

function New-Segredo([int]$Tamanho) {
    # Só letras e números: seguro para usar em SQL e no .env sem escapes.
    $chars = [char[]]"ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
    $bytes = New-Object byte[] $Tamanho
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return -join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] })
}

function Find-Python {
    # Precisa de Python 3.12 ou mais novo (exigência do Django 6).
    foreach ($cand in @(@("py", "-3"), @("python"))) {
        $exe = Get-Command $cand[0] -ErrorAction SilentlyContinue
        if (-not $exe) { continue }
        $args_ = @($cand | Select-Object -Skip 1)
        $versao = & $exe.Source @args_ -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and [version]"$versao" -ge [version]"3.12") {
            return @{ Exe = $exe.Source; Args = $args_; Versao = $versao }
        }
    }
    throw "Python 3.12 ou mais novo não encontrado. Instale pelo python.org (marque 'Add python.exe to PATH') e rode de novo."
}

function Find-PgBin {
    $pasta = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue |
        Sort-Object { [int]($_.Directory.Parent.Name -replace '\D', '') } -Descending | Select-Object -First 1
    if ($pasta) { return $pasta.DirectoryName }
    $cmd = Get-Command psql -ErrorAction SilentlyContinue
    if ($cmd) { return Split-Path $cmd.Source }
    throw "PostgreSQL não encontrado. Instale o PostgreSQL (veja INSTALACAO.md) e rode de novo."
}

# ---------------------------------------------------------------------------
if (-not $SemServico) {
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $admin) { throw "Abra o PowerShell como Administrador (botão direito > Executar como administrador)." }
}

Write-Host "Instalação do Real Box em $Raiz" -ForegroundColor White

# 1. Python e dependências --------------------------------------------------
Write-Etapa "1/8 Ambiente Python"
$py = Find-Python
Write-Ok "Python $($py.Versao) encontrado"
$Python = Join-Path $Raiz ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    & $py.Exe @($py.Args) -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Não foi possível criar o .venv" }
}
& $Python -m pip install --upgrade pip --quiet --disable-pip-version-check
& $Python -m pip install -r requirements.txt --quiet --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar as dependências (requirements.txt)." }
Write-Ok "Dependências instaladas"

# 2. Arquivo .env ------------------------------------------------------------
Write-Etapa "2/8 Configuração (.env)"
$PgBin = Find-PgBin
$ArquivoEnv = Join-Path $Raiz ".env"
if (Test-Path $ArquivoEnv) {
    Write-Ok ".env já existe: mantido como está"
} else {
    $conteudo = @"
# Gerado por scripts\instalar_servidor.ps1 em $(Get-Date -Format 'dd/MM/yyyy HH:mm')
# NUNCA envie este arquivo para o Git nem compartilhe.
SECRET_KEY=$(New-Segredo 60)
DEBUG=False
ALLOWED_HOSTS=127.0.0.1,localhost
CSRF_TRUSTED_ORIGINS=
LOG_LEVEL=INFO
SENHA_FORTE=False
LOG_FILE=logs/realbox.log

USE_HTTPS=False
BEHIND_PROXY=False

# Só este servidor acessa (cada pessoa entra por Remote Desktop e abre http://localhost:$Porta)
SERVER_HOST=127.0.0.1
SERVER_PORT=$Porta
SERVER_THREADS=8

BACKUP_DIR=backups
BACKUP_RETENCAO_DIAS=30
PG_BIN=$PgBin

DB_NAME=$NomeBanco
DB_USER=$UsuarioBanco
DB_PASSWORD=$(New-Segredo 32)
DB_HOST=localhost
DB_PORT=5432
DB_CONN_MAX_AGE=60
"@
    [IO.File]::WriteAllText($ArquivoEnv, $conteudo, (New-Object Text.UTF8Encoding($false)))
    Write-Ok ".env criado (chave secreta e senha do banco geradas automaticamente)"
}
. "$PSScriptRoot\_comum.ps1"
$cfg = Read-DotEnv

# 3. Banco de dados ------------------------------------------------------------
Write-Etapa "3/8 Banco de dados PostgreSQL"
$psql = Join-Path $PgBin "psql.exe"
$senhaPg = $env:REALBOX_PG_SENHA   # opcional, para instalação sem perguntas
if (-not $senhaPg) {
    $seguro = Read-Host "Senha do usuário 'postgres' (definida na instalação do PostgreSQL)" -AsSecureString
    $senhaPg = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($seguro))
}
$dbUser = $cfg["DB_USER"]; $dbName = $cfg["DB_NAME"]; $dbSenha = $cfg["DB_PASSWORD"]
$conexao = @("--host", (Get-Config $cfg "DB_HOST" "localhost"), "--port", (Get-Config $cfg "DB_PORT" "5432"),
             "--username", "postgres", "--no-password", "--dbname", "postgres", "--tuples-only", "--no-align")
function Invoke-Sql($Sql) {
    $saida = & $psql @conexao --command $Sql
    if ($LASTEXITCODE -ne 0) { throw "Erro no PostgreSQL. Confira a senha do 'postgres' e se o serviço está rodando." }
    return "$saida".Trim()
}
try {
    $env:PGPASSWORD = $senhaPg
    if ((Invoke-Sql "SELECT 1 FROM pg_roles WHERE rolname = '$dbUser'") -eq "1") {
        Invoke-Sql "ALTER ROLE `"$dbUser`" WITH LOGIN CREATEDB PASSWORD '$dbSenha'" | Out-Null
        Write-Ok "Usuário '$dbUser' já existia (senha sincronizada com o .env)"
    } else {
        Invoke-Sql "CREATE ROLE `"$dbUser`" WITH LOGIN CREATEDB PASSWORD '$dbSenha'" | Out-Null
        Write-Ok "Usuário '$dbUser' criado"
    }
    if ((Invoke-Sql "SELECT 1 FROM pg_database WHERE datname = '$dbName'") -eq "1") {
        Write-Ok "Banco '$dbName' já existe"
    } else {
        Invoke-Sql "CREATE DATABASE `"$dbName`" OWNER `"$dbUser`" ENCODING 'UTF8' TEMPLATE template0" | Out-Null
        Write-Ok "Banco '$dbName' criado"
    }
}
finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    $senhaPg = $null
}

# 4. Dados do computador antigo (opcional) ----------------------------------------
Write-Etapa "4/8 Dados existentes"
if ($Backup) {
    if (-not (Test-Path $Backup)) { throw "Backup não encontrado: $Backup" }
    & "$PSScriptRoot\restaurar_backup.ps1" -Arquivo (Resolve-Path $Backup).Path -Confirmar
    Write-Ok "Dados restaurados de $Backup"
} else {
    Write-Ok "Nenhum backup informado (-Backup): os dados do banco ficam como estão"
}

# 5. Migrations e arquivos estáticos ------------------------------------------------
Write-Etapa "5/8 Preparando o sistema"
& $Python manage.py migrate --noinput -v 0
if ($LASTEXITCODE -ne 0) { throw "Falha no migrate." }
& $Python manage.py collectstatic --noinput -v 0
if ($LASTEXITCODE -ne 0) { throw "Falha no collectstatic." }
# Avisos de HTTPS são esperados (servidor interno, sem certificado); só erros param a instalação.
$ErrorActionPreference = "Continue"
& $Python manage.py check --deploy --fail-level ERROR 2>$null | Out-Null
$codigo = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($codigo -ne 0) { throw "check --deploy encontrou erros. Rode: .venv\Scripts\python.exe manage.py check --deploy" }
Write-Ok "Banco atualizado e arquivos estáticos prontos"

# 6. Administrador ---------------------------------------------------------------------
Write-Etapa "6/8 Usuário administrador"
$temUsuarios = & $Python manage.py shell -v 0 -c "from django.contrib.auth import get_user_model as g; print(g().objects.exists())"
if ("$temUsuarios".Trim() -eq "True") {
    Write-Ok "O banco já tem usuários: nada a fazer"
} elseif ($env:REALBOX_ADMIN_PASSWORD) {
    & $Python manage.py criar_administrador --username admin --nome "Administrador" --no-input
    if ($LASTEXITCODE -ne 0) { throw "Falha ao criar o administrador." }
} else {
    Write-Host "    Crie a senha do usuário 'admin' (ao digitar, nada aparece na tela; é normal)." -ForegroundColor Yellow
    & $Python manage.py criar_administrador --username admin --nome "Administrador"
    if ($LASTEXITCODE -ne 0) { throw "Falha ao criar o administrador." }
}

# 7. Início automático e backup diário ---------------------------------------------------
Write-Etapa "7/8 Início automático e backup diário"
if ($SemServico) {
    Write-Ok "Pulado (-SemServico)"
} else {
    & "$PSScriptRoot\instalar_servico.ps1"
    & "$PSScriptRoot\agendar_backup.ps1" -Horario $HorarioBackup
    Start-ScheduledTask -TaskName "RealBox - Servidor"
    Write-Ok "Sistema iniciado e configurado para ligar junto com o Windows"
}

# 8. Atalho para todos os usuários -----------------------------------------------------------
Write-Etapa "8/8 Atalho na área de trabalho"
$url = "http://localhost:$Porta/"
if ($SemServico) {
    Write-Ok "Pulado (-SemServico)"
} else {
    $atalho = Join-Path $env:PUBLIC "Desktop\Real Box.url"
    [IO.File]::WriteAllText($atalho, "[InternetShortcut]`r`nURL=$url`r`n", [Text.Encoding]::ASCII)
    Write-Ok "Atalho 'Real Box' criado na área de trabalho de todos os usuários"

    # Espera o servidor responder (até ~60 s).
    $ok = $false
    for ($i = 0; $i -lt 30 -and -not $ok; $i++) {
        Start-Sleep -Seconds 2
        try { $ok = (Invoke-WebRequest "$($url)login/" -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200 } catch {}
    }
    if ($ok) { Write-Ok "Servidor respondendo em $url" }
    else { Write-Host "    O servidor ainda não respondeu. Veja logs\realbox.log ou rode scripts\iniciar_producao.ps1." -ForegroundColor Yellow }
}

Write-Host "`nPronto! Cada pessoa entra no servidor por Remote Desktop e abre o atalho 'Real Box' ($url)." -ForegroundColor Green
