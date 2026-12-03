<#
.SYNOPSIS
  Deploys the checked-out repo to the table PC and restarts the app.

.DESCRIPTION
  Called by .github/workflows/deploy.yml after a merge to main, from the runner's checkout.
  Safe to run by hand too. Layout under -AppDir:
    app\      mirror of the repo (replaced on every deploy)
    .venv\    Python environment
    config\   local settings; never touched by a deploy
    logs\     the web app's log (web.log)
    data\     the database of players and games; never touched by a deploy
    edge-profile\  the screen browser's own Edge profile
    deployed-version.txt   commit that is currently deployed
  If the scheduled task (see install-app-task.ps1) exists, it is restarted, so the app comes back in
  the logged-in user's session. The Edge screen task is left alone: its page reconnects by itself.

.PARAMETER AppDir
  Where the app lives on this PC.
.PARAMETER TaskName
  Scheduled task that runs the app.
#>
param(
    [string]$AppDir = 'C:\apps\office-pool-trainer',
    [string]$TaskName = 'OfficePoolTrainer'
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$app = Join-Path $AppDir 'app'
$venv = Join-Path $AppDir '.venv'
$python = Join-Path $venv 'Scripts\python.exe'

function Assert-LastExit([string]$what, [int]$maxOk = 0) {
    if ($LASTEXITCODE -gt $maxOk) { throw "$what failed (exit code $LASTEXITCODE)" }
}

Write-Host "Deploying $repo to $AppDir"
New-Item -ItemType Directory -Force -Path $AppDir, (Join-Path $AppDir 'config') | Out-Null

# 1. Stop the app first: Windows will not let pip replace DLLs (OpenCV) that a running process has loaded.
$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($task) {
    Stop-ScheduledTask -TaskName $TaskName
    Start-Sleep -Seconds 2
}

# 2. Python environment (created once, then reused) and dependencies from the new checkout.
if (-not (Test-Path $python)) {
    Write-Host 'Creating virtual environment'
    & py -3 -m venv $venv
    Assert-LastExit 'venv creation'
}
& $python -m pip install --disable-pip-version-check -q -r (Join-Path $repo 'requirements.txt')
Assert-LastExit 'pip install'
& $python -c 'import cv2, fastapi, uvicorn, segno'
Assert-LastExit 'import check (cv2, fastapi, uvicorn, segno)'

# 3. Swap the files and start the app again.
# robocopy: exit codes 0-7 mean success, 8 and above mean failure.
robocopy $repo $app /MIR /NFL /NDL /NJH /NJS /NP /XD .git .github .venv __pycache__ .pytest_cache .ruff_cache tests docs .githooks data /XF .sensitive-patterns
Assert-LastExit 'copy' 7

$version = (git -C $repo rev-parse --short HEAD)
Set-Content -Path (Join-Path $AppDir 'deployed-version.txt') -Value $version

if ($task) {
    Start-ScheduledTask -TaskName $TaskName
    Write-Host "Restarted task '$TaskName'"
} else {
    Write-Warning "Scheduled task '$TaskName' not found, so the app was not restarted. Run scripts\install-app-task.ps1 once."
}
Write-Host "Deployed $version"
