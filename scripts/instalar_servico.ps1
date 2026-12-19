<#
.SYNOPSIS
    Faz o Real Box iniciar sozinho quando o Windows ligar (Agendador de Tarefas).

.DESCRIPTION
    Cria a tarefa "RealBox - Servidor", que roda scripts\iniciar_producao.ps1
    na inicialização do computador, com a conta SYSTEM, e reinicia em caso de falha.
    Precisa ser executado em um PowerShell aberto como Administrador.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\instalar_servico.ps1
    powershell -ExecutionPolicy Bypass -File scripts\instalar_servico.ps1 -Remover
#>
param([switch]$Remover)
$ErrorActionPreference = "Stop"
$NomeTarefa = "RealBox - Servidor"

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw "Abra o PowerShell como Administrador para instalar/remover a tarefa." }

if ($Remover) {
    Unregister-ScheduledTask -TaskName $NomeTarefa -Confirm:$false
    Write-Host "Tarefa '$NomeTarefa' removida." -ForegroundColor Yellow
    return
}

$Script = Join-Path $PSScriptRoot "iniciar_producao.ps1"
$Acao = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Script`"" `
    -WorkingDirectory (Split-Path -Parent $PSScriptRoot)
$Gatilho = New-ScheduledTaskTrigger -AtStartup
$Config = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable
$Conta = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest

Register-ScheduledTask -TaskName $NomeTarefa -Action $Acao -Trigger $Gatilho -Settings $Config `
    -Principal $Conta -Description "Servidor do controle de insumos Real Box (waitress)." -Force | Out-Null
Write-Host "Tarefa '$NomeTarefa' criada. Ela inicia junto com o Windows." -ForegroundColor Green
Write-Host "Para iniciar agora: Start-ScheduledTask -TaskName '$NomeTarefa'"
Write-Host "Lembre de liberar a porta no Firewall do Windows (veja o README)."
