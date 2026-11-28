$ErrorActionPreference = 'Stop'
$project = (Get-Item -LiteralPath (Join-Path $PSScriptRoot '../..')).FullName
$origin = 'https://118.196.107.182:1286'
$taskName = 'Julongwan-Public-Demo'
$port = 18765
$tailscale = Join-Path $env:ProgramFiles 'Tailscale/tailscale.exe'
$python = (& py -3 -c 'import sys; print(sys.executable)').Trim()
$entry = Join-Path $project 'server.py'
$arguments = "-B -E -s `"$entry`" --port $port --public-demo-origin $origin"
$forward = "127.0.0.1:$port"

$before = & $tailscale serve status --json
if ($LASTEXITCODE -ne 0) { throw 'Cannot read Tailscale Serve configuration.' }
$route = ($before | ConvertFrom-Json).TCP."$port"
if ($route -and $route.TCPForward -ne $forward) { throw "Tailscale port $port is already assigned." }
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($task -and ($task.Actions.Count -ne 1 -or $task.Actions[0].Arguments -ne $arguments -or $task.Actions[0].Execute -ne $python)) {
    throw 'The scheduled task name is already in use by a different action.'
}
if (!$task -and (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)) {
    throw "Local TCP port $port is already in use."
}

$addedTask = $false
$addedRoute = $false
try {
    if (!$task) {
        $action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $project
        $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType S4U -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
        Register-ScheduledTask -TaskName $taskName -Principal $principal -Action $action -Trigger (New-ScheduledTaskTrigger -AtStartup) -Settings $settings | Out-Null
        $addedTask = $true
    }
    Start-ScheduledTask -TaskName $taskName
    $info = $null
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        try { $info = Invoke-RestMethod -UseBasicParsing -Uri "http://$forward/api/info" -TimeoutSec 2; break }
        catch { Start-Sleep -Milliseconds 350 }
    }
    if ($info.app -ne 'julong-a1' -or $info.mode -ne 'demo' -or $info.public_origin -ne $origin) {
        throw 'The dedicated public demo did not answer with the configured origin.'
    }
    if (!$route) {
        $backupDir = Join-Path $project 'Codex-Temp'
        New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
        $before | Set-Content -LiteralPath (Join-Path $backupDir ('tailscale-before-julong-' + (Get-Date -Format yyyyMMdd-HHmmss-fff) + '.json')) -Encoding UTF8
        & $tailscale serve --bg "--tcp=$port" "tcp://$forward"
        if ($LASTEXITCODE -ne 0) { throw 'Adding the private Tailscale route failed.' }
        $addedRoute = $true
    }
    $after = & $tailscale serve status --json | ConvertFrom-Json
    if ($after.TCP."$port".TCPForward -ne $forward) { throw 'Tailscale forwarding target mismatch.' }
    Write-Output "Demo $($info.version), private TCP $port, scheduled task $taskName"
} catch {
    if ($addedRoute) { & $tailscale serve "--tcp=$port" off }
    if ($addedTask) {
        Stop-ScheduledTask -TaskName $taskName
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    }
    throw
}
