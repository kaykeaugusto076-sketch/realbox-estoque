<#
.SYNOPSIS
    Copia os dados deste computador (usuários, tarefas, produtos, histórico)
    para o banco da nuvem (Render) ou para qualquer outro banco PostgreSQL.

.DESCRIPTION
    1. Exporta os dados do banco configurado no .env (formato JSON do Django,
       que funciona entre versões diferentes do PostgreSQL).
    2. Pede o endereço do banco de destino (no Render: realbox-db > Connect >
       "External Database URL"). Ele não aparece na tela nem fica salvo.
    3. Prepara o banco de destino (migrate) e importa os dados.

    O usuário "admin" do destino passa a ter a MESMA senha do admin deste computador.
    Por segurança, recusa importar em um banco que já tenha produtos (use -Forcar).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\enviar_para_nuvem.ps1
#>
param([switch]$Forcar)
$ErrorActionPreference = "Stop"
$Raiz = Split-Path -Parent $PSScriptRoot
Set-Location $Raiz
$Python = Join-Path $Raiz ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Ambiente .venv não encontrado." }

$arquivo = Join-Path $env:TEMP ("realbox_dados_{0:yyyyMMdd_HHmmss}.json" -f (Get-Date))
$excluir = @("-e", "contenttypes", "-e", "auth.permission", "-e", "admin.logentry", "-e", "sessions")

try {
    Write-Host "==> 1/3 Exportando os dados deste computador" -ForegroundColor Cyan
    & $Python manage.py dumpdata --natural-foreign --natural-primary @excluir -o $arquivo -v 0
    if ($LASTEXITCODE -ne 0) { throw "Falha ao exportar os dados." }
    Write-Host ("    OK ({0:N0} KB)" -f ((Get-Item $arquivo).Length / 1KB)) -ForegroundColor Green

    Write-Host "==> 2/3 Banco de destino" -ForegroundColor Cyan
    $url = $env:REALBOX_DESTINO_URL   # opcional (automação); senão, pergunta
    if (-not $url) {
        $seguro = Read-Host "Cole o 'External Database URL' do banco na nuvem" -AsSecureString
        $url = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
            [Runtime.InteropServices.Marshal]::SecureStringToBSTR($seguro))
    }
    if ($url -notmatch '^postgres(ql)?://') { throw "Endereço inválido: deve começar com postgresql://" }
    $env:DATABASE_URL = $url   # só para os comandos abaixo; removido no final

    & $Python manage.py migrate --noinput -v 0
    if ($LASTEXITCODE -ne 0) { throw "Não foi possível conectar/preparar o banco de destino. Confira o endereço." }
    $temProdutos = & $Python manage.py shell -v 0 -c "from estoque.models import Produto; print(Produto.objects.exists())"
    if ("$temProdutos".Trim() -eq "True" -and -not $Forcar) {
        throw "O banco de destino já tem produtos. Para importar mesmo assim (pode duplicar dados), use -Forcar."
    }

    Write-Host "==> 3/3 Importando" -ForegroundColor Cyan
    & $Python manage.py loaddata $arquivo -v 1
    if ($LASTEXITCODE -ne 0) { throw "Falha ao importar os dados." }
    Write-Host "Pronto! Os dados deste computador estão no banco da nuvem." -ForegroundColor Green
    Write-Host "Entre no site com os mesmos usuários e senhas de antes." -ForegroundColor Green
}
finally {
    Remove-Item Env:\DATABASE_URL -ErrorAction SilentlyContinue
    $url = $null
    Remove-Item $arquivo -ErrorAction SilentlyContinue   # o arquivo tem os dados (e hashes de senha)
}
