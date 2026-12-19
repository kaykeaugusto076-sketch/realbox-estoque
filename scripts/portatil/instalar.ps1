<#
    Real Box (versão portátil): instala e inicia o sistema neste computador.
    Chamado pelo "Iniciar Real Box.bat". Não instala nada no Windows: o Python
    e o banco de dados (SQLite) já estão dentro desta pasta.

    O que faz:
      1. Cria a configuração (app\.env) na primeira vez.
      2. Prepara o banco de dados (dados\realbox.sqlite3).
      3. Pede a senha do "admin" se o banco ainda não tiver usuários.
      4. Faz o sistema iniciar junto com o Windows e agenda o backup diário.
      5. Cria o atalho "Real Box" na área de trabalho de todos os usuários.
    Pode ser executado de novo a qualquer momento (ex.: depois de atualizar).

    -Teste: pula o que mexe no Windows (administrador, tarefas, atalho), para testes.
#>
param([switch]$Teste)
$ErrorActionPreference = "Stop"
$Raiz = $PSScriptRoot

# Precisa de administrador (tarefa de inicialização e atalho para todos).
$ehAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $ehAdmin -and -not $Teste) {
    Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    exit
}

$Python = Join-Path $Raiz "python\python.exe"
$App = Join-Path $Raiz "app"
$Porta = 8000
$Url = "http://localhost:$Porta/"
$TarefaServidor = "RealBox - Servidor"
$TarefaBackup = "RealBox - Backup diario"

function Write-Etapa($Texto) { Write-Host "`n==> $Texto" -ForegroundColor Cyan }
function Write-Ok($Texto) { Write-Host "    $Texto" -ForegroundColor Green }
function Invoke-Manage([string[]]$Argumentos) {
    Push-Location $App
    try {
        & $Python manage.py @Argumentos
        if ($LASTEXITCODE -ne 0) { throw "Falhou: manage.py $($Argumentos -join ' ')" }
    } finally { Pop-Location }
}

try {
    Write-Host "Real Box - instalação em $Raiz" -ForegroundColor White
    if (-not (Test-Path $Python)) { throw "Pasta 'python' não encontrada. Extraia o ZIP inteiro antes de executar." }

    # Se já estiver rodando (ex.: atualização), para antes de mexer no banco.
    if (-not $Teste -and (Get-ScheduledTask -TaskName $TarefaServidor -ErrorAction SilentlyContinue)) {
        Stop-ScheduledTask -TaskName $TarefaServidor
        Start-Sleep -Seconds 2
    }

    Write-Etapa "1/5 Configuração"
    $arquivoEnv = Join-Path $App ".env"
    if (Test-Path $arquivoEnv) {
        Write-Ok "Configuração já existe: mantida"
    } else {
        $chars = [char[]]"ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
        $bytes = New-Object byte[] 60
        [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        $chave = -join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] })
        $conteudo = @"
# Gerado pelo instalador em $(Get-Date -Format 'dd/MM/yyyy HH:mm'). Não compartilhe este arquivo.
SECRET_KEY=$chave
DEBUG=False
ALLOWED_HOSTS=127.0.0.1,localhost
CSRF_TRUSTED_ORIGINS=
SENHA_FORTE=False
LOG_FILE=../logs/realbox.log

DB_ENGINE=sqlite
SQLITE_PATH=../dados/realbox.sqlite3

# Só este computador acessa (as pessoas entram por Remote Desktop)
SERVER_HOST=127.0.0.1
SERVER_PORT=$Porta
SERVER_THREADS=8

BACKUP_DIR=../backups
BACKUP_RETENCAO_DIAS=30
"@
        [IO.File]::WriteAllText($arquivoEnv, $conteudo, (New-Object Text.UTF8Encoding($false)))
        Write-Ok "Configuração criada"
    }

    Write-Etapa "2/5 Banco de dados"
    Invoke-Manage @("migrate", "--noinput", "-v", "0")
    Invoke-Manage @("collectstatic", "--noinput", "-v", "0")
    Write-Ok "Banco pronto em $(Join-Path $Raiz 'dados')"

    Write-Etapa "3/5 Usuário administrador"
    Push-Location $App
    $temUsuarios = & $Python manage.py shell -v 0 -c "from django.contrib.auth import get_user_model as g; print(g().objects.exists())"
    Pop-Location
    if ("$temUsuarios".Trim() -eq "True") {
        Write-Ok "Usuários já cadastrados: nada a fazer"
    } else {
        Write-Host "    Crie a senha do usuário 'admin' (ao digitar, nada aparece na tela; é normal)." -ForegroundColor Yellow
        Invoke-Manage @("criar_administrador", "--username", "admin", "--nome", "Administrador")
    }

    if ($Teste) { Write-Host "`nTeste concluído (etapas 4 e 5 puladas)." -ForegroundColor Green; return }

    Write-Etapa "4/5 Iniciar com o Windows e backup diário"
    $conta = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    $acao = New-ScheduledTaskAction -Execute $Python -Argument "servidor.py" -WorkingDirectory $App
    $config = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable
    Register-ScheduledTask -TaskName $TarefaServidor -Action $acao -Trigger (New-ScheduledTaskTrigger -AtStartup) `
        -Settings $config -Principal $conta -Description "Servidor do Real Box (versão portátil)." -Force | Out-Null
    $acaoBackup = New-ScheduledTaskAction -Execute $Python -Argument "manage.py backup_banco" -WorkingDirectory $App
    Register-ScheduledTask -TaskName $TarefaBackup -Action $acaoBackup `
        -Trigger (New-ScheduledTaskTrigger -Daily -At "23:00") -Principal $conta `
        -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable) `
        -Description "Backup diário do Real Box (versão portátil)." -Force | Out-Null
    Start-ScheduledTask -TaskName $TarefaServidor
    Write-Ok "Inicia sozinho com o Windows; backup todo dia às 23:00 em $(Join-Path $Raiz 'backups')"

    Write-Etapa "5/5 Atalho"
    $atalho = Join-Path $env:PUBLIC "Desktop\Real Box.url"
    [IO.File]::WriteAllText($atalho, "[InternetShortcut]`r`nURL=$Url`r`n", [Text.Encoding]::ASCII)
    Write-Ok "Atalho 'Real Box' criado na área de trabalho de todos os usuários"

    $ok = $false
    for ($i = 0; $i -lt 30 -and -not $ok; $i++) {
        Start-Sleep -Seconds 1
        try { $ok = (Invoke-WebRequest "$($Url)login/" -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200 } catch {}
    }
    if ($ok) {
        Write-Host "`nPRONTO! O Real Box está funcionando em $Url" -ForegroundColor Green
        Start-Process $Url
    } else {
        Write-Host "`nO sistema foi instalado, mas ainda não respondeu. Veja logs\realbox.log." -ForegroundColor Yellow
    }
}
catch {
    Write-Host "`nERRO: $($_.Exception.Message)" -ForegroundColor Red
}
if (-not $Teste) { Write-Host ""; Read-Host "Pressione Enter para fechar" }
