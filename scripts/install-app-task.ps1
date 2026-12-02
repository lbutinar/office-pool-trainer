<#
.SYNOPSIS
  One-time setup: registers the scheduled task that runs the replay app on the table PC.

.DESCRIPTION
  The task starts when the current user logs on and runs in that user's desktop session, so the replay
  window shows on the screen. (A Windows service, which the GitHub runner is, cannot show windows.)
  deploy.ps1 stops and starts this task on every deploy. Run again to change the camera or delay.

.PARAMETER Camera
  Camera index or a video file path, passed to replay.py --camera.
.PARAMETER Delay
  Replay delay in seconds, passed to replay.py --delay.
#>
param(
    [string]$AppDir = 'C:\apps\office-pool-trainer',
    [string]$TaskName = 'OfficePoolTrainer',
    [string]$Camera = '0',
    [int]$Delay = 10
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $AppDir '.venv\Scripts\python.exe'
$script = Join-Path $AppDir 'app\replay\replay.py'

$action = New-ScheduledTaskAction -Execute $python `
    -Argument ('"{0}" --camera "{1}" --delay {2}' -f $script, $Camera, $Delay) `
    -WorkingDirectory (Join-Path $AppDir 'app')
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Force | Out-Null
Write-Host "Task '$TaskName' registered. It starts at logon and is restarted by every deploy."
