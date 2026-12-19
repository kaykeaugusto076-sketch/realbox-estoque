<#
.SYNOPSIS
    Restaura um backup (.dump) gerado pelo scripts\backup.ps1.

.DESCRIPTION
    ATENÇÃO: substitui os dados atuais do banco de destino pelos do backup.
    Pare o servidor antes de restaurar. Por segurança, o script pede que você
    digite RESTAURAR para confirmar (ou use -Confirmar em automações).

.PARAMETER Arquivo
    Caminho do .dump. Se omitido, usa o backup mais recente da pasta de backups.
.PARAMETER Banco
    Banco de destino. Padrão: DB_NAME do .env. Para testar um backup sem mexer
    no banco real, informe outro nome: ele é criado vazio e recebe os dados.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\restaurar_backup.ps1
    powershell -ExecutionPolicy Bypass -File scripts\restaurar_backup.ps1 -Banco realbox_teste_restauracao
#>
param(
    [string]$Arquivo,
    [string]$Banco,
    [switch]$Confirmar
)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_comum.ps1"

$cfg = Read-DotEnv
if (-not $Banco) { $Banco = $cfg["DB_NAME"] }
$destino = Get-Config $cfg "BACKUP_DIR" "backups"
if (-not [IO.Path]::IsPathRooted($destino)) { $destino = Join-Path $Raiz $destino }

if (-not $Arquivo) {
    $ultimo = Get-ChildItem $destino -Filter "*.dump" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $ultimo) { throw "Nenhum backup (.dump) encontrado em $destino" }
    $Arquivo = $ultimo.FullName
}
if (-not (Test-Path $Arquivo)) { throw "Arquivo não encontrado: $Arquivo" }

Write-Host ""
Write-Host "Backup : $Arquivo" -ForegroundColor Cyan
Write-Host "Destino: banco '$Banco' em $(Get-Config $cfg 'DB_HOST' 'localhost')" -ForegroundColor Cyan
Write-Host "Os dados atuais deste banco serão SUBSTITUÍDOS pelos do backup." -ForegroundColor Yellow
if (-not $Confirmar) {
    if ((Read-Host "Digite RESTAURAR para continuar") -cne "RESTAURAR") { Write-Host "Cancelado."; exit 1 }
}

$pgRestore = Get-PgTool $cfg "pg_restore"
$psql = Get-PgTool $cfg "psql"
$conexao = @("--host", (Get-Config $cfg "DB_HOST" "localhost"), "--port", (Get-Config $cfg "DB_PORT" "5432"),
             "--username", $cfg["DB_USER"], "--no-password")
try {
    $env:PGPASSWORD = $cfg["DB_PASSWORD"]

    # Cria o banco de destino se ainda não existir (útil para testar backups).
    $existe = & $psql @conexao --dbname postgres --tuples-only --no-align `
        --command "SELECT 1 FROM pg_database WHERE datname = '$($Banco -replace "'", "''")'"
    if ($LASTEXITCODE -ne 0) { throw "Não foi possível conectar ao PostgreSQL." }
    if ("$existe".Trim() -ne "1") {
        & $psql @conexao --dbname postgres --quiet --command "CREATE DATABASE `"$Banco`" ENCODING 'UTF8' TEMPLATE template0"
        if ($LASTEXITCODE -ne 0) { throw "Não foi possível criar o banco '$Banco'." }
        Write-Host "Banco '$Banco' criado." -ForegroundColor Gray
    }

    # --clean --if-exists: apaga os objetos antigos antes de recriar; tudo numa transação.
    & $pgRestore @conexao --dbname $Banco --clean --if-exists --no-owner --single-transaction --exit-on-error $Arquivo
    if ($LASTEXITCODE -ne 0) { throw "pg_restore terminou com código $LASTEXITCODE (nada foi alterado)." }
    Write-Host "Restauração concluída com sucesso." -ForegroundColor Green
}
finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}
