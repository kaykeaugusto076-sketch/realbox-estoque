<#
.SYNOPSIS
    Agenda o backup diário no Agendador de Tarefas do Windows.

.DESCRIPTION
    Cria a tarefa "RealBox - Backup diario", que roda scripts\backup.ps1 todo dia
    no horário escolhido (padrão 23:00). Se o computador estiver desligado nesse
    horário, o backup roda assim que ele for ligado.
    Precisa ser executado em um PowerShell aberto como Administrador.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\agendar_backup.ps1
    powershell -ExecutionPolicy Bypass -File scripts\agendar_backup.ps1 -Horario 12:30
    powershell -ExecutionPolicy Bypass -File scripts\agendar_backup.ps1 -Remover
#>
param(
    [string]$Horario = "23:00",
    [switch]$Remover
)
$ErrorActionPreference = "Stop"
$NomeTarefa = "RealBox - Backup diario"

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw "Abra o PowerShell como Administrador para agendar/remover o backup." }

if ($Remover) {
    Unregister-ScheduledTask -TaskName $NomeTarefa -Confirm:$false
    Write-Host "Tarefa '$NomeTarefa' removida." -ForegroundColor Yellow
    return
}

$Script = Join-Path $PSScriptRoot "backup.ps1"
$Acao = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Script`"" `
    -WorkingDirectory (Split-Path -Parent $PSScriptRoot)
$Gatilho = New-ScheduledTaskTrigger -Daily -At $Horario
$Config = New-ScheduledTaskSettingsSet -StartWhenAvailable -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 10) -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$Conta = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest

Register-ScheduledTask -TaskName $NomeTarefa -Action $Acao -Trigger $Gatilho -Settings $Config `
    -Principal $Conta -Description "Backup diário do banco do Real Box (pg_dump)." -Force | Out-Null
Write-Host "Backup agendado para todos os dias às $Horario." -ForegroundColor Green
Write-Host "Testar agora: Start-ScheduledTask -TaskName '$NomeTarefa'  (resultado em backups\backup.log)"
