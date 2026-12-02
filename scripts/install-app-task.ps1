<#
.SYNOPSIS
  One-time setup: registers the scheduled task that runs the replay app on the table PC.

.DESCRIPTION
  The task starts when the current user logs on and runs in that user's desktop session, so the replay
  window shows on the screen. (A Windows service, which the GitHub runner is, cannot show windows.)
  deploy.ps1 stops and starts this task on every deploy. Run again to change the cameras or delay.
  The app starts in full screen.

.PARAMETER Camera
  Table camera: index, stream URL, video file path or 'test', passed to replay.py --camera.
.PARAMETER Stroke
  Optional stroke camera (phone stream URL or index), passed to replay.py --stroke. Empty = none.
.PARAMETER Delay
  Replay delay in seconds, passed to replay.py --delay.
.PARAMETER ExtraArgs
  Any other replay.py options, for example '--rotate 180 --crop 100,0,1080,720'.
#>
param(
    [string]$AppDir = 'C:\apps\office-pool-trainer',
    [string]$TaskName = 'OfficePoolTrainer',
    [string]$Camera = '0',
    [string]$Stroke = '',
    [int]$Delay = 10,
    [string]$ExtraArgs = ''
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $AppDir '.venv\Scripts\python.exe'
$script = Join-Path $AppDir 'app\replay\replay.py'

$arguments = '"{0}" --camera "{1}" --delay {2} --fullscreen' -f $script, $Camera, $Delay
if ($Stroke) { $arguments += ' --stroke "{0}"' -f $Stroke }
if ($ExtraArgs) { $arguments += " $ExtraArgs" }

$action = New-ScheduledTaskAction -Execute $python -Argument $arguments `
    -WorkingDirectory (Join-Path $AppDir 'app')
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Force | Out-Null
Write-Host "Task '$TaskName' registered. It starts at logon and is restarted by every deploy."
