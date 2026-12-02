param(
    [int]$Port = 8766,
    [string]$TaskName = 'Julongwan-Mijia-Panel'
)

$ErrorActionPreference = 'Stop'
$project = (Get-Item -LiteralPath (Join-Path $PSScriptRoot '../..')).FullName
$python = Join-Path $project '.venv\Scripts\python.exe'
$authPath = Join-Path $project 'local\mijia-auth.json'
$entry = Join-Path $project 'server.py'
$tailscale = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
$forward = "127.0.0.1:$Port"

if (!(Test-Path -LiteralPath $python)) {
    throw "Missing virtual environment interpreter: $python"
}
if (!(Test-Path -LiteralPath $authPath)) {
    throw "Missing Mijia auth file: $authPath (run tools/mijia_setup.py login first)"
}
if (!(Test-Path -LiteralPath $tailscale)) {
    throw "Missing Tailscale CLI: $tailscale"
}

$tsJson = & $tailscale status --json
if ($LASTEXITCODE -ne 0) { throw 'Cannot read Tailscale status.' }
$ts = $tsJson | ConvertFrom-Json
if (-not $ts.Self -or -not $ts.Self.TailscaleIPs) {
    throw 'Tailscale Self IPs are unavailable.'
}

$origins = New-Object System.Collections.Generic.List[string]
$probeUrl = ''
foreach ($ip in $ts.Self.TailscaleIPs) {
    $parsed = [System.Net.IPAddress]::Parse([string]$ip)
    $bytes = $parsed.GetAddressBytes()
    if ($parsed.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork) {
        if ($bytes[0] -eq 100 -and $bytes[1] -ge 64 -and $bytes[1] -le 127) {
            $origins.Add("http://${ip}:${Port}")
            if (-not $probeUrl) { $probeUrl = "http://${ip}:${Port}/api/info" }
        }
    } elseif ($parsed.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetworkV6) {
        $text = $parsed.ToString().ToLowerInvariant()
        if ($text.StartsWith('fd7a:115c:a1e0:')) {
            $origins.Add("http://[${text}]:${Port}")
        }
    }
}

$dnsName = ([string]$ts.Self.DNSName).Trim().TrimEnd('.').ToLowerInvariant()
if ($dnsName -and $dnsName.EndsWith('.ts.net')) {
    $origins.Add("http://${dnsName}:${Port}")
}

if ($origins.Count -eq 0) {
    throw 'No valid Tailscale origins detected.'
}

$originFlags = ($origins | ForEach-Object { "--tailscale-origin $_" }) -join ' '
$arguments = "-X utf8 -B -E -s `"$entry`" --mijia --port $Port $originFlags"

$beforeJson = & $tailscale serve status --json
if ($LASTEXITCODE -ne 0) { throw 'Cannot read Tailscale Serve configuration.' }
$before = $beforeJson | ConvertFrom-Json
$route = $before.TCP."$Port"
if ($route -and $route.TCPForward -ne $forward) {
    throw "Tailscale port $Port is already assigned to $($route.TCPForward)."
}

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($task) {
    $act = $task.Actions | Select-Object -First 1
    if ($task.Actions.Count -ne 1 -or -not $act.Arguments.Contains($entry)) {
        throw "The scheduled task '$TaskName' already exists for a different target."
    }
}

$addedTask = $false
$addedRoute = $false
try {
    $action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $project
    $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType S4U -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew

    if ($task) {
        if ($task.State -eq 'Running') {
            Stop-ScheduledTask -TaskName $TaskName
            Start-Sleep -Milliseconds 500
        }
        Set-ScheduledTask -TaskName $TaskName -Action $action -Principal $principal -Settings $settings | Out-Null
    } else {
        if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
            throw "Local TCP port $Port is already in use."
        }
        Register-ScheduledTask -TaskName $TaskName -Principal $principal -Action $action -Trigger (New-ScheduledTaskTrigger -AtStartup) -Settings $settings | Out-Null
        $addedTask = $true
    }

    if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
        throw "Local TCP port $Port is still occupied before starting '$TaskName'."
    }

    Start-ScheduledTask -TaskName $TaskName
    $info = $null
    for ($attempt = 0; $attempt -lt 25; $attempt++) {
        try {
            $info = Invoke-RestMethod -UseBasicParsing -Uri "http://$forward/api/info" -TimeoutSec 2
            break
        } catch {
            Start-Sleep -Milliseconds 350
        }
    }
    if (-not $info -or $info.app -ne 'julong-a1' -or $info.mode -ne 'live' -or $info.provider -ne 'mijia') {
        throw "Mijia panel failed to answer on http://$forward/api/info."
    }
    foreach ($expectedOrigin in $origins) {
        if ($info.tailscale_origins -notcontains $expectedOrigin) {
            throw "Mijia panel did not register Tailscale origin: $expectedOrigin"
        }
    }

    if (!$route) {
        $backupDir = Join-Path $project 'Codex-Temp'
        New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
        $beforeJson | Set-Content -LiteralPath (Join-Path $backupDir ('tailscale-before-julong-mijia-' + (Get-Date -Format yyyyMMdd-HHmmss-fff) + '.json')) -Encoding UTF8
        & $tailscale serve --bg "--tcp=$Port" "tcp://$forward"
        if ($LASTEXITCODE -ne 0) { throw "Adding private Tailscale route tcp:$Port failed." }
        $addedRoute = $true
    }

    $after = & $tailscale serve status --json | ConvertFrom-Json
    if ($after.TCP."$Port".TCPForward -ne $forward) {
        throw 'Tailscale forwarding target mismatch.'
    }

    if ($probeUrl) {
        $tsInfo = Invoke-RestMethod -UseBasicParsing -Uri $probeUrl -TimeoutSec 3
        if ($tsInfo.provider -ne 'mijia') {
            throw "Tailscale reachability check failed at $probeUrl"
        }
    }

    Write-Output ("Mijia {0}, private TCP {1}, task {2}, origins=[{3}]" -f $info.version, $Port, $TaskName, ($origins -join ', '))
} catch {
    if ($addedRoute) { & $tailscale serve "--tcp=$Port" off }
    if ($addedTask) {
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    }
    throw
}
