<#
.SYNOPSIS
    Backup do banco do Real Box com pg_dump (formato custom, compactado).

.DESCRIPTION
    - Lê as credenciais do .env (a senha nunca aparece na tela nem no log).
    - Gera backups\realbox_estoque_AAAAMMDD_HHMMSS.dump
    - Confere se o arquivo é válido (pg_restore --list).
    - Apaga backups mais antigos que BACKUP_RETENCAO_DIAS (padrão 30).
    - Registra tudo em backups\backup.log.
    Retorna código 0 em sucesso e 1 em falha (o Agendador de Tarefas mostra o resultado).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
#>
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_comum.ps1"

$cfg = Read-DotEnv
$destino = Get-Config $cfg "BACKUP_DIR" "backups"
if (-not [IO.Path]::IsPathRooted($destino)) { $destino = Join-Path $Raiz $destino }
New-Item -ItemType Directory -Force -Path $destino | Out-Null
$log = Join-Path $destino "backup.log"

$banco = Get-Config $cfg "DB_NAME" "realbox_estoque"
$retencao = [int](Get-Config $cfg "BACKUP_RETENCAO_DIAS" "30")
$arquivo = Join-Path $destino ("{0}_{1:yyyyMMdd_HHmmss}.dump" -f $banco, (Get-Date))

try {
    $pgDump = Get-PgTool $cfg "pg_dump"
    $pgRestore = Get-PgTool $cfg "pg_restore"
    Write-Log $log "Iniciando backup de '$banco'..." "Cyan"

    # A senha vai por variável de ambiente só para este processo.
    $env:PGPASSWORD = $cfg["DB_PASSWORD"]
    & $pgDump --host (Get-Config $cfg "DB_HOST" "localhost") --port (Get-Config $cfg "DB_PORT" "5432") `
        --username $cfg["DB_USER"] --format custom --compress 9 --no-password --file $arquivo $banco
    if ($LASTEXITCODE -ne 0) { throw "pg_dump terminou com código $LASTEXITCODE" }

    # Valida o arquivo: se o pg_restore consegue listar o conteúdo, o backup está íntegro.
    & $pgRestore --list $arquivo | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "O arquivo gerado não passou na verificação do pg_restore" }

    $tamanho = "{0:N1} KB" -f ((Get-Item $arquivo).Length / 1KB)
    Write-Log $log "OK: $(Split-Path $arquivo -Leaf) ($tamanho)" "Green"

    # Retenção: remove backups antigos deste banco.
    $limite = (Get-Date).AddDays(-$retencao)
    $antigos = Get-ChildItem $destino -Filter "$($banco)_*.dump" | Where-Object { $_.LastWriteTime -lt $limite }
    foreach ($a in $antigos) {
        Remove-Item $a.FullName -Force
        Write-Log $log "Removido (mais de $retencao dias): $($a.Name)"
    }
    exit 0
}
catch {
    if (Test-Path $arquivo) { Remove-Item $arquivo -Force }  # não deixa backup pela metade
    Write-Log $log "FALHA: $($_.Exception.Message)" "Red"
    exit 1
}
finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}
