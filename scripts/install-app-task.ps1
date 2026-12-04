<#
.SYNOPSIS
  One-time setup: registers the scheduled tasks that run the app and its screen on the table PC.

.DESCRIPTION
  The tasks start when the current user logs on and run in that user's desktop session, so the screen
  shows on the monitor. (A Windows service, which the GitHub runner is, cannot show windows.)
  deploy.ps1 stops and starts the app task on every deploy. Run again to change the cameras or delay.

  -Screen web (default): the app task runs replay\web.py without a console window, logging to
  logs\web.log, and a second task (<TaskName>Screen) opens Microsoft Edge in kiosk mode on the screen
  page. Edge opens a local start page first, which waits until the app answers. Edge stays open across
  deploys: the page reconnects and reloads by itself. A desktop shortcut, "Pool trainer screen", opens
  the screen again after someone closes it.

  The web app listens on the office network (--host 0.0.0.0) so phones can open the remote, and the script
  adds a Windows Firewall rule that lets them in on port -Port, on private networks only. -LocalOnly keeps the
  app on this PC (no remote from phones) and removes the rule. Players and games are kept in <AppDir>\data,
  which a deploy never touches.

  -Screen window: the old OpenCV window (replay\replay.py, full screen). The Edge task and the shortcut
  are removed.

  Run it in an administrator PowerShell: Windows only lets administrators register tasks that start at
  logon.

  When it is done it records which version of this setup ran (scripts\app-task-version.txt) in
  <AppDir>\config. A deploy warns when that is older than the version it brings, because a deploy only
  restarts the task and never sets it up again. Raise the version whenever this script sets up something new.

.PARAMETER Screen
  'web' (default) or 'window', see above.
.PARAMETER Camera
  Table camera: index, stream URL, video file path or 'test', passed as --camera.
.PARAMETER Stroke
  Optional stroke camera (phone stream URL or index), passed as --stroke. Empty = none.
.PARAMETER Delay
  Replay delay in seconds, passed as --delay.
.PARAMETER Port
  Port of the web app (web screen only).
.PARAMETER LocalOnly
  Listen on this PC only (web screen): phones can't open the remote. Removes the firewall rule.
.PARAMETER ExtraArgs
  Any other options of web.py or replay.py, for example '--rotate 180 --crop 100,0,1080,720'.
.PARAMETER Browser
  Path of msedge.exe (web screen only).
#>
param(
    [string]$AppDir = 'C:\apps\office-pool-trainer',
    [string]$TaskName = 'OfficePoolTrainer',
    [ValidateSet('web', 'window')]
    [string]$Screen = 'web',
    [string]$Camera = '0',
    [string]$Stroke = '',
    [int]$Delay = 10,
    [int]$Port = 8000,
    [switch]$LocalOnly,
    [string]$ExtraArgs = '',
    [string]$Browser = (Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe')
)

$ErrorActionPreference = 'Stop'
$app = Join-Path $AppDir 'app'
$screenTask = "${TaskName}Screen"
$shortcut = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Pool trainer screen.lnk'
$user = "$env:USERDOMAIN\$env:USERNAME"

$cameraArgs = '--camera "{0}" --delay {1}' -f $Camera, $Delay
if ($Stroke) { $cameraArgs += ' --stroke "{0}"' -f $Stroke }

if ($Screen -eq 'web') {
    # pythonw: no console window popping up over the screen when a deploy restarts the app.
    $python = Join-Path $AppDir '.venv\Scripts\pythonw.exe'
    $log = Join-Path $AppDir 'logs\web.log'
    $data = Join-Path $AppDir 'data'
    $arguments = '"{0}" {1} --port {2} --log-file "{3}" --data "{4}"' -f (Join-Path $app 'replay\web.py'), $cameraArgs, $Port, $log, $data
    if (-not $LocalOnly) { $arguments += ' --host 0.0.0.0' }
} else {
    $python = Join-Path $AppDir '.venv\Scripts\python.exe'
    $arguments = '"{0}" {1} --fullscreen' -f (Join-Path $app 'replay\replay.py'), $cameraArgs
}
if ($ExtraArgs) { $arguments += " $ExtraArgs" }

# Phones reach the remote over the office Wi-Fi: let them in on the app's port, on private networks only
# (decision record 0002). Get-NetConnectionProfile must show the office network as Private.
$ruleName = 'Office pool trainer'
Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
if ($Screen -eq 'web' -and -not $LocalOnly) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort $Port `
        -Profile Private -Action Allow | Out-Null
    Write-Host "Firewall rule '$ruleName' lets phones on private networks reach port $Port."
    $private = Get-NetConnectionProfile | Where-Object NetworkCategory -eq 'Private'
    if (-not $private) {
        Write-Warning 'No network is set to Private, so phones are kept out. See docs/deployment.md.'
    }
}

$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

$action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $app
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Force | Out-Null
Write-Host "Task '$TaskName' registered ($Screen screen). It starts at logon and is restarted by every deploy."

if ($Screen -eq 'web') {
    if (-not (Test-Path $Browser)) { throw "Edge not found at $Browser. Pass -Browser <path to msedge.exe>." }
    $startPage = 'file:///' + ((Join-Path $app 'replay\static\start.html') -replace '\\', '/')
    $url = '{0}?server=http://localhost:{1}' -f $startPage, $Port
    # Its own profile, so the kiosk never mixes with someone's normal Edge windows and opens no first-run pages.
    $profileDir = Join-Path $AppDir 'edge-profile'
    # Sound without a click first: nobody clicks the kiosk, and the screen's sounds have their own switch on the
    # remote (off unless someone turns it on).
    $edgeArgs = ('--kiosk "{0}" --edge-kiosk-type=fullscreen --no-first-run --user-data-dir="{1}"' +
        ' --autoplay-policy=no-user-gesture-required') -f $url, $profileDir
    $edge = New-ScheduledTaskAction -Execute $Browser -Argument $edgeArgs
    $edgeSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero)
    Register-ScheduledTask -TaskName $screenTask -Action $edge -Trigger $trigger -Principal $principal `
        -Settings $edgeSettings -Force | Out-Null
    Write-Host "Task '$screenTask' registered. It opens the screen in Edge at logon."

    # The screen's Close button closes the kiosk window; this desktop shortcut opens it again.
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    $link.TargetPath = $Browser
    $link.Arguments = $edgeArgs
    $link.Description = 'Open the pool trainer screen (full screen)'
    $link.Save()
    Write-Host "Desktop shortcut '$(Split-Path $shortcut -Leaf)' created. It opens the screen again after Close."
} else {
    if (Get-ScheduledTask -TaskName $screenTask -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $screenTask -Confirm:$false
        Write-Host "Task '$screenTask' removed."
    }
    if (Test-Path $shortcut) { Remove-Item $shortcut; Write-Host 'Desktop shortcut removed.' }
}

# Tell later deploys this setup is current (see deploy.ps1).
$config = Join-Path $AppDir 'config'
New-Item -ItemType Directory -Force -Path $config | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'app-task-version.txt') (Join-Path $config 'app-task-version.txt') -Force

$now = "Stop-ScheduledTask $TaskName; Start-ScheduledTask $TaskName"
if ($Screen -eq 'web') { $now += "; Start-ScheduledTask $screenTask" }
Write-Host "To switch now without logging off, run: $now"
